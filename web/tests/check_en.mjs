// Switch to English and list every text node that still contains Chinese, across all views.
import puppeteer from "puppeteer-core";
const [url, rpc, account, shots] = process.argv.slice(2);
const b = await puppeteer.launch({ executablePath: "/usr/bin/google-chrome", args: ["--no-sandbox", "--lang=en-US"], defaultViewport: { width: 1440, height: 900 } });
const page = await b.newPage();
await page.evaluateOnNewDocument((rpc, account) => {
  try { localStorage.setItem("seedstake.lang", "en"); } catch {}
  let id = 0;
  const call = async (m, p) => { const r = await fetch(rpc, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ jsonrpc: "2.0", id: ++id, method: m, params: p }) }); const j = await r.json(); if (j.error) throw new Error(j.error.message); return j.result; };
  window.ethereum = { request: async ({ method, params = [] }) => (method === "eth_requestAccounts" || method === "eth_accounts") ? [account] : method === "wallet_switchEthereumChain" ? null : call(method, params), on: () => {} };
}, rpc, account);
const left = new Set();
const grab = async () => (await page.evaluate(() => {
  const out = [], cjk = /[\u3400-\u9fff\uff00-\uffef\u3000-\u303f]/;
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (w.nextNode()) { const n = w.currentNode; const t = n.nodeValue.trim(); if (t && cjk.test(t) && n.parentElement?.id !== "langBtn") out.push(t); }
  document.querySelectorAll("[placeholder],[aria-label],[title]").forEach((el) => { for (const a of ["placeholder", "aria-label", "title"]) { const v = el.getAttribute(a); if (v && cjk.test(v) && el.id !== "langBtn") out.push("@" + v); } });
  return out;
})).forEach((t) => left.add(t));
const nap = (ms) => new Promise((r) => setTimeout(r, ms));
await page.goto(url, { waitUntil: "networkidle0" }); await page.waitForSelector(".bounty"); await nap(400); await grab();
if (shots) await page.screenshot({ path: `${shots}/en-list.png` });
await page.click("#connectBtn"); await nap(1500); await grab();
const ids = await page.$$eval(".bounty", (els) => els.map((e) => e.dataset.id));
for (const id of ids) { await page.click(`.bounty[data-id="${id}"]`); await nap(700); await grab(); if (shots && id === "2") await page.screenshot({ path: `${shots}/en-detail.png` }); await page.keyboard.press("Escape"); await nap(300); }
await page.click("#nymBtn"); await nap(200); await grab(); if (shots) await page.screenshot({ path: `${shots}/en-nym.png` }); await page.keyboard.press("Escape");
for (const v of ["create", "miner", "verifier", "index"]) { await page.goto(url + "#" + v, { waitUntil: "networkidle0" }); await nap(900); await grab(); if (shots) await page.screenshot({ path: `${shots}/en-${v}.png`, fullPage: true }); }
for (const v of ["4", "6", "99"]) { await page.$eval("#jBounty", (el, x) => { el.value = x; el.dispatchEvent(new Event("input")); }, v); await nap(100); await grab(); }
await page.goto(url + "#miner", { waitUntil: "networkidle0" }); await page.click("#langBtn"); await nap(300);
const zhBack = await page.$eval("h1", (el) => el.textContent);
console.log(JSON.stringify({ left: [...left].sort(), zhBack }));
await b.close();
