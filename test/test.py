import io, os, re, sys, unittest
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(H))
import cjk_pdf_repair as c
from pypdf import PdfReader, PdfWriter


def read_map(raw):
    """A second, separate reader for ToUnicode maps: {code: text}"""
    out = {}
    for block in re.findall(rb"beginbfrange(.*?)endbfrange", raw, re.S):
        for lo, hi, u in re.findall(rb"<(\w+)> <(\w+)> <(\w+)>", block):
            assert lo[:-2] == hi[:-2]; u = bytes.fromhex(u.decode())
            for i in range(int(hi, 16)-int(lo, 16)+1): out[(int(lo, 16)+i).to_bytes(len(lo)//2, "big")] = (u[:-1] + bytes([u[-1]+i])).decode("utf-16-be")
    return out


class T(unittest.TestCase):
    def test_tables_against_python_codecs(self):
        for name, codec, text in (("90ms-RKSJ-H", "cp932", "請求書 逢芦飴 髙﨑① ～ ｱｲｳ"), ("EUC-H", "euc_jp", "請求書 逢"), ("GBK-EUC-V", "gbk", "发票 合计"), ("ETen-B5-H", "big5", "發票 有限公司"), ("KSCms-UHC-H", "cp949", "청구서 똠"),
                                  ("UniJIS-UTF16-H", "utf-16-be", "請求書 𠮟"), ("UniGB-UCS2-V", "utf-16-be", "发票")):
            m = read_map(c.to_unicode(name))
            for ch in text: self.assertEqual(m.get(ch.encode(codec)), ch, name)
        self.assertEqual(read_map(c.to_unicode("90ms-RKSJ-H"))[b"\\"], "¥")
        self.assertEqual(read_map(c.to_unicode("H"))["請".encode("euc_jp").translate(bytes(i & 127 for i in range(256)))], "請")

    def test_no_invisible_characters(self):
        for name in [n for n in c.data() if not n.startswith("Adobe")] + list(c.ORDERINGS):
            if name.startswith("Uni"): continue
            for code, s in read_map(c.to_unicode(name)).items(): self.assertNotRegex(s, "[\u2000-\u200f\ufe00-\ufe0f\U000e0100-\U000e01ef]", (name, code))

    def test_every_map_is_the_same_after_writing(self):
        for name in c.data():
            if name.startswith("Adobe"): continue
            spaces, codes, _ = c.cmap(name); raw = c.embedded(name); back = {}
            for lo, hi, cid in re.findall(rb"<(\w+)> <(\w+)> (\d+)", raw.split(b"endcodespacerange")[1]):
                for i in range(int(hi, 16)-int(lo, 16)+1): back[(int(lo, 16)+i).to_bytes(len(lo)//2, "big")] = int(cid)+i
            self.assertEqual(back, codes, name); self.assertTrue(spaces, name)

    def test_repair(self):
        src, dst = os.path.join(H, "ja-90ms-RKSJ-H.pdf"), io.BytesIO(); self.assertEqual(c.repair(src, dst), {("MS-Gothic", "90ms-RKSJ-H")})
        with open(src, "rb") as f: self.assertTrue(dst.getvalue().startswith(f.read()))       # the original bytes stay as they are
        font = PdfReader(dst).pages[0]["/Resources"]["/Font"]["/F1"]; self.assertEqual(font["/Encoding"]["/CMapName"], "/90ms-RKSJ-H")
        self.assertEqual(read_map(font["/ToUnicode"].get_data())["請".encode("cp932")], "請")
        self.assertEqual(c.repair(dst), set())                                             # a second run finds nothing to do

    def test_leaves_other_files_alone(self):
        dst = io.BytesIO(); self.assertEqual(c.repair(os.path.join(H, "control.pdf"), dst), set()); self.assertEqual(dst.getvalue(), b"")
        w = PdfWriter(); w.add_blank_page(9, 9); w.encrypt("x", algorithm="RC4-128"); b = io.BytesIO(); w.write(b)
        with self.assertRaises(ValueError): c.repair(b)


unittest.main()
