// Drive the "try it now" page: trial tokens by proof of work, a sealed question, the decrypted answer.
import puppeteer from "puppeteer-core";
const url = process.argv[2];
const b = await puppeteer.launch({ executablePath: process.env.CHROME || "/usr/bin/google-chrome", args: ["--no-sandbox"] });
const p = await b.newPage();
const errs = [];
p.on("pageerror", (e) => errs.push(e.message));
await p.evaluateOnNewDocument(() => localStorage.setItem("seedstake.lang", "en"));
await p.goto(url, { waitUntil: "networkidle0" });
await p.waitForFunction(() => /node\(s\)/.test(document.getElementById("nodeSt").textContent), { timeout: 30000 });
// one click: with no tokens yet, "Seal and send" gets free trial tokens on the way, then asks
const before = await p.$eval("#tokCount", (e) => e.textContent);
await p.type("#prompt", "hello from the browser");
await p.click("#ask");
await p.waitForFunction(() => document.getElementById("answer").textContent.length > 0, { timeout: 60000 });
const out = await p.evaluate(() => ({
  answer: document.getElementById("answer").textContent,
  left: document.getElementById("tokCount").textContent,
  net: document.getElementById("netSt").textContent,
  tech: document.getElementById("tech").textContent,
  blocked: window.__seedstakeGuard.blocked.length,
}));
const tokens = String(Number(out.left) + 1); // obtained = left + the one spent
console.log(JSON.stringify({ before, tokens, ...out, errs }));
await b.close();
