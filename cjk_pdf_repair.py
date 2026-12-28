#!/usr/bin/env python3
"""cjk_pdf_repair.py IN.pdf OUT.pdf

Older Japanese, Chinese and Korean PDFs often name a character map (90ms-RKSJ-H, GBK-EUC-H, ...) without including it.
A reader that does not have that map loses the text or returns wrong characters. This rewrites the text of such fonts as
glyph numbers (Identity-H) and adds a table from numbers to characters (/ToUnicode), so that no other map is needed.
If a file is built in a way that this cannot do safely, it is refused.
"""
import argparse, functools, os, re, sys, unicodedata, zipfile

from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject, NameObject, StreamObject

HERE = os.path.dirname(os.path.abspath(__file__)); ORDERINGS = ("Japan1", "GB1", "CNS1", "Korea1", "KR")
CODECS = {"90ms-RKSJ": "cp932", "90msp-RKSJ": "cp932", "EUC": "euc_jp", "GB-EUC": "gb2312", "GBK-EUC": "gbk", "GBKp-EUC": "gbk", "GBK2K": "gb18030",
          "ETen-B5": "big5", "ETenms-B5": "big5", "KSC-EUC": "euc_kr", "KSCms-UHC": "cp949", "KSCms-UHC-HW": "cp949"}


@functools.lru_cache(None)
def data():
    with zipfile.ZipFile(os.path.join(HERE, "cmaps.zip")) as z: return {n: z.read(n) for n in z.namelist() if not n.startswith("LICENSE")}


@functools.lru_cache(None)
def cmap(name):
    """(code ranges, {code: CID}, ordering). A code is a bytes object, because <41> and <0041> are different codes."""
    text = data()[name]; spaces, codes = [], {}
    order = re.search(rb"/Ordering \((\w+)\)", text)[1].decode()
    if used := re.search(rb"/(\S+) usecmap", text): spaces, codes = list(cmap(used[1].decode())[0]), dict(cmap(used[1].decode())[1])
    for lo, hi in (p for b in re.findall(rb"begincodespacerange(.*?)endcodespacerange", text, re.S) for p in re.findall(rb"<(\w+)>\s*<(\w+)>", b)):
        if (lo, hi) not in spaces: spaces.append((lo, hi))
    for block in re.findall(rb"begincidrange(.*?)endcidrange", text, re.S):
        for lo, hi, cid in re.findall(rb"<(\w+)>\s*<(\w+)>\s*(\d+)", block):
            n = len(lo)//2; a = int(lo, 16)
            for i in range(int(hi, 16)-a+1): codes[(a+i).to_bytes(n, "big")] = int(cid)+i
    for block in re.findall(rb"begincidchar(.*?)endcidchar", text, re.S):
        for c, cid in re.findall(rb"<(\w+)>\s*(\d+)", block): codes[bytes.fromhex(c.decode())] = int(cid)
    return spaces, codes, order


@functools.lru_cache(None)
def cid_to_unicode(order):
    """{CID: UTF-16BE bytes}, from Adobe-*-UCS2"""
    text, out = data()[f"Adobe-{order}-UCS2"], {}
    for block in re.findall(rb"beginbfchar(.*?)endbfchar", text, re.S):
        for c, u in re.findall(rb"<(\w+)>\s*<(\w+)>", block): out[int(c, 16)] = bytes.fromhex(u.decode())
    for block in re.findall(rb"beginbfrange(.*?)endbfrange", text, re.S):
        for lo, hi, u, many in re.findall(rb"<(\w+)>\s*<(\w+)>\s*(?:<(\w+)>|\[([^\]]*)\])", block):
            a, b = int(lo, 16), int(hi, 16)
            if many: us = [bytes.fromhex(x.decode()) for x in re.findall(rb"<(\w+)>", many)]
            else: f = bytes.fromhex(u.decode()); us = [f[:-2] + (int.from_bytes(f[-2:], "big")+i).to_bytes(2, "big") for i in range(b-a+1)]
            out.update(zip(range(a, b+1), us))
    return {c: clean(u) for c, u in out.items() if u != b"\xff\xfd"}


