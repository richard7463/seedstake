// Crawl every page of the site, check every in-site link and anchor, and collect console errors.
import puppeteer from "puppeteer-core";
const base = process.argv[2] || "http://127.0.0.1:8099/";
const b = await puppeteer.launch({ executablePath: "/usr/bin/google-chrome", args: ["--no-sandbox"] });
const get = async (u) => { try { const r = await fetch(u); const body = await r.arrayBuffer(); return { status: r.status, type: r.headers.get("content-type") || "", body }; } catch { return null; } };
const seen = new Set(), queue = [base], errors = [], broken = [], anchors = [];
const docSlugs = JSON.parse(new TextDecoder().decode((await get(base + "docs/nav.json")).body)).flatMap((g) => g.pages.map((p) => p.slug));
while (queue.length) {
  const url = queue.shift();
  if (seen.has(url)) continue;
  seen.add(url);
  const r = await get(url);
  if (!r || r.status !== 200) { broken.push(`${r?.status} ${url}`); continue; }
  if (!r.type.includes("html")) continue;
  for (const lang of ["en", "zh"]) {
    const p = await b.newPage();
    p.on("pageerror", (e) => errors.push(`${url} [${lang}]: ${e.message}`));
    p.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push(`${url} [${lang}]: ${m.text()}`));
    await p.evaluateOnNewDocument((l) => localStorage.setItem("seedstake.lang", l), lang);
    await p.goto(url, { waitUntil: "networkidle0" });
    await new Promise((r) => setTimeout(r, 300));
    const info = await p.evaluate(() => ({
      links: [...document.querySelectorAll("a[href]")].map((a) => a.href),
      ids: [...document.querySelectorAll("[id]")].map((e) => e.id),
      leftover: /\{\{[a-z_]+\}\}/.test(document.documentElement.outerHTML),
      emptyText: [...document.querySelectorAll("[data-l]")].filter((e) => e.offsetParent !== null && !e.textContent.trim() && !e.querySelector("img,svg")).length,
    }));
    if (info.leftover) errors.push(`${url}: unfilled placeholder`);
    for (const h of info.links) {
      if (!h.startsWith(base)) continue;
      const [path, hash] = h.split("#");
      if (path === url.split("#")[0] && hash && !hash.startsWith("/") && !info.ids.includes(hash) && !info.ids.includes(hash.replace(/-zh$/, "")) ) anchors.push(`${url} -> #${hash}`);
      if (hash && hash.startsWith("/") && path.endsWith("/docs/")) { if (!docSlugs.includes(hash.slice(1).split(/[?#]/)[0])) broken.push(`docs slug ${h} (from ${url})`); }
      if (!seen.has(path) && !path.includes("/docs/") && !path.endsWith(".md")) queue.push(path);
      else if (!seen.has(path) && (path.endsWith(".md") || path.endsWith("/docs/"))) { seen.add(path); const rr = await get(path); if (!rr || rr.status !== 200) broken.push(`${rr?.status} ${path} (from ${url})`); }
    }
    // cross-page anchors: check the target page has the id
    for (const h of info.links) {
      const [path, hash] = h.split("#");
      if (!h.startsWith(base) || !hash || hash.startsWith("/") || path === url.split("#")[0]) continue;
      const q = await b.newPage(); await q.goto(path, { waitUntil: "domcontentloaded" });
      const ok = await q.evaluate((id) => !!document.getElementById(id), hash); await q.close();
      if (!ok) anchors.push(`${url} -> ${h}`);
    }
    await p.close();
  }
}
console.log(JSON.stringify({ pages: [...seen].filter((u) => !u.endsWith(".md")).length, errors, broken, anchors: [...new Set(anchors)] }, null, 1));
await b.close();
