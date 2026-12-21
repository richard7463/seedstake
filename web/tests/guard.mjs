// Browser check of the request guard: with Nym on (mixFetch stand-in), a direct fetch to the RPC, an XHR to a
// third party and a beacon are all blocked and counted; same-origin requests and the stand-in keep working.
import puppeteer from "puppeteer-core";
const url = process.argv[2];
const b = await puppeteer.launch({ executablePath: process.env.CHROME || "/usr/bin/google-chrome", args: ["--no-sandbox"] });
const p = await b.newPage();
const errs = [];
p.on("pageerror", (e) => errs.push(e.message));
await p.evaluateOnNewDocument(() => { localStorage.setItem("seedstake.lang", "zh"); localStorage.setItem("seedstake.nym", "1"); });
await p.goto(url, { waitUntil: "networkidle0" });
await new Promise((r) => setTimeout(r, 1500));
const out = await p.evaluate(async () => {
  const g = window.__seedstakeGuard;
  const res = { armed: g.armed };
  const cfg = await (await fetch("config.json")).json();       // same origin: allowed
  res.sameOrigin = !!cfg.rpc;
  try { await fetch(cfg.rpc, { method: "POST", body: "{}" }); res.directRpc = "LEAKED"; } catch { res.directRpc = "CAUGHT"; }
  try { const x = new XMLHttpRequest(); x.open("GET", "https://example.com/track"); res.xhr = "LEAKED"; } catch { res.xhr = "CAUGHT"; }
  res.beacon = navigator.sendBeacon("https://example.com/b", "x") ? "LEAKED" : "CAUGHT";
  res.blocked = g.blocked.length;
  res.ledger = document.getElementById("nymLedger").innerText.replace(/\n/g, " | ");
  res.csp = !!document.querySelector('meta[http-equiv="Content-Security-Policy"]');
  return res;
});
console.log(JSON.stringify({ ...out, errs }));
await b.close();
