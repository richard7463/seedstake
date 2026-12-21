// Drive the dApp in headless Chrome against a local anvil chain.
// The wallet is a small EIP-1193 shim that forwards to anvil, where the test
// account is impersonated (no keys in the browser).
//
// node ui.mjs <step> <url> <rpc> <account> [args...]
//   create <torrentPath> <outPng>       挂悬赏 through the UI (whole torrent, 2 replicas, 3 epochs, 1 hour)
//   join   <bountyId> <endpoint> <outPng>   接单 through the UI
//   look   <hash> <outPng>               screenshot a view
import puppeteer from "puppeteer-core";

const [step, url, rpc, account, ...rest] = process.argv.slice(2);
const browser = await puppeteer.launch({
  executablePath: process.env.CHROME || "/usr/bin/google-chrome",
  headless: true,
  args: ["--no-sandbox", "--disable-gpu"],
  defaultViewport: { width: 1280, height: 900 },
});
const page = await browser.newPage();
const logs = [];
page.on("console", (m) => logs.push(`${m.type()}: ${m.text()}`));
page.on("pageerror", (e) => logs.push(`pageerror: ${e.message}`));

await page.evaluateOnNewDocument((rpc, account, shimKey) => {
  try { if (!localStorage.getItem("seedstake.lang")) localStorage.setItem("seedstake.lang", "zh"); } catch {}
  let id = 0;
  const call = async (method, params) => {
    const r = await fetch(rpc, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ jsonrpc: "2.0", id: ++id, method, params }) });
    const j = await r.json();
    if (j.error) { const e = new Error(j.error.message); e.code = j.error.code; e.data = j.error.data; throw e; }
    return j.result;
  };
  window.ethereum = {
    isMetaMask: false,
    request: async ({ method, params = [] }) => {
      if (method === "eth_requestAccounts" || method === "eth_accounts") return [account];
      if (method === "wallet_switchEthereumChain") return null;
      if (method === "eth_signTypedData_v4" && shimKey) {  // a wallet signs locally, without the network
        const t = JSON.parse(params[1]);
        const types = { ...t.types };
        delete types.EIP712Domain;
        return new window.ethers.Wallet(shimKey).signTypedData(t.domain, types, t.message);
      }
      if (method === "eth_sendTransaction") window.__walletTx = (window.__walletTx || 0) + 1;
      return call(method, params);
    },
    on: () => {},
    removeListener: () => {},
  };
}, rpc, account, process.env.SHIM_KEY || "");

