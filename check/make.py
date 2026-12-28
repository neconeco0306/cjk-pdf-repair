"""PDFs like the ones in openai/codex#23233: XeLaTeX with Fandol, upLaTeX + dvipdfmx with HaranoAji embedded (harano) and not embedded (ryumin), and ReportLab's fonts that are not embedded"""
import subprocess
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas
open("fandol.tex", "w", encoding="utf-8").write(r"""\documentclass[UTF8,fontset=fandol]{ctexart}
\pagestyle{empty}
\begin{document}
中文预览测试 ABC 123

\textbf{粗体中文}

{\heiti 黑体中文}
\end{document}""")
open("harano.tex", "w", encoding="utf-8").write(r"""\documentclass[uplatex,dvipdfmx]{jsarticle}
\pagestyle{empty}
\begin{document}
日本語の表示テスト ABC 123

\textsf{ゴシック体の文字}
\end{document}""")
run = lambda *a: subprocess.run(a, stdout=subprocess.DEVNULL, check=True)
run("xelatex", "-interaction=batchmode", "fandol.tex"); run("uplatex", "-interaction=batchmode", "harano.tex"); run("dvipdfmx", "-q", "-o", "ryumin.pdf", "harano.dvi")
run("dvipdfmx", "-q", "-f", "ptex-haranoaji.map", "-f", "uptex-haranoaji.map", "harano.dvi")
for f in ("STSong-Light", "HeiseiMin-W3"): pdfmetrics.registerFont(UnicodeCIDFont(f))
c = canvas.Canvas("reportlab.pdf", pagesize=(420, 160))
for y, f, t in ((120, "Helvetica", "Hello PDF 123"), (80, "STSong-Light", "中文内容：你好，世界"), (40, "HeiseiMin-W3", "日本語の内容です")): c.setFont(f, 20); c.drawString(20, y, t)
c.save()