def clean(u):
    """Adobe's tables describe the glyph: a space of a given width, a character plus an invisible variation selector. Search needs the plain character."""
    s = "".join(c for c in u.decode("utf-16-be", "surrogatepass") if not ("\ufe00" <= c <= "\ufe0f" or "\U000e0100" <= c <= "\U000e01ef"))
    if len(s) == 1 and "\u2000" <= s <= "\u200a": s = " "
    return {"\uffe8": "|", "\u0303": "~"}.get(s, s).encode("utf-16-be", "surrogatepass")


def by_codec(name, code):
    """The character this code stands for in the encoding itself, or None"""
    base = name[:-2]
    if name in ("H", "V"): base = "EUC"; code = bytes(b | 0x80 for b in code)
    if base not in CODECS: return None
    if code == b"\\" and CODECS[base] in ("cp932", "euc_jp"): return "¥".encode("utf-16-be")        # what Japanese fonts draw for this code
    try: s = code.decode(CODECS[base])
    except UnicodeDecodeError: return None
    return None if any(unicodedata.category(c)[0] == "C" for c in s) else s.encode("utf-16-be")


def read_to_unicode(raw):
    """{code: UTF-16BE bytes} of a /ToUnicode map that is already in the file"""
    out = {}
    for block in re.findall(rb"beginbfchar(.*?)endbfchar", raw, re.S):
        for c, u in re.findall(rb"<([\w\s]+)>\s*<([\w\s]*)>", block): out[bytes.fromhex(c.decode())] = bytes.fromhex(u.decode())
    for block in re.findall(rb"beginbfrange(.*?)endbfrange", raw, re.S):
        for lo, hi, u, many in re.findall(rb"<(\w+)>\s*<(\w+)>\s*(?:<([\w\s]+)>|\[([^\]]*)\])", block):
            n, a, b = len(lo)//2, int(lo, 16), int(hi, 16)
            if b-a > 0xFFFF: continue
            if many: us = [bytes.fromhex(x.decode()) for x in re.findall(rb"<([\w\s]*)>", many)]
            else: f = bytes.fromhex(u.decode()); us = [f[:-2] + ((int.from_bytes(f[-2:], "big")+i) & 0xFFFF).to_bytes(2, "big") for i in range(b-a+1)]
            out.update(((a+i).to_bytes(n, "big"), x) for i, x in enumerate(us[:b-a+1]))
    return out


class Unsupported(ValueError): pass


