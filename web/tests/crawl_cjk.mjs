// Collect every visible Chinese string (text nodes and attributes) across all views.
import puppeteer from "puppeteer-core";
const [url, rpc, account] = process.argv.slice(2);
const b = await puppeteer.launch({ executablePath: "/usr/bin/google-chrome", args: ["--no-sandbox"], defaultViewport: { width: 1440, height: 900 } });
const page = await b.newPage();
await page.evaluateOnNewDocument((rpc, account) => {
  let id = 0;
  const call = async (m, p) => { const r = await fetch(rpc, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ jsonrpc: "2.0", id: ++id, method: m, params: p }) }); const j = await r.json(); if (j.error) throw new Error(j.error.message); return j.result; };
  window.ethereum = { request: async ({ method, params = [] }) => (method === "eth_requestAccounts" || method === "eth_accounts") ? [account] : method === "wallet_switchEthereumChain" ? null : call(method, params), on: () => {} };
}, rpc, account);
const seen = new Set();
const grab = () => page.evaluate(() => {
  const out = [], cjk = /[\u3400-\u9fff\uff00-\uffef\u3000-\u303f]/;
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (w.nextNode()) { const t = w.currentNode.nodeValue.trim(); if (t && cjk.test(t)) out.push(t); }
  document.querySelectorAll("[placeholder],[aria-label],[title]").forEach((el) => { for (const a of ["placeholder", "aria-label", "title"]) { const v = el.getAttribute(a); if (v && cjk.test(v)) out.push(v); } });
  return out;
});
const add = async () => (await grab()).forEach((t) => seen.add(t));
await page.goto(url, { waitUntil: "networkidle0" }); await page.waitForSelector(".bounty"); await add();
await page.click("#connectBtn"); await new Promise((r) => setTimeout(r, 1500)); await add();
for (const id of [1, 2, 3, 4, 5, 6]) { await page.click(`.bounty[data-id="${id}"]`); await new Promise((r) => setTimeout(r, 700)); await add(); await page.keyboard.press("Escape"); await new Promise((r) => setTimeout(r, 300)); }
await page.click("#nymBtn"); await add(); await page.keyboard.press("Escape");
for (const v of ["create", "miner", "verifier", "index"]) { await page.goto(url + "#" + v, { waitUntil: "networkidle0" }); await new Promise((r) => setTimeout(r, 900)); await add(); }
await page.goto(url + "#miner", { waitUntil: "networkidle0" }); await page.$eval("#jBounty", (el) => { el.value = "4"; el.dispatchEvent(new Event("input")); }); await add();
await page.$eval("#jBounty", (el) => { el.value = "6"; el.dispatchEvent(new Event("input")); }); await add();
console.log(JSON.stringify([...seen].sort(), null, 0));
await b.close();
