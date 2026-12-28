import io, os, re, sys, time, unittest, zlib
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(H))
import cjk_pdf_repair as c
from pypdf import PdfReader, PdfWriter


J = lambda t: t.encode("cp932")
FONT = b"<</Type/Font/Subtype/Type0/BaseFont/MS-Gothic/Encoding/90ms-RKSJ-H/DescendantFonts[<</Type/Font/Subtype/CIDFontType2/BaseFont/MS-Gothic/CIDSystemInfo<</Registry(Adobe)/Ordering(Japan1)/Supplement 2>>/DW 1000>>]>>"


def pdf(content, extra=b"", more=(), page=b""):
    """A one-page PDF: 5 is the font, `more` starts at 6"""
    stream = lambda d, b: b"<<%s/Length %d>>stream\n%s\nendstream" % (d, len(b), b)
    objs = [b"<</Type/Catalog/Pages 2 0 R%s>>" % extra, b"<</Type/Pages/Kids[3 0 R]/Count 1>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>%s>>>>" % page, stream(b"", content), FONT]
    objs += [o if isinstance(o, bytes) else stream(*o) for o in more]; out, at = b"%PDF-1.5\n", []
    for n, o in enumerate(objs, 1): at.append(len(out)); out += b"%d 0 obj\n%s\nendobj\n" % (n, o)
    return io.BytesIO(out + b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs)+1) + b"".join(b"%010d 00000 n \n" % a for a in at) + b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objs)+1, len(out)))


def fixed(src):
    """(reader, contents of page 1, {glyph number in hex: text})"""
    dst = io.BytesIO(); c.repair(src, dst); r = PdfReader(dst); f = r.pages[0]["/Resources"]["/Font"]["/F1"]; assert f["/Encoding"] == "/Identity-H"
    return r, r.pages[0]["/Contents"].get_data(), {k.hex(): v.decode("utf-16-be") for k, v in c.read_to_unicode(f["/ToUnicode"].get_data()).items()}


def shown(content, m): return ["".join(m[h[i:i+4]] for i in range(0, len(h), 4)) for h in re.findall(r"<([0-9a-f]+)>", content.decode("latin-1"))]


