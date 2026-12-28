# cjk-pdf-repair

> **Do not use this yet.** A test with 21 readers found that the repaired files work in pdf.js, unpdf, pdf-parse, Poppler and lopdf, but *stop* working in pypdf, pdfminer.six, pdfplumber and MarkItDown, which could read the originals. I am changing the method.

Makes the text of older Japanese, Chinese and Korean PDFs readable for programs that lose it.

Many such PDFs name a character map (`90ms-RKSJ-H`, `GBK-EUC-H`, `KSCms-UHC-H`, ...) but do not include it. A PDF reader without that map drops the text or returns other characters, usually without an error. [cjk-pdf-survival](https://github.com/neconeco0306/cjk-pdf-survival) shows which readers do this.

This tool puts the missing maps into the PDF. After that, the reader does not need its own copy.

```
pip install -r requirements.txt
python3 cjk_pdf_repair.py invoice.pdf invoice-repaired.pdf
```

```
added the map for MS-Gothic (90ms-RKSJ-H)
wrote invoice-repaired.pdf
```

From Python: `cjk_pdf_repair.repair("in.pdf", "out.pdf")` returns what it added, or an empty set (and writes nothing) if there was nothing to repair.

It needs only [pypdf](https://github.com/py-pdf/pypdf). There is no OCR, no AI model and no network access.

## Does it work?

**On real files.** 85 different PDFs on one Japanese user's Mac that name such a map, read with pdf.js 6.5.438, up to 12 pages each:

| | Characters, spaces not counted |
|---|---|
| pdf.js, default settings | 133,741 |
| pdf.js, default settings, after the repair | 228,958 |
| pdf.js with its own map files, for comparison | 228,958 |

In 83 of the 85 files the text was identical to what pdf.js reads with its own map files. In the other two, only the kind of dash or wave dash differed. The first 4 pages of every file, 166 pages in all, looked exactly the same before and after when drawn by macOS.

**In other readers.** [cjk-pdf-survival](https://github.com/neconeco0306/cjk-pdf-survival) tests this tool with readers in nine languages.

**In search.** I turned 1,129 paragraphs from [JSQuAD](https://github.com/yahoojapan/JGLUE) into one-page PDFs, and read 112 of them with a reader that loses the text. A simple keyword search then found none of those 112 documents in its top 5, for 429 questions about them. It never came back empty: it always returned other documents. After the repair the rate was 66.7%, the same as with undamaged text.

## What it does to the file

- For each font that names one of the maps in the PDF standard (ISO 32000-1, Table 118), it replaces the name with the map itself, and adds a `/ToUnicode` map if there is none.
- For `Identity-H` fonts that use an Adobe character collection such as Adobe-Japan1 and have no `/ToUnicode`, it adds one.
- The original bytes stay in place and the changes are appended. The file grew by 80 KB in the median and 290 KB at most.

Characters come out the way people type them in a search box. Adobe's own tables describe the exact glyph, so `逢` would be followed by an invisible variation selector, and a space could be a different kind of space. The tool removes those.

## Limits

- It does not embed fonts. If a reader draws the page as an image and has no Japanese font, that is a different problem: see [pdf-missing-cjk](https://github.com/neconeco0306/pdf-missing-cjk).
- Encrypted files are refused, also those that open without a password.
- Adding data after a digital signature may make a viewer say that the document was changed. Keep the original.
- It does not help with scans, or with fonts that have a private encoding and no hint of what the characters are.
- A `/ToUnicode` map that is already there is kept, even if it is wrong.
- The byte `5C` becomes `¥` in Japanese fonts, as it is drawn, not `\`.

`cmaps.zip` holds unmodified files from Adobe's [cmap-resources](https://github.com/adobe-type-tools/cmap-resources) and [mapping-resources-pdf](https://github.com/adobe-type-tools/mapping-resources-pdf), under their BSD license, which is included. `build_data.py` builds it. The rest is MIT licensed.

`python3 test/test.py` runs the tests. Written with an AI assistant (Claude).

---

## 日本語

古い日本語・中国語・韓国語のPDFには、文字を読むための変換表の「名前」だけが書いてあり、表そのものが入っていない物があります。表を持っていない道具で読むと、**文字が黙って消えたり、別の字になったりします**。

この道具は、足りない表をPDFの中に入れます。見た目は変わらず、元のファイルも書き換えません。

```
python3 cjk_pdf_repair.py 請求書.pdf 直した請求書.pdf
```

AIに渡す前や、検索に入れる前に使ってください。
