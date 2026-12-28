#!/usr/bin/env python3
"""cjk_pdf_repair.py IN.pdf OUT.pdf

Older Japanese, Chinese and Korean PDFs often name a character map (90ms-RKSJ-H, GBK-EUC-H, ...) without including it.
A reader that does not have that map loses the text or returns wrong characters. This puts the maps into the PDF:
the character map itself as /Encoding, and a /ToUnicode map made from it. Nothing else in the file is changed.
"""
import argparse, functools, os, re, sys, unicodedata, zipfile

from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject, NameObject, NumberObject, StreamObject, TextStringObject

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


def runs(table, step):
    """Join neighbours into ranges: only the last byte of the code may change."""
    out = []
    for c in sorted(table, key=lambda c: (len(c), c)):
        v = table[c]
        if out:
            lo, hi, first = out[-1]
            if len(c) == len(lo) and c[:-1] == lo[:-1] and c[-1] == hi[-1]+1 and v == step(first, c[-1]-lo[-1]): out[-1][1] = c; continue
        out.append([c, c, v])
    return out


def write_map(name, order, wmode, spaces, kind, ranges, show):
    L = ["/CIDInit /ProcSet findresource begin", "12 dict begin", "begincmap", "/CIDSystemInfo", "<< /Registry (Adobe)", f"/Ordering ({order})", "/Supplement 0", ">> def",
         f"/CMapName /{name} def", f"/CMapType {2 if kind == 'bf' else 1} def"] + ([f"/WMode {wmode} def"] if kind == "cid" else [])
    L += [f"{len(spaces)} begincodespacerange"] + [f"<{a.decode()}> <{b.decode()}>" for a, b in spaces] + ["endcodespacerange"]
    for i in range(0, len(ranges), 100):
        part = ranges[i:i+100]; L += [f"{len(part)} begin{kind}range"] + [f"<{a.hex()}> <{b.hex()}> {show(v)}" for a, b, v in part] + [f"end{kind}range"]
    return "\n".join(L + ["endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end", ""]).encode()


def next_unicode(u, i):
    low = u[-1] + i                                       # the last byte must not overflow either
    return u[:-1] + bytes([low]) if low < 256 else None


@functools.lru_cache(None)
def to_unicode(name):
    """name: a character map, or a character collection such as Japan1 for fonts whose codes are the CIDs"""
    if name in ORDERINGS: spaces, table = [(b"0000", b"FFFF")], {c.to_bytes(2, "big"): u for c, u in cid_to_unicode(name).items()}
    else:
        spaces, codes, order = cmap(name); uni = cid_to_unicode(order)
        if name.startswith("Uni"): table = {c: c for c in codes}                      # these codes are Unicode already
        else: table = {c: u for c, cid in codes.items() if (u := by_codec(name, c) or uni.get(cid))}
    return write_map("Adobe-Identity-UCS", "UCS", 0, spaces, "bf", runs(table, next_unicode), lambda u: f"<{u.hex()}>")


@functools.lru_cache(None)
def embedded(name):
    spaces, codes, order = cmap(name)
    return write_map(name, order, int(name.endswith("V")), spaces, "cid", runs(codes, lambda v, i: v+i), str)


def stream(raw, **entries):
    s = StreamObject(); s.set_data(raw); s = s.flate_encode()
    for k, v in entries.items(): s[NameObject("/" + k)] = v
    return s


def type0_fonts(obj):
    """Font dictionaries in this object, not following references: every object is visited on its own."""
    if isinstance(obj, DictionaryObject):
        if obj.get("/Subtype") == "/Type0" and "/DescendantFonts" in obj: yield obj
        for k in obj:
            if not isinstance(v := obj.raw_get(k), IndirectObject): yield from type0_fonts(v)
    elif isinstance(obj, ArrayObject):
        for v in list.__iter__(obj):
            if not isinstance(v, IndirectObject): yield from type0_fonts(v)


def plan(font):
    """(character map to put in, key for the ToUnicode map), either may be None"""
    enc = font.get("/Encoding"); has = "/ToUnicode" in font
    if not isinstance(enc, NameObject): return None, None
    enc = enc[1:]
    if enc in ("Identity-H", "Identity-V"):
        if has: return None, None
        info = font["/DescendantFonts"][0].get_object().get("/CIDSystemInfo", {}); info = info.get_object()
        order = str(info.get("/Ordering", ""))
        return None, order if str(info.get("/Registry")) == "Adobe" and order in ORDERINGS else None
    if enc in data() and not enc.startswith("Adobe-"): return enc, None if has else enc
    return None, None


def repair(src, dst=None):
    """Returns what was added, as {(font, map)}. Writes dst only if there was something to add."""
    reader = PdfReader(src)
    if reader.is_encrypted: raise ValueError("encrypted files are not supported")
    w = PdfWriter(reader, incremental=True); made, done = {}, set()

    def once(key, make):
        if key not in made: made[key] = w._add_object(make())
        return made[key]
    for obj in list(w._objects):
        for font in type0_fonts(obj):
            enc, uni = plan(font)
            if enc:
                font[NameObject("/Encoding")] = once(("enc", enc), lambda: stream(embedded(enc), Type=NameObject("/CMap"), CMapName=NameObject("/" + enc), WMode=NumberObject(int(enc.endswith("V"))),
                    CIDSystemInfo=DictionaryObject({NameObject("/Registry"): TextStringObject("Adobe"), NameObject("/Ordering"): TextStringObject(cmap(enc)[2]), NameObject("/Supplement"): NumberObject(0)})))
            if uni: font[NameObject("/ToUnicode")] = once(("uni", uni), lambda: stream(to_unicode(uni)))
            if enc or uni: done.add((str(font.get("/BaseFont", "?"))[1:], enc or "Identity, Adobe-" + uni))
    if done and dst: w.write(dst)
    return done


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("input"); a.add_argument("output"); o = a.parse_args()
    if os.path.exists(o.output): sys.exit(f"{o.output} exists already")
    try: done = repair(o.input, o.output)
    except Exception as e: sys.exit(f"could not repair {o.input}: {e}")
    for font, name in sorted(done): print(f"added the map for {font} ({name})")
    print(f"wrote {o.output}" if done else "nothing to repair, no file written")


if __name__ == "__main__": main()