class Font:
    """One Type0 font to repair, and the glyph numbers that the pages use"""
    def __init__(self, obj):
        self.obj, self.used, self.shown = obj, {}, False; enc = obj["/Encoding"][1:]; self.identity = enc.startswith("Identity-"); self.vertical = enc.endswith("V")
        if self.identity: self.order = str(obj["/DescendantFonts"][0].get_object()["/CIDSystemInfo"].get_object()["/Ordering"]); self.name = "Identity, Adobe-" + self.order; self.spaces, self.codes = [(2, b"\0\0", b"\xff\xff")], None
        else: spaces, self.codes, self.order = cmap(enc); self.name = enc; self.spaces = [(len(a)//2, bytes.fromhex(a.decode()), bytes.fromhex(b.decode())) for a, b in spaces]
        self.uni = cid_to_unicode(self.order); self.enc = enc; have = obj.get("/ToUnicode"); self.have = read_to_unicode(have.get_object().get_data()) if isinstance(have, IndirectObject) or hasattr(have, "get_data") else {}

    def split(self, s):
        i, sizes = 0, sorted({n for n, _, _ in self.spaces})
        while i < len(s):
            for n in sizes:
                c = s[i:i+n]
                if len(c) == n and any(m == n and all(x <= y <= z for x, y, z in zip(a, c, b)) for m, a, b in self.spaces): break
            else: c = s[i:i+sizes[0]] if any(a[0] <= s[i] <= b[0] for n, a, b in self.spaces if n == sizes[0]) else s[i:i+max(1, min(n for n in sizes))]
            yield c; i += len(c)

    def text(self, c, cid):
        if u := self.have.get(c): return u
        if self.identity: return self.uni.get(cid)
        if self.enc.startswith("Uni"): return c if len(c) % 2 == 0 and c != b"\0\0" else None         # these codes are Unicode already
        return by_codec(self.enc, c) or self.uni.get(cid)

    def convert(self, s):
        """[(glyph number as two bytes, is it a one-byte space)]"""
        out = []; self.shown = True
        for c in self.split(s):
            if self.identity: cid = int.from_bytes(c, "big")
            else: cid = self.codes.get(c, 1 if len(c) == 1 and c < b" " else 0)
            u = self.text(c, cid)
            if u: self.used.setdefault(cid, u)
            out.append((cid.to_bytes(2, "big"), c == b" "))
        return out

    def finish(self, add):
        rows = [(b"%04x" % cid, u.hex().encode()) for cid, u in sorted(self.used.items())]; L = [HEAD]
        for i in range(0, len(rows), 100): part = rows[i:i+100]; L += [b"%d beginbfchar" % len(part)] + [b"<%s> <%s>" % r for r in part] + [b"endbfchar"]
        s = StreamObject(); s.set_data(b"\n".join(L + [TAIL])); self.obj[NameObject("/ToUnicode")] = add(s.flate_encode())
        self.obj[NameObject("/Encoding")] = NameObject("/Identity-V" if self.vertical else "/Identity-H")


HEAD = b"""/CIDInit /ProcSet findresource begin
12 dict begin
begincmap
/CIDSystemInfo
<< /Registry (Adobe)
/Ordering (UCS)
/Supplement 0
>> def
/CMapName /Adobe-Identity-UCS def
/CMapType 2 def
1 begincodespacerange
<0000> <FFFF>
endcodespacerange"""
TAIL = b"endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend"

LEX = re.compile(rb"[\0\t\n\f\r ]+|%[^\r\n]*|(?P<dict><<|>>)|<(?P<hex>[0-9A-Fa-f\0\t\n\f\r ]*)>|(?P<str>\()|(?P<br>[\[\]{}])|/(?P<name>[^\0\t\n\f\r ()<>\[\]{}/%]*)|(?P<word>[^\0\t\n\f\r ()<>\[\]{}/%]+)")
ESC = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}
UNESC = re.compile(rb"\\([0-7]{1,3}|\r\n|.)|\r\n?", re.S)


def unescape(m):
    x = m[1]
    if x is None: return b"\n"
    if x[:1] in b"01234567": return bytes([int(x, 8) & 255])
    return b"" if x in (b"\r\n", b"\r", b"\n") else ESC.get(x, x)


def tokens(b):
    """(kind, value, start, end)"""
    i = 0
    while i < len(b):
        m = LEX.match(b, i)
        if not m: i += 1; continue                       # a stray character, such as an unmatched ")"
        kind, j = m.lastgroup, m.end()
        if kind == "str":
            depth = 1
            while depth:
                n = re.compile(rb"\\.|[()]", re.S).search(b, j)
                if not n: raise Unsupported("a text string that does not end")
                j = n.end(); depth += {b"(": 1, b")": -1}.get(n[0], 0)
            yield "string", UNESC.sub(unescape, b[i+1:j-1]), i, j
        elif kind == "hex": h = re.sub(rb"\s|\0", b"", m["hex"]); yield "string", bytes.fromhex((h + b"0"*(len(h) % 2)).decode()), i, j
        elif kind: yield kind, m[kind], i, j
        if kind == "word" and m["word"] == b"ID":         # inline image: the data ends at an EI that stands alone and is followed by more operators
            n = re.compile(rb"[\0\t\n\f\r ]EI(?=[\0\t\n\f\r ]|$)(?=[\0-\x7f]{0,12})").search(b, j)
            if not n: raise Unsupported("an inline image that does not end")
            j = n.end()
        i = j


def number(t): return float(t[1]) if t[0] == "word" and re.fullmatch(rb"[+-]?(\d+\.?\d*|\.\d+)", t[1]) else 0.0


class Repair:
    def __init__(self, reader):
        self.w = PdfWriter(clone_from=reader); self.fonts, self.seen, self.dicts = {}, {}, {}
        for o in list(self.w._objects):
            for f in type0_fonts(o):
                if needs_repair(f): self.fonts[id(f)] = Font(f)

    def run(self):
        if not self.fonts: return set()
        for page in self.w.pages:
            c = page.get("/Contents"); c = c.get_object() if c is not None else None
            streams = [x.get_object() for x in c] if isinstance(c, ArrayObject) else [c] if c is not None else []
            if len(streams) > 1:                           # a string and its operator may be in different parts, so join them
                one = StreamObject(); one.set_data(b"\n".join(x.get_data() for x in streams if isinstance(x, StreamObject))); one = one.flate_encode(); page[NameObject("/Contents")] = self.w._add_object(one); streams = [one]
            self.streams(streams, page.get("/Resources"), State())
        for o in list(self.w._objects):                    # forms, patterns and annotations that no page draws by name
            if isinstance(o, StreamObject) and "/Resources" in o and id(o) not in self.seen and self.uses(o["/Resources"]): self.streams([o], o["/Resources"], State(), nested=True)
            elif isinstance(o, DictionaryObject) and not isinstance(o, StreamObject) and o.get("/Subtype") == "/Type3" and self.uses(o.get("/Resources")): raise Unsupported("a Type 3 font that uses such a font")
        done = set()
        form = self.w._root_object.get("/AcroForm"); dr = self.font_dict(form.get_object().get("/DR")) if form is not None else None
        for key, f in self.fonts.items():
            if not f.shown: continue
            if dr is not None and any(id(v.get_object()) == key for v in dr.values()):     # form fields keep the old font, because what is typed later is in the old encoding
                if id(dr) in self.dicts: raise Unsupported("a page and the form fields share one font list")
                f.obj = DictionaryObject(f.obj); new = self.w._add_object(f.obj)
                for d in self.dicts.values():
                    for k in d:
                        if id(d[k].get_object()) == key: d[NameObject(k)] = new
            f.finish(self.w._add_object); done.add((str(f.obj.get("/BaseFont", "?"))[1:], f.name))
        return done

    @staticmethod
    def font_dict(res):
        d = res.get_object().get("/Font") if res is not None else None
        return d.get_object() if d is not None else None

    @staticmethod
    def names(res, kind):
        res = res.get_object() if res is not None else None; d = res.get(kind) if isinstance(res, DictionaryObject) else None; d = d.get_object() if d is not None else None
        return {k: v for k, v in d.items()} if isinstance(d, DictionaryObject) else {}

    def uses(self, res): return any(id(f.get_object()) in self.fonts for f in self.names(res, "/Font").values())

    def streams(self, streams, res, st, nested=False):
        d = self.font_dict(res)
        if d is not None: self.dicts[id(d)] = d
        fonts, xobj, gs = ({k: v.get_object() for k, v in self.names(res, n).items()} for n in ("/Font", "/XObject", "/ExtGState")); start = (st.font, st.size, st.tw); st.inherited = nested; used = False
        for s in streams:
            if not isinstance(s, StreamObject): continue
            key = (tuple(sorted((k, id(v)) for k, v in fonts.items() if id(v) in self.fonts)), start if nested else None)
            if id(s) in self.seen:
                before, dep, end = self.seen[id(s)]
                if before[0] != key[0] or (dep and before[1] != key[1]): raise Unsupported("one content stream used in two ways")
                st.__dict__.update(end.__dict__) if not nested else None; continue
            self.seen[id(s)] = (key, False, st); data = s.get_data(); out, at, args, changed = [], 0, [], False
            for t in tokens(data):
                kind, v, a, b = t
                if kind != "word" or re.match(rb"[-+.\d]|(true|false|null)$", v): args.append(t); continue
                if v == b"q": st.stack.append((st.font, st.size, st.tw))
                elif v == b"Q":
                    if st.stack: st.font, st.size, st.tw = st.stack.pop()
                elif v == b"Tf" and len(args) >= 2: f = fonts.get("/" + name_of(args[-2][1])); st.font = id(f) if f is not None else None; st.size = number(args[-1]); st.inherited = False
                elif v == b"Tw" and args: st.tw = number(args[-1])
                elif v == b"gs" and args:
                    g = gs.get("/" + name_of(args[-1][1])); f = g.get("/Font") if isinstance(g, DictionaryObject) else None
                    if f is not None and id(f.get_object()[0].get_object()) in self.fonts: raise Unsupported("a graphics state that sets such a font")
                    if f is not None: f = f.get_object(); st.font, st.size = id(f[0].get_object()), float(f[1]); st.inherited = False
                elif v == b"Do" and args:
                    x = xobj.get("/" + name_of(args[-1][1]))
                    if isinstance(x, StreamObject) and x.get("/Subtype") == "/Form": self.streams([x], x.get("/Resources", res), State(st.font, st.size, st.tw), nested=True)
                elif v in (b"Tj", b"TJ", b"'", b'"') and args:
                    if v == b'"' and len(args) >= 3: st.tw = number(args[-3])
                    if st.font in self.fonts:
                        used |= st.inherited; first = 0
                        if v == b"TJ": first = max((i for i, x in enumerate(args) if x[1] == b"["), default=0)
                        elif v == b'"': first = max(0, len(args)-3)
                        else: first = len(args)-1
                        new = self.show(self.fonts[st.font], v, args[first:], st)
                        if new is not None: out += [data[at:args[first][2]], new]; at = b; changed = True
                args = []
            if changed: s.set_data(b"".join(out) + data[at:]) if type(s) is StreamObject else self.replace(s, b"".join(out) + data[at:])
            self.seen[id(s)] = (key, used, st)

    @staticmethod
    def replace(s, data):
        """Give a compressed stream new contents, in place, because other objects refer to it"""
        n = StreamObject(); n.set_data(data); n = n.flate_encode()
        for k in ("/Filter", "/DecodeParms", "/DP", "/F"): s.pop(NameObject(k), None)
        s[NameObject("/Filter")] = n["/Filter"]; s._data = n._data
        if hasattr(s, "decoded_self"): s.decoded_self = None

    @staticmethod
    def show(font, op, args, st):
        parts = []
        for kind, v, _, _ in args if op == b"TJ" else args[-1:]:
            if kind == "string":
                run = b""
                for cid, space in font.convert(v):
                    run += cid
                    if space and st.tw and st.size: parts += [show_hex(run), b"%.4f" % (-st.tw*1000/st.size)]; run = b""      # word spacing acts on one-byte spaces only, and there are none now
                parts.append(show_hex(run))
            elif kind == "word": parts.append(v)
        if font.identity: return None                      # already glyph numbers; it was only read
        body = b" ".join(parts)
        if op == b'"': return b"%s Tw %s Tc T* [%s] TJ" % (args[0][1], args[1][1], body)
        return (b"T* " if op == b"'" else b"") + b"[" + body + b"] TJ"


class State:
    def __init__(self, font=None, size=0.0, tw=0.0): self.font, self.size, self.tw, self.stack, self.inherited = font, size, tw, [], False


def show_hex(run): return b"<" + run.hex().encode() + b">"


def name_of(b): return re.sub(rb"#([0-9A-Fa-f]{2})", lambda m: bytes([int(m[1], 16)]), b).decode("utf-8", "surrogateescape") if isinstance(b, bytes) else b


def type0_fonts(obj):
    """Font dictionaries in this object, not following references: every object is visited on its own."""
    if isinstance(obj, DictionaryObject):
        if obj.get("/Subtype") == "/Type0" and "/DescendantFonts" in obj: yield obj
        for k in obj:
            if not isinstance(v := obj.raw_get(k), IndirectObject): yield from type0_fonts(v)
    elif isinstance(obj, ArrayObject):
        for v in list.__iter__(obj):
            if not isinstance(v, IndirectObject): yield from type0_fonts(v)


def needs_repair(font):
    enc = font.get("/Encoding")
    if not isinstance(enc, NameObject): return False
    if enc[1:] in ("Identity-H", "Identity-V"):
        info = font["/DescendantFonts"][0].get_object().get("/CIDSystemInfo"); info = info.get_object() if info is not None else {}
        return "/ToUnicode" not in font and str(info.get("/Registry")) == "Adobe" and str(info.get("/Ordering")) in ORDERINGS
    return enc[1:] in data() and not enc.startswith("/Adobe-")


def repair(src, dst=None):
    """Returns what was repaired, as {(font, map)}. Writes dst only if there was something to repair."""
    reader = PdfReader(src)
    if reader.is_encrypted: raise Unsupported("encrypted files are not supported")
    r = Repair(reader); done = r.run()
    if done and dst: r.w.write(dst)
    return done


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("input"); a.add_argument("output"); o = a.parse_args()
    if os.path.exists(o.output): sys.exit(f"{o.output} exists already")
    try: done = repair(o.input, o.output)
    except Exception as e: sys.exit(f"could not repair {o.input}: {e}")
    for font, name in sorted(done): print(f"repaired {font} ({name})")
    print(f"wrote {o.output}" if done else "nothing to repair, no file written")


if __name__ == "__main__": main()
