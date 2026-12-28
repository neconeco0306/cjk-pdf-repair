# cjk-pdf-repair

Makes the text of Japanese, Chinese and Korean PDFs readable for programs that lose it.

Many such PDFs, old and new, name a character map (`90ms-RKSJ-H`, `GBK-EUC-H`, `KSCms-UHC-H`, ...) or a set of numbered glyphs (Adobe-Japan1), but do not say which characters they stand for. A PDF reader without the right tables drops the text or returns other characters, usually without an error.

This tool rewrites the text in those PDFs so that no such table is needed.

```
pip install -r requirements.txt
python3 cjk_pdf_repair.py invoice.pdf invoice-repaired.pdf
```

```
repaired MS-Gothic (90ms-RKSJ-H)
wrote invoice-repaired.pdf
```

From Python: `cjk_pdf_repair.repair("in.pdf", "out.pdf")` returns what it repaired, or an empty set (and writes nothing) if there was nothing to repair.

It needs only [pypdf](https://github.com/py-pdf/pypdf). There is no OCR, no AI model and no network access. The original file is not changed.

## Does it work?

**In 21 setups of 19 readers.** The 16 test PDFs of [cjk-pdf-survival](https://github.com/neconeco0306/cjk-pdf-survival), one per character map, read before and after the repair:

| Reader | Read correctly before | After |
|---|---|---|
| pdf.js, unpdf, pdf-parse, Poppler without `poppler-data` | 0 of 16 | 16 |
| pdf-reader (Ruby), smalot/pdfparser (PHP), pdf-extract (Rust) | 0 | 16 |
| ledongthuc/pdf (Go) | 2 | 15, not the vertical one |
| lopdf (Rust) | 6 | 16 |
| pypdf | 11 | 16 |
| pdf2json | 12 | 16 |
| pypdfium2 without a CJK font | 15 | 15, not the vertical one |
| pdfminer.six, pdfplumber, PyMuPDF, MarkItDown, docling-parse, PDFBox, PdfPig, pdf.js with map files, unpdf with `pdfjs-dist` | 16 | 16 |

**On real files.** 98 different PDFs on one Japanese user's Mac name such a map. 74 were repaired, 13 were refused because they are encrypted, and 11 name a map but never use it. Read with pdf.js 6.5.438, up to 12 pages each:

| | Characters, spaces not counted |
|---|---|
| Default settings | 121,092 |
| Default settings, after the repair | 216,309 |
| With pdf.js's own map files, for comparison | 216,309 |

In 72 of the 74 files the text was identical to what pdf.js reads with its own map files. In the other two, only the kind of dash or wave dash differed. Drawn by macOS, the first 4 pages of every file (151 pages) were identical before and after, pixel by pixel.

**On public files.** In [a sample of 651 Japanese PDFs from public websites](https://github.com/neconeco0306/japanese-pdf-survey), 76 lost half or more of their Japanese in pdf.js with default settings. 64 of them were repaired, and pdf.js then returned as many Japanese characters as with its map files. The other 12 are encrypted.

**On screen.** Apps that show PDFs with pdf.js, but without its map files, leave these characters blank on the page too. I made four PDFs (XeLaTeX with Fandol fonts, dvipdfmx with embedded HaranoAji fonts and with fonts that are not embedded, and ReportLab) and drew them in Chrome with pdf.js 5.4.296. Without the map files, only the Latin text and digits appeared. The repaired copies, still without the map files, looked the same as the originals with them, pixel by pixel. `check/` has the test.

**In search.** I turned 1,129 paragraphs from [JSQuAD](https://github.com/yahoojapan/JGLUE) into one-page PDFs, and read 112 of them with a reader that loses the text. A simple keyword search then never had the right document in its top 5, for 429 questions about those 112. It never came back empty either: it always returned other documents. After the repair the rate was 66.7%, the same as with undamaged text.

## What it does to the file

- The text of each affected font is rewritten from the old encoding to glyph numbers (`Identity-H`), and a table from those numbers to characters (`/ToUnicode`) is added. Fonts, positions and everything else on the page stay as they are.
- `Identity-H` fonts that use an Adobe character collection such as Adobe-Japan1 and have no `/ToUnicode` get one.
- Characters come out the way people type them in a search box. Adobe's own tables describe the exact glyph, so `逢` would be followed by an invisible variation selector, and a space could be a different kind of space. The tool removes those.

## Limits

- Keep the original. The whole file is written again, so a digital signature is no longer valid, and hidden older revisions are gone.
- Encrypted files are refused, also those that open without a password. So are files that the tool cannot rewrite safely, for example when one drawing is used twice with different fonts, or when the text has bytes that are not valid in its encoding.
- It does not embed fonts. If the font is not in the PDF, the result breaks a rule of the PDF standard, which allows `Identity-H` only with embedded fonts (ISO 32000-1, 9.7.5.2). All the readers above accept it, but it is not suitable for archiving.
- If a reader draws the page as an image and has no Japanese font, that is a different problem: see [pdf-missing-cjk](https://github.com/neconeco0306/pdf-missing-cjk).
- It does not help with scans, or with fonts that have a private encoding and no hint of what the characters are.
- A `/ToUnicode` table that is already there is trusted, even if it is wrong.
- The byte `5C` becomes `¥` in Japanese fonts, as it is drawn, not `\`.
- In a few cases two characters share one glyph number, such as `昻` and `昂` in `90ms-RKSJ-H`. If a font in the PDF uses both, both come out as the more frequent one.
- Text in form fields keeps the old font, because what is typed later needs it.

`cmaps.zip` holds unmodified files from Adobe's [cmap-resources](https://github.com/adobe-type-tools/cmap-resources) and [mapping-resources-pdf](https://github.com/adobe-type-tools/mapping-resources-pdf), under their BSD license, which is included. `build_data.py` builds it. The rest is MIT licensed.

`python3 test/test.py` runs the tests. The first version, online for about 20 minutes on 2026-12-28, used another method that broke files for pypdf, pdfminer.six, pdfplumber and MarkItDown. If you have it, please download the tool again.

Written with an AI assistant (Claude).

---

## 日本語

日本語・中国語・韓国語のPDFには、文字を読むための変換表の「名前」だけが書いてあり、表そのものが入っていない物があります。表を持っていない道具で読むと、**文字が黙って消えたり、別の字になったりします**。

この道具は、表がなくても読める形に、PDFの中の文字を書き直します。見た目は変わりません。元のファイルはそのまま残し、直した物を別のファイルに書き出します。

```
python3 cjk_pdf_repair.py 請求書.pdf 直した請求書.pdf
```

AIに渡す前や、検索に入れる前に使ってください。