const out = { ok: false };
try {
  await page.goto(url, { waitUntil: "networkidle0" });
  await page.waitForFunction(() => !document.querySelector("#bountyList .empty")?.textContent.includes("读取"), { timeout: 15000 });
  await page.click("#connectBtn");
  await page.waitForFunction(() => document.querySelector("#acctInfo").textContent.includes("USDT"), { timeout: 15000 });

  if (step === "create") {
    const [torrentPath, png] = rest;
    await page.goto(url + "#create");
    const input = await page.$("#torrentFile");
    await input.uploadFile(torrentPath);
    await page.waitForFunction(() => document.querySelector("#tInfo").textContent.includes("infohash"), { timeout: 10000 });
    out.scopeOptions = await page.$$eval("#cScope option", (o) => o.length);
    await page.$eval("#cMeta", (el, v) => (el.value = v), "file://" + torrentPath);
    for (const [sel, v] of [["#cReplicas", "2"], ["#cEpochs", "3"], ["#cDays", String(3700 / 86400)], ["#cBudget", "3000"]]) {
      await page.$eval(sel, (el, v) => { el.value = v; el.dispatchEvent(new Event("input")); }, v);
    }
    out.preview = await page.$eval("#cPreview", (el) => el.textContent.replace(/\s+/g, " ").trim());
    await page.screenshot({ path: png, fullPage: true });
    await page.click("#createBtn");
    await page.waitForFunction(() => location.hash === "#bounties" && document.querySelector(".bounty"), { timeout: 30000 });
    out.listText = await page.$eval("#bountyList", (el) => el.textContent.replace(/\s+/g, " ").trim());
    out.ok = true;
  } else if (step === "join") {
    const [bountyId, endpoint, png] = rest;
    await page.waitForSelector(`.bounty[data-id="${bountyId}"]`);
    await page.click(`.bounty[data-id="${bountyId}"]`);
    await page.waitForSelector("#detail #joinThis", { timeout: 10000 });
    out.detail = await page.$eval("#detail", (el) => el.textContent.replace(/\s+/g, " ").trim());
    await page.click("#joinThis");
    await page.waitForFunction(() => location.hash === "#miner");
    await page.$eval("#jEndpoint", (el, v) => { el.value = v; el.dispatchEvent(new Event("input")); }, endpoint);
    out.checkCmd = await page.$eval("#jCheckCmd", (el) => el.textContent);
    await page.click("#joinBtn");
    await page.waitForFunction(() => document.querySelector("#mySlots table"), { timeout: 30000 });
    out.mySlots = await page.$eval("#mySlots", (el) => el.textContent.replace(/\s+/g, " ").trim());
    out.state = await page.$eval("#jState", (el) => el.textContent);
    out.stateShown = await page.$eval("#jStateBox", (el) => !el.hidden);
    await page.goto(url + "#bounties");
    await page.waitForSelector(`.bounty[data-id="${bountyId}"]`);
    await page.click(`.bounty[data-id="${bountyId}"]`);
    await page.waitForFunction(() => document.querySelector("#detail .timeline"), { timeout: 10000 });
    await page.screenshot({ path: png, fullPage: false });
    out.ok = true;
  } else if (step === "nym") {
    // Turn Nym on, then reload: with Nym wanted from the start, no chain read may go direct.
    const [png] = rest;
    await page.waitForSelector(".bounty");
    const ledger = () => page.$eval("#nymLedger", (el) => [...el.querySelectorAll("b")].map((b) => Number(b.textContent)));
    await page.click("#nymBtn");
    out.before = await ledger();
    await page.click("#nymToggle");
    await page.waitForFunction(() => document.getElementById("nymBtn").classList.contains("on"), { timeout: 15000 });
    await page.waitForFunction(() => window.__mixCalls > 0, { timeout: 15000 });
    await new Promise((r) => setTimeout(r, 500));
    out.afterToggle = await ledger();
    await page.reload({ waitUntil: "networkidle0" });
    await page.waitForSelector(".bounty", { timeout: 20000 });
    await page.click("#nymBtn");
    await new Promise((r) => setTimeout(r, 300));
    out.afterReload = await ledger();
    out.mixCalls = await page.evaluate(() => window.__mixCalls);
    out.label = await page.$eval("#nymLabel", (el) => el.textContent);
    await page.screenshot({ path: png, fullPage: false });
    out.ok = true;
  } else if (step === "relay") {
    // Nym on with a relayer: a top-up is signed offline and relayed; the wallet sends nothing.
    const [bountyId, amount, png] = rest;
    out.stage = "toggle";
    await page.click("#nymBtn");
    await page.click("#nymToggle");
    await page.waitForFunction(() => document.getElementById("nymBtn").classList.contains("on"), { timeout: 15000 });
    out.stage = "open";
    await page.waitForFunction(() => window.__mixCalls > 3, { timeout: 15000 });
    await page.waitForNetworkIdle({ idleTime: 500, timeout: 15000 });
    await page.keyboard.press("Escape");
    await page.waitForSelector(`.bounty[data-id="${bountyId}"]`);
    await page.click(`.bounty[data-id="${bountyId}"]`);
    out.stage = "topup";
    await page.waitForSelector("#detail.on #topupAmt", { timeout: 10000 });
    await new Promise((r) => setTimeout(r, 400));
    await page.$eval("#topupAmt", (el, v) => { el.value = v; }, amount);
    await page.click("#topupForm button[type=submit]");
    await page.waitForFunction(() => document.getElementById("toast").textContent.includes("完成") || document.getElementById("toast").textContent.includes("没成功"), { timeout: 60000 });
    out.toast = await page.$eval("#toast", (el) => el.textContent);
    out.stage = "ledger";
    await page.keyboard.press("Escape");
    await new Promise((r) => setTimeout(r, 400));
    await page.click("#nymBtn");
    out.ledger = await page.$eval("#nymLedger", (el) => [...el.querySelectorAll("b")].map((b) => Number(b.textContent)));
    out.walletTx = await page.evaluate(() => window.__walletTx || 0);
    await page.screenshot({ path: png, fullPage: false });
    out.ok = true;
  } else if (step === "look") {
    const [hash, png] = rest;
    await page.goto(url + hash);
    await new Promise((r) => setTimeout(r, 800));
    await page.screenshot({ path: png, fullPage: true });
    out.ok = true;
  }
} catch (e) {
  out.error = String(e);
}
out.logs = logs.filter((l) => !l.includes("favicon"));
console.log(JSON.stringify(out));
await browser.close();
