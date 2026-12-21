// Print the whitepaper to PDF in English and Chinese: node web/tests/pdf.mjs <web dir>
import puppeteer from "puppeteer-core";
import { pathToFileURL } from "node:url";
import path from "node:path";
const web = process.argv[2] || path.resolve("web");
const url = pathToFileURL(path.join(web, "whitepaper", "index.html")).href;
const b = await puppeteer.launch({ executablePath: process.env.CHROME || "/usr/bin/google-chrome", args: ["--no-sandbox", "--allow-file-access-from-files"] });
for (const lang of ["en", "zh"]) {
  const p = await b.newPage();
  await p.goto(url, { waitUntil: "networkidle0" });
  await p.evaluate((l) => { document.documentElement.dataset.lang = l; document.documentElement.lang = l === "zh" ? "zh-CN" : "en"; }, lang);
  await p.evaluateHandle("document.fonts.ready");
  const label = lang === "zh" ? "Seedstake 白皮书 · 0.6 版" : "Seedstake whitepaper · version 0.6";
  await p.pdf({
    path: path.join(web, "whitepaper", `seedstake-whitepaper-${lang}.pdf`),
    format: "A4", printBackground: true, displayHeaderFooter: true,
    headerTemplate: "<span></span>",
    footerTemplate: `<div style="width:100%;font:8px Helvetica,Arial,sans-serif;color:#8695A3;padding:0 17mm;display:flex;justify-content:space-between"><span>${label}</span><span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>`,
    margin: { top: "18mm", bottom: "20mm", left: "17mm", right: "17mm" },
  });
  await p.close();
}
await b.close();
console.log("pdf ok");
