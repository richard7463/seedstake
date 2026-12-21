// Screenshot the dApp views for design review.
// node shoot.mjs <url> <rpc> <account> <outDir> [width] [height]
import puppeteer from "puppeteer-core";
const [url, rpc, account, outDir, w = "1440", h = "900"] = process.argv.slice(2);
const browser = await puppeteer.launch({ executablePath: process.env.CHROME || "/usr/bin/google-chrome", headless: true, args: ["--no-sandbox", "--disable-gpu"], defaultViewport: { width: +w, height: +h, deviceScaleFactor: 1 } });
const page = await browser.newPage();
const logs = [];
page.on("console", (m) => m.type() !== "log" && logs.push(`${m.type()}: ${m.text()}`));
page.on("pageerror", (e) => logs.push(`pageerror: ${e.message}`));
await page.evaluateOnNewDocument((rpc, account) => {
  let id = 0;
  const call = async (method, params) => { const r = await fetch(rpc, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ jsonrpc: "2.0", id: ++id, method, params }) }); const j = await r.json(); if (j.error) throw Object.assign(new Error(j.error.message), j.error); return j.result; };
  if (account !== "none") window.ethereum = { request: async ({ method, params = [] }) => (method === "eth_requestAccounts" || method === "eth_accounts") ? [account] : method === "wallet_switchEthereumChain" ? null : call(method, params), on: () => {} };
}, rpc, account);
const tag = `${w}`;
const shot = (n, full = true) => page.screenshot({ path: `${outDir}/${n}-${tag}.png`, fullPage: full });
await page.goto(url, { waitUntil: "networkidle0" });
await page.waitForSelector(".bounty", { timeout: 15000 }).catch(() => {});
await new Promise((r) => setTimeout(r, 400));
await shot("list");
await page.click(".bounty");
await new Promise((r) => setTimeout(r, 700));
await shot("detail", false);
for (const v of ["create", "miner", "verifier", "index"]) {
  await page.goto(url + "#" + v, { waitUntil: "networkidle0" });
  await new Promise((r) => setTimeout(r, 700));
  await shot(v);
}
console.log(JSON.stringify(logs));
await browser.close();