class T(unittest.TestCase):
    def test_tables(self):
        for name, codec, text in (("90ms-RKSJ-H", "cp932", "請求書 逢芦飴 髙﨑① ～ ｱｲｳ"), ("EUC-H", "euc_jp", "請求書 逢"), ("GBK-EUC-V", "gbk", "发票 合计"), ("ETen-B5-H", "big5", "發票 有限公司"), ("KSCms-UHC-H", "cp949", "청구서 똠")):
            for ch in text: self.assertEqual(c.by_codec(name, ch.encode(codec)).decode("utf-16-be"), ch); self.assertIn(ch.encode(codec), c.cmap(name)[1])
        self.assertEqual(c.by_codec("90ms-RKSJ-H", b"\\").decode("utf-16-be"), "¥")
        for order in c.ORDERINGS:
            for cid, u in c.cid_to_unicode(order).items(): self.assertNotRegex(u.decode("utf-16-be", "replace"), "[\u2000-\u200f\ufe00-\ufe0f\U000e0100-\U000e01ef]", (order, cid))

    def test_every_character_map_can_be_read(self):
        for name in c.data():
            if not name.startswith("Adobe"): spaces, codes, order = c.cmap(name); self.assertTrue(spaces and len(codes) > 90 and order in c.ORDERINGS, name)

    def test_operators(self):
        text = J("表示 A"); esc = text.replace(b"\\", b"\\\\")                       # the second byte of 表 is a backslash
        r, got, m = fixed(pdf(b"q BT /F1 10 Tf (" + esc + b") Tj [(" + esc + b") -120 <" + J("合計").hex().encode() + b">] TJ T* (" + J("金額") + b") ' 2 0 (" + J("株") + b") \" ET Q\n0 0 5 5 re f"))
        self.assertEqual(shown(got, m), ["表示 A", "表示 A", "合計", "金額", "株"]); self.assertIn(b"-120", got); self.assertIn(b"T* [", got); self.assertIn(b"2 Tw 0 Tc T* [", got); self.assertTrue(got.endswith(b"\n0 0 5 5 re f"))

    def test_word_spacing_becomes_a_shift(self):
        _, got, m = fixed(pdf(b"BT /F1 10 Tf 5 Tw (" + J("合 計") + b") Tj ET")); self.assertIn(b"-500.0000", got); self.assertEqual("".join(shown(got, m)), "合 計")
        _, got, _ = fixed(pdf(b"BT /F1 10 Tf 5 Tw (" + J("合　計") + b") Tj ET")); self.assertNotIn(b"-500", got)   # not for the wide space

    def test_inline_image_and_comment_stay(self):
        img = b"BI /W 8 /H 1 /BPC 8 /CS /G ID (\x81) Tj \xff EI"
        _, got, m = fixed(pdf(b"% (note) Tj\n" + img + b" BT /F1 9 Tf (" + J("計") + b") Tj ET")); self.assertTrue(got.startswith(b"% (note) Tj\n" + img)); self.assertEqual(shown(got, m), ["計"])

    def test_forms(self):
        form = (b"/Type/XObject/Subtype/Form/BBox[0 0 9 9]/Resources<</Font<</G 5 0 R>>>>", b"BT /G 9 Tf (" + J("印") + b") Tj ET")
        r, got, m = fixed(pdf(b"/X Do /X Do BT /F1 9 Tf (" + J("計") + b") Tj ET", more=[form], page=b"/XObject<</X 6 0 R>>")); x = r.pages[0]["/Resources"]["/XObject"]["/X"].get_data()
        self.assertEqual((shown(x, m), shown(got, m)), (["印"], ["計"]))
        src = pdf(b"BT /F1 9 Tf (" + J("計") + b") Tj ET", more=[form]).getvalue().replace(b"/Contents 4 0 R", b"/Annots[<</Type/Annot/Subtype/Stamp/Rect[0 0 9 9]/AP<</N 6 0 R>>>>]/Contents 4 0 R")
        r, _, m = fixed(io.BytesIO(src)); self.assertEqual(shown(r.pages[0]["/Annots"][0]["/AP"]["/N"].get_data(), m), ["印"])

    def test_contents_in_two_parts(self):
        src = pdf(b"BT /F1 9 Tf (" + J("計") + b")", more=[(b"", b"Tj (" + J("印") + b") Tj ET")]).getvalue().replace(b"/Contents 4 0 R", b"/Contents[4 0 R 6 0 R]")
        _, got, m = fixed(io.BytesIO(src)); self.assertEqual(shown(got, m), ["計", "印"])

    def test_a_bracket_in_a_string(self):
        for arr in (b"[(" + J("計") + b") -100 ([) 50 (" + J("印") + b")]", b"[(" + J("計") + b")<5b>(" + J("印") + b")]"):
            _, got, m = fixed(pdf(b"BT /F1 9 Tf " + arr + b" TJ ET")); self.assertEqual(shown(got, m), ["計", "[", "印"]); self.assertEqual(got.count(b"["), 1)

    def test_fonts_that_are_reached_in_other_ways(self):
        text = b"BT /F1 9 Tf (" + J("計") + b") Tj ET"; head = b"/Type/XObject/Subtype/Form/BBox[0 0 9 9]/Resources<</ProcSet[/PDF]>>"
        with self.assertRaises(c.Unsupported): c.repair(pdf(text + b" /X Do", more=[(head, text)], page=b"/XObject<</X 6 0 R>>"))      # the form has no font list, the page has
        two = pdf(text, more=[b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 9 9]/Contents 7 0 R/Resources<</ExtGState<</G<</Font[5 0 R 9]>>>>>>>>", (b"", b"/G gs BT (" + J("計") + b") Tj ET")]).getvalue()
        with self.assertRaises(c.Unsupported): c.repair(io.BytesIO(two.replace(b"/Kids[3 0 R]/Count 1", b"/Kids[3 0 R 6 0 R]/Count 2")))
        ap = pdf(text, more=[(b"/BBox[0 0 9 9]/Resources<</Font<</G 5 0 R>>>>", text.replace(b"F1", b"G"))]).getvalue().replace(b"/Contents 4 0 R", b"/Annots[<</Type/Annot/Subtype/Stamp/Rect[0 0 9 9]/AP<</N 6 0 R>>>>]/Contents 4 0 R")
        r, _, m = fixed(io.BytesIO(ap)); self.assertEqual(shown(r.pages[0]["/Annots"][0]["/AP"]["/N"].get_data(), m), ["計"])      # an appearance without /Subtype

    def test_no_space_before_the_string(self):
        _, got, m = fixed(pdf(b"BT 20 TL /F1 9 Tf 5 20 Td(" + J("計") + b")'(" + J("印") + b")'(" + J("合") + b")Tj ET")); self.assertEqual(shown(got, m), ["計", "印", "合"]); self.assertNotIn(b"TdT", got); self.assertNotIn(b"TJT", got)

    def test_inline_images_whose_end_is_hard_to_find(self):
        text = b" Q BT /F1 9 Tf (" + J("計") + b") Tj ET "; last = b"BI /W 4 /H 1 /BPC 8 /CS /G ID abcd\nEI"
        for img in (b"BI /W 2 /H 2 /BPC 8 /CS /G /F /AHx ID 00112233>EI", b"BI /W 4 /H 1 /BPC 8 /CS /G ID abcdEI", b"BI /W 9 /H 1 /BPC 8 /CS /G ID \x81 EI (\xffab\nEI", b"BI /W 3 /H 3 /IM true ID a%(\nEI", b"BI /W 9 /H 1 /BPC 8 /CS /G /F /Fl ID " + zlib.compress(b" EI ( EI ") + b"EI",
                    b"BI /W 4 /H 1 /BPC 8 /CS /G /F [/RL] ID \x03(EI \x80 EI"):
            _, got, m = fixed(pdf(b"q " + img + text + last)); self.assertEqual(shown(got, m), ["計"], img)
        with self.assertRaises(c.Unsupported): c.repair(pdf(b"BI /W 4 /H 1 /F /CCF ID ab EI cd EI" + text + last))

    def test_one_form_in_two_states(self):
        def two(form, content, extra=()): return pdf(content + b" BT /F1 9 Tf (" + J("計") + b") Tj ET", more=[(b"/Type/XObject/Subtype/Form/BBox[0 0 9 9]", form), *extra], page=b"/XObject<</X 6 0 R/Y 7 0 R>>")
        own = b"BT /F1 9 Tf (" + J("合 計") + b") Tj ET"; bare = b"BT (AB) Tj ET"; back = b"q /F1 9 Tf Q BT (AB) Tj ET"
        for form, content in ((own, b"5 Tw /X Do 30 Tw /X Do"), (bare, b"/Z 20 Tf /X Do"), (back, b"/F1 20 Tf /X Do /F1 10 Tf 5 Tw /X Do")):
            with self.assertRaises(c.Unsupported): c.repair(two(form, content))
        with self.assertRaises(c.Unsupported): c.repair(two(b"/Y Do", b"/F1 20 Tf /X Do /F1 10 Tf /X Do", [(b"/Type/XObject/Subtype/Form/BBox[0 0 9 9]", bare)]))
        for form, content in ((own, b"5 Tw /X Do /F1 3 Tf /X Do"), (own.replace(b" /F1", b" 1 Tw /F1"), b"5 Tw /X Do 9 Tw /X Do")): c.repair(two(form, content))      # these do not depend on the caller

    def test_names_that_are_not_utf8(self):
        src = pdf(b"BT /F1 9 Tf (" + J("計") + b") Tj /F#82l 9 Tf (" + J("印") + b") Tj ET").getvalue().replace(b"/F1 5 0 R", b"/F1 5 0 R/F\x82l 5 0 R").replace(b"/BaseFont/MS-Gothic", b"/BaseFont/#82l#82r")
        _, got, m = fixed(io.BytesIO(src)); self.assertEqual(shown(got, m), ["計", "印"]); dst = io.BytesIO(); self.assertEqual(c.repair(io.BytesIO(src), dst), {("ＭＳ", "90ms-RKSJ-H")}); self.assertIn(b"/#82l#82r", dst.getvalue()); self.assertIn(b"/F#82l ", dst.getvalue())

    def test_control_characters_use_the_maps_own_glyph(self): self.assertEqual((c.cmap("90ms-RKSJ-H")[1][b"\t"], c.cmap("GBK-EUC-H")[1][b"\t"]), (231, 7716))

    def test_two_characters_with_one_glyph(self):
        _, got, m = fixed(pdf(b"BT /F1 9 Tf (\xfa\xd0\x8d\x56\x8d\x56) Tj ET")); self.assertEqual(shown(got, m), [b"\x8d\x56".decode("cp932")*3])      # the more frequent one

    def test_hostile_to_unicode_is_quick(self):
        t = time.time(); self.assertEqual(c.read_to_unicode(b"beginbfchar "*50000), {}); self.assertLess(time.time()-t, 2)
        with self.assertRaises(c.Unsupported): c.read_to_unicode(b"beginbfrange " + b"<0000> <FFFF> <0000> "*64 + b"endbfrange")
        self.assertEqual(c.read_to_unicode(b"beginbfchar <41> < > <42> <004> <43> <0043> endbfchar"), {b"C": b"\0C"})

    def test_existing_to_unicode_wins(self):
        tu = (b"", b"begincmap 1 begincodespacerange <00> <FFFF> endcodespacerange 1 beginbfchar <" + J("計").hex().encode() + b"> <0041> endbfchar endcmap"); src = pdf(b"BT /F1 9 Tf (" + J("計") + b") Tj ET", more=[tu])
        src = io.BytesIO(src.getvalue().replace(b"/Encoding/90ms-RKSJ-H", b"/ToUnicode 6 0 R/Encoding/90ms-RKSJ-H")); _, got, m = fixed(src); self.assertEqual(shown(got, m), ["A"])

    def test_form_fields_keep_their_font(self):
        r, got, m = fixed(pdf(b"BT /F1 9 Tf (" + J("計") + b") Tj ET", b"/AcroForm<</Fields[]/DR<</Font<</F1 5 0 R>>>>>>")); self.assertEqual(shown(got, m), ["計"])
        self.assertEqual(r.trailer["/Root"]["/AcroForm"]["/DR"]["/Font"]["/F1"]["/Encoding"], "/90ms-RKSJ-H")

    def test_refused(self):
        with self.assertRaises(c.Unsupported): c.repair(pdf(b"BT /F1 9 Tf (A\x81 BC) Tj ET"))      # not valid Shift_JIS
        t3 = b"<</Type/Font/Subtype/Type3/FontBBox[0 0 9 9]/FontMatrix[1 0 0 1 0 0]/CharProcs<</a 7 0 R>>/Encoding<</Differences[97/a]>>/FirstChar 97/LastChar 97/Widths[9]>>"
        src = pdf(b"BT /F1 9 Tf (" + J("計") + b") Tj ET", more=[t3, (b"", b"BT /F1 9 Tf (" + J("計") + b") Tj ET")]).getvalue().replace(b"/F1 5 0 R", b"/F1 5 0 R/T 6 0 R")
        with self.assertRaises(c.Unsupported): c.repair(io.BytesIO(src))
        w = PdfWriter(); w.add_blank_page(9, 9); w.encrypt("x", algorithm="RC4-128"); b = io.BytesIO(); w.write(b)
        with self.assertRaises(c.Unsupported): c.repair(b)

    def test_files(self):
        src, dst = os.path.join(H, "ja-90ms-RKSJ-H.pdf"), io.BytesIO(); self.assertEqual(c.repair(src, dst), {("MS-Gothic", "90ms-RKSJ-H")}); self.assertIn("請求書 合計金額 株式会社", PdfReader(dst).pages[0].extract_text())
        self.assertEqual(c.repair(dst), set())                                             # a second run finds nothing to do
        out = io.BytesIO(); self.assertEqual(c.repair(os.path.join(H, "control.pdf"), out), set()); self.assertEqual(out.getvalue(), b"")


unittest.main()
