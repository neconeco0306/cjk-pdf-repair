// Opens each PDF in Chrome with pdf.js 5.4.296 and only { data }, as in the reports, then with the character maps, then the repaired copy with only { data }, and saves what is drawn
import fs from "node:fs"; import http from "node:http"; import puppeteer from "puppeteer-core";
const srv = http.createServer((q, r) => { try { const b = fs.readFileSync("." + decodeURIComponent(q.url)); r.setHeader("content-type", q.url.endsWith("js") ? "text/javascript" : "text/html"); r.end(b); } catch { r.statusCode = 404; r.end(); } }).listen(8123, "127.0.0.1");
fs.writeFileSync("v.html", "<canvas id=c></canvas>");
const b = await puppeteer.launch({ executablePath: "/usr/bin/google-chrome", args: ["--no-sandbox"] });
for (const f of ["fandol", "harano", "ryumin", "reportlab"]) { const seen = {}; for (const x of ["", "-cmaps", "-repaired"]) {
  const p = await b.newPage(); await p.setViewport({ width: 900, height: 500 }); await p.goto("http://127.0.0.1:8123/v.html");
  const n = await p.evaluate(async (name, maps) => {
    const lib = await import("/node_modules/pdfjs-dist/build/pdf.mjs"); lib.GlobalWorkerOptions.workerSrc = "/node_modules/pdfjs-dist/build/pdf.worker.mjs";
    const d = await lib.getDocument({ data: new Uint8Array(await (await fetch("/" + name)).arrayBuffer()), ...(maps ? { cMapUrl: "/node_modules/pdfjs-dist/cmaps/", cMapPacked: true } : {}) }).promise, g = await d.getPage(1), v = g.getViewport({ scale: 1.4 }), c = document.getElementById("c"); c.width = v.width; c.height = v.height;
    await g.render({ canvas: c, canvasContext: c.getContext("2d"), viewport: v }).promise;
    const t = (await g.getTextContent()).items.map(i => i.str).join(""), px = c.getContext("2d").getImageData(0, 0, c.width, c.height).data; let ink = 0; for (let i = 0; i < px.length; i += 4) if (px[i] < 128 && px[i+3] > 0) ink++;
    return { cjk: (t.match(/[\u3040-\u30ff\u4e00-\u9fff]/g) || []).length, ink, t: t.slice(0, 80), png: c.toDataURL() };
  }, f + (x === "-repaired" ? x : "") + ".pdf", x === "-cmaps");
  seen[x] = n.png; delete n.png;
  console.log(f + x, JSON.stringify(n)); await p.screenshot({ path: `chrome-${f}${x}.png` });
}
  const same = seen["-cmaps"] === seen["-repaired"]; console.log(f, same ? "same pixels as the original with cMapUrl" : "DIFFERENT pixels from the original with cMapUrl"); if (!same) process.exitCode = 1;
}
await b.close(); srv.close();
