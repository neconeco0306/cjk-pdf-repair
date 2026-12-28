#!/usr/bin/env python3
"""cjk_pdf_repair.py IN.pdf OUT.pdf

Older Japanese, Chinese and Korean PDFs often name a character map (90ms-RKSJ-H, GBK-EUC-H, ...) without including it.
A reader that does not have that map loses the text or returns wrong characters. This rewrites the text of such fonts as
glyph numbers (Identity-H) and adds a table from numbers to characters (/ToUnicode), so that no other map is needed.
If a file is built in a way that this cannot do safely, it is refused.
"""
import argparse, codecs, collections, functools, os, re, sys, threading, unicodedata, zipfile, zlib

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
    for block in re.findall(rb"beginnotdefrange(.*?)endnotdefrange", text, re.S):
        for lo, hi, cid in re.findall(rb"<(\w+)>\s*<(\w+)>\s*(\d+)", block):
            for i in range(int(lo, 16), int(hi, 16)+1): codes.setdefault(i.to_bytes(len(lo)//2, "big"), int(cid))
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
    out, total, i = {}, 0, 0; val = lambda h: bytes.fromhex(h.decode()) if len(h := re.sub(rb"\s", b"", h)) % 2 == 0 else b""
    while m := re.compile(rb"beginbf(char|range)").search(raw, i):
        i = raw.find(b"endbf" + m[1], m.end())
        if i < 0: break
        block = raw[m.end():i]
        if m[1] == b"char": out.update((val(c), val(u)) for c, u in re.findall(rb"<([0-9A-Fa-f\s]+)>\s*<([0-9A-Fa-f\s]*)>", block)); continue
        for lo, hi, u, many in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(?:<([0-9A-Fa-f\s]*)>|\[([^\]]*)\])", block):
            n, a, b = len(lo)//2, int(lo, 16), int(hi, 16); total += max(0, b-a+1)
            if total > 200_000: raise Unsupported("a /ToUnicode table that is too large")
            if len(lo) % 2 or len(hi) != len(lo): continue
            if many: us = [val(x) for x in re.findall(rb"<([0-9A-Fa-f\s]*)>", many)]
            else: f = val(u); us = [f[:-2] + ((int.from_bytes(f[-2:], "big")+k) & 0xFFFF).to_bytes(2, "big") for k in range(b-a+1)] if len(f) >= 2 else []
            out.update(((a+k).to_bytes(n, "big"), x) for k, x in enumerate(us[:max(0, b-a+1)]))
    return {c: u for c, u in out.items() if c and u and len(u) % 2 == 0}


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
            else: raise Unsupported("text with bytes that are not valid in its encoding")      # readers disagree on what to do with these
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
            else: cid = self.codes.get(c, 0)
            u = self.text(c, cid)
            if u: self.used.setdefault(cid, collections.Counter())[u] += 1
            out.append((cid.to_bytes(2, "big"), c == b" "))
        return out

    def finish(self, add):
        pick = lambda cid, n: max(n, key=lambda u: (n[u], u == self.uni.get(cid)))      # two characters can share a glyph: the more frequent one wins
        rows = [(b"%04x" % cid, pick(cid, n).hex().encode()) for cid, n in sorted(self.used.items())]; L = [HEAD]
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
    i, image = 0, None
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
        if kind == "word" and m["word"] == b"BI": image = j
        if kind == "word" and m["word"] == b"ID": j = after_image(b, j, b[image:m.start()] if image is not None else b"")
        i = j


WS = b"\0\t\n\f\r "


def after_image(b, i, head):
    """Where an inline image ends. i is just after ID. The data can hold any bytes, also "EI", so its length must be known."""
    d, key = {}, None
    for t in re.findall(rb"/[^\s/\[\]<>()]+|\[[^\]]*\]|<<.*?>>|[^\s/\[\]<>()]+", head, re.S):
        if key is None: key = t.lstrip(b"/")
        else: d[key] = t; key = None
    get = lambda *k: next((d[x] for x in k if x in d), None); f = get(b"F", b"Filter"); f = re.findall(rb"/(\w+)", f) if f else []; i += b[i:i+2] == b"\r\n" or 0
    if b[i:i+1] and b[i] in WS: i += 1
    first = f[0].decode() if f else None; end = None
    try:
        if first is None:
            w, h = int(get(b"W", b"Width")), int(get(b"H", b"Height")); cs = get(b"CS", b"ColorSpace") or b""
            if get(b"IM", b"ImageMask") == b"true": bits = 1
            else: bits = int(get(b"BPC", b"BitsPerComponent")) * (1 if cs[:1] == b"[" else {b"/G": 1, b"/DeviceGray": 1, b"/RGB": 3, b"/DeviceRGB": 3, b"/CMYK": 4, b"/DeviceCMYK": 4}[cs])
            end = i + h*((w*bits+7)//8)
        elif first in ("Fl", "FlateDecode"):
            z = zlib.decompressobj(); at = i
            while at < len(b) and not z.eof:
                left = b[at:at+4096]; at += len(left)
                while left and not z.eof: z.decompress(left, 1 << 20); left = z.unconsumed_tail
            if z.eof: end = at - len(z.unused_data)
        elif first in ("AHx", "ASCIIHexDecode"): end = b.index(b">", i) + 1
        elif first in ("A85", "ASCII85Decode"): end = b.index(b"~>", i) + 2
        elif first in ("RL", "RunLengthDecode"):
            end = i
            while b[end] != 128: end += b[end] + 2 if b[end] < 128 else 2
            end += 1
        elif len(e := [m.start() for m in re.finditer(rb"EI(?=[\0\t\n\f\r ]|$)", b[i:])]) == 1: end = i + e[0]                # other filters: only if there is no doubt
    except (KeyError, TypeError, ValueError, IndexError, zlib.error): pass
    m = re.compile(rb"[\0\t\n\f\r ]*EI(?=[\0\t\n\f\r /\[(<%]|$)").match(b, end) if end is not None else None
    if not m: raise Unsupported("an inline image whose end is not certain")
    return m.end()


def number(t): return float(t[1]) if t[0] == "word" and re.fullmatch(rb"[+-]?(\d+\.?\d*|\.\d+)", t[1]) else 0.0


class Repair:
    def __init__(self, reader):
        self.w = PdfWriter(clone_from=reader); self.fonts, self.seen, self.dicts = {}, {}, {}
        for o in list(self.w._objects):
            for f in inner(o):
                if f.get("/Subtype") == "/Type0" and "/DescendantFonts" in f and needs_repair(f): self.fonts[id(f)] = Font(f)

    def run(self):
        if not self.fonts: return set()
        for page in self.w.pages:
            c, res = page.get("/Contents"), page.get("/Resources"); c = c.get_object() if c is not None else None
            if c is None or not self.touches(res): continue
            if isinstance(c, ArrayObject):                 # a string and its operator may be in different parts, so join them
                one = StreamObject(); one.set_data(b"\n".join(x.get_object().get_data() for x in c if isinstance(x.get_object(), StreamObject))); c = one.flate_encode(); page[NameObject("/Contents")] = self.w._add_object(c)
            self.stream(c, res, State())
        every = [d for o in self.w._objects for d in inner(o)]; looks = set()
        for d in every:
            for a in d["/AP"].get_object().values() if "/AP" in d else ():
                a = a.get_object(); looks |= {id(x.get_object()) for x in (a.values() if isinstance(a, DictionaryObject) and not isinstance(a, StreamObject) else [a])}
        for d in every:                                    # forms, patterns and annotations that no page draws by name
            if isinstance(d, StreamObject) and id(d) not in self.seen and (d.get("/Subtype") == "/Form" or "/PatternType" in d or id(d) in looks): self.stream(d, d.get("/Resources"), State(called=True))
            elif d.get("/Subtype") == "/Type3" and any(b"Tf" in p.get_object().get_data() for p in (d["/CharProcs"].get_object().values() if "/CharProcs" in d else ())): raise Unsupported("a Type 3 font that is drawn with other fonts")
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
            f.finish(self.w._add_object); done.add((readable(f.obj.get("/BaseFont", "/?"))[1:], f.name))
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

    def touches(self, res, seen=None):
        """Can content with these resources show one of the fonts?"""
        seen = set() if seen is None else seen; r = res.get_object() if res is not None else None
        if r is None or id(r) in seen: return False
        seen.add(id(r))
        if any("/Font" in g.get_object() and id(g.get_object()["/Font"].get_object()[0].get_object()) in self.fonts for g in self.names(r, "/ExtGState").values() if isinstance(g.get_object(), DictionaryObject)): return True
        return self.uses(r) or any(self.touches(x.get_object().get("/Resources"), seen) for x in self.names(r, "/XObject").values() if isinstance(x.get_object(), StreamObject))

    def stream(self, s, res, st):
        """Rewrite one content stream. Returns what the result depends on in the state it was called with: 1 for the font, 2 for the word spacing."""
        d = self.font_dict(res)
        if d is not None: self.dicts[id(d)] = d
        fonts, xobj, gs = ({k: v.get_object() for k, v in self.names(res, n).items()} for n in ("/Font", "/XObject", "/ExtGState")); start = (st.font, st.size, st.tw)
        key = tuple(sorted((k, id(v)) for k, v in fonts.items() if id(v) in self.fonts)) + (() if "/Resources" in s else tuple(sorted((k, id(v)) for k, v in xobj.items())))
        if id(s) in self.seen:
            if self.seen[id(s)] is None: return 0      # a form that draws itself
            old, depends, before = self.seen[id(s)]
            if old != key or (depends & 1 and before[:2] != start[:2]) or (depends & 2 and before[2] != start[2]): raise Unsupported("one content stream used in two ways")
            return depends
        self.seen[id(s)] = None; depends = 0; data = s.get_data(); out, at, args = [], 0, []
        for t in tokens(data):
            kind, v, a, b = t
            if kind != "word" or re.match(rb"[-+.\d]|(true|false|null)$", v): args.append(t); continue
            if v == b"q": st.stack.append((st.font, st.size, st.tw, st.font_from_caller, st.tw_from_caller))
            elif v == b"Q":
                if st.stack: st.font, st.size, st.tw, st.font_from_caller, st.tw_from_caller = st.stack.pop()
            elif v == b"Tf" and len(args) >= 2:
                f = fonts.get(name_of(args[-2][1])) if args[-2][0] == "name" else None
                if f is None: raise Unsupported("a font name that is not in the font list")
                st.font, st.size, st.font_from_caller = id(f) if f is not None else None, number(args[-1]), False
            elif v == b"Tw" and args: st.tw, st.tw_from_caller = number(args[-1]), False
            elif v == b"gs" and args:
                g = gs.get(name_of(args[-1][1])) if args[-1][0] == "name" else None; f = g.get("/Font") if isinstance(g, DictionaryObject) else None
                if f is not None:
                    f = f.get_object()
                    if id(f[0].get_object()) in self.fonts: raise Unsupported("a graphics state that sets such a font")
                    st.font, st.size, st.font_from_caller = id(f[0].get_object()), float(f[1]), False
            elif v == b"Do" and args and args[-1][0] == "name":
                x = xobj.get(name_of(args[-1][1]))
                if isinstance(x, StreamObject) and x.get("/Subtype") == "/Form": depends |= self.stream(x, x.get("/Resources", res), State(st.font, st.size, st.tw, True)) & (st.font_from_caller + 2*st.tw_from_caller)
            elif v in (b"Tj", b"TJ", b"'", b'"') and args:
                if v == b'"' and len(args) >= 3: st.tw, st.tw_from_caller = number(args[-3]), False
                depends |= int(st.font_from_caller)
                if st.font in self.fonts:
                    if any(x[0] == "string" and b" " in x[1] for x in args): depends |= 2*st.tw_from_caller
                    if v == b"TJ": first = max((i for i, x in enumerate(args) if x[:2] == ("br", b"[")), default=0)
                    elif v == b'"': first = max(0, len(args)-3)
                    else: first = len(args)-1
                    new = self.show(self.fonts[st.font], v, args[first:], st)
                    if new is not None: out += [data[at:args[first][2]], new]; at = b
            args = []
        if out: self.replace(s, b"".join(out) + data[at:])
        self.seen[id(s)] = (key, depends, start); return depends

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
        if op == b'"': return b" %s Tw %s Tc T* [%s] TJ" % (args[0][1], args[1][1], body)
        return (b" T* " if op == b"'" else b" ") + b"[" + body + b"] TJ"


class State:
    def __init__(self, font=None, size=0.0, tw=0.0, called=False): self.font, self.size, self.tw, self.stack, self.font_from_caller, self.tw_from_caller = font, size, tw, [], called, called


def show_hex(run): return b"<" + run.hex().encode() + b">"


# Names are bytes, but pypdf reads them as text and writes them as UTF-8. That would rename fonts such as /#82l#82r (MS in Shift_JIS).
# While a file is being read, bytes that are not UTF-8 become private characters, and RawName writes them back as they were.
def _keep(b, errors="strict"): return "".join(chr(x if x < 128 else 0xF700+x) for x in bytes(b)), len(b)


codecs.register(lambda n: codecs.CodecInfo(name=n, encode=None, decode=_keep) if n == "cjk_pdf_repair_bytes" else None)
LOCK = threading.RLock(); KEPT = re.compile("[\uf780-\uf7ff]")


class RawName(NameObject):
    def renumber(self): return b"/" + b"".join(b"#%02X" % (ord(c)-0xF700) if KEPT.match(c) else NameObject("/" + c).renumber()[1:] for c in self[1:])


@functools.lru_cache(4096)
def name_of(b):
    """A name in page content, read the same way as the names in dictionaries"""
    raw = b"/" + NameObject.unnumber(b)
    try: return raw.decode("utf-8")
    except UnicodeDecodeError: return _keep(raw)[0]


def readable(name):
    """For messages: Japanese font names are often in Shift_JIS"""
    if not KEPT.search(name): return str(name)
    return bytes(ord(c)-0xF700 if KEPT.match(c) else ord(c) & 255 for c in name).decode("cp932", "replace")


def restore_names(o):
    if isinstance(o, DictionaryObject):
        for k in list(o):
            v = o.raw_get(k); n = RawName(v) if isinstance(v, NameObject) and KEPT.search(v) else v
            if any(KEPT.search(x) for x in o): del o[k]; dict.__setitem__(o, RawName(k) if KEPT.search(k) else k, n)     # all keys, to keep their order
            elif n is not v: dict.__setitem__(o, k, n)
            restore_names(n)
    elif isinstance(o, ArrayObject):
        for i, v in enumerate(list.__iter__(o)):
            if isinstance(v, NameObject) and KEPT.search(v): list.__setitem__(o, i, RawName(v))
            else: restore_names(v)


def inner(obj):
    """The dictionaries in this object, not following references: every object is visited on its own."""
    if isinstance(obj, DictionaryObject):
        yield obj
        for k in obj:
            if not isinstance(v := obj.raw_get(k), IndirectObject): yield from inner(v)
    elif isinstance(obj, ArrayObject):
        for v in list.__iter__(obj):
            if not isinstance(v, IndirectObject): yield from inner(v)


def needs_repair(font):
    enc = font.get("/Encoding")
    if not isinstance(enc, NameObject): return False
    if enc[1:] in ("Identity-H", "Identity-V"):
        info = font["/DescendantFonts"][0].get_object().get("/CIDSystemInfo"); info = info.get_object() if info is not None else {}
        return "/ToUnicode" not in font and str(info.get("/Registry")) == "Adobe" and str(info.get("/Ordering")) in ORDERINGS
    return enc[1:] in data() and not enc.startswith("/Adobe-")


def repair(src, dst=None):
    """Returns what was repaired, as {(font, map)}. Writes dst only if there was something to repair."""
    with LOCK:
        old, NameObject.CHARSETS = NameObject.CHARSETS, ("utf-8", "cjk_pdf_repair_bytes")
        try:
            reader = PdfReader(src)
            if reader.is_encrypted: raise Unsupported("encrypted files are not supported")
            r = Repair(reader)
        finally: NameObject.CHARSETS = old
    done = r.run()
    if done and dst:
        for i, o in enumerate(r.w._objects):
            if isinstance(o, NameObject) and KEPT.search(o): r.w._objects[i] = RawName(o)
            else: restore_names(o)
        r.w.write(dst)
    return done


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("input"); a.add_argument("output"); o = a.parse_args()
    if os.path.exists(o.output): sys.exit(f"{o.output} exists already")
    try: done = repair(o.input, o.output)
    except Exception as e: sys.exit(f"could not repair {o.input}: {e}")
    for font, name in sorted(done): print(f"repaired {font} ({name})")
    print(f"wrote {o.output}" if done else "nothing to repair, no file written")


if __name__ == "__main__": main()
