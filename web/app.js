// Seedstake dApp. Reads the chain through a public RPC; writes through the visitor's wallet.
import { parseTorrent, bountyArgs, hex } from "./torrent.js";
import { setupI18n } from "./i18n.js";

setupI18n();

const { ethers } = window;
const $ = (id) => document.getElementById(id);
const STATUS = ["None", "Pending", "Active", "Rejected", "Ended"];
const STATUS_ZH = { Pending: "等审核", Active: "进行中", Rejected: "已拒绝", Ended: "已结束", None: "—" };
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const usd = (wei, d = 2) => Number(ethers.formatUnits(wei, 18)).toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: d });
const num = (x, d = 2) => Number(x).toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: d });
const short = (a) => a ? `${a.slice(0, 6)}…${a.slice(-4)}` : "";
const same = (a, b) => !!a && !!b && a.toLowerCase() === b.toLowerCase();
const ZERO32 = "0x" + "00".repeat(32);
const taken = (s) => s.miner !== ethers.ZeroAddress;

const state = {
  cfg: null, read: null, hub: null, token: null, signer: null, me: null, abi: {},
  bounties: [], history: new Map(), torrent: null, sel: null, filter: "",
  nym: { want: false, status: "off", mix: null, err: "", count: { nym: 0, direct: 0, wallet: 0, relayed: 0, failed: 0 } },
  p: { fee: 1000, stakeMul: 20000, cw: 0, rw: 0, now: Math.floor(Date.now() / 1000) },
};

// ------------------------------------------------------------------ feedback

function toast(msg, kind = "") {
  const t = $("toast");
  t.innerHTML = (kind === "wait" ? '<i class="spin"></i>' : "") + `<span>${esc(msg)}</span>`;
  t.className = `on ${kind}`;
  clearTimeout(toast.h);
  if (kind !== "wait") toast.h = setTimeout(() => (t.className = ""), kind === "err" ? 9000 : 4000);
}

function friendly(e) {
  const m = e?.shortMessage || e?.reason || e?.info?.error?.message || e?.message || String(e);
  const custom = e?.revert?.name || (m.match(/reverted with custom error '(\w+)/) || [])[1];
  const zh = {
    SlotTaken: "这个席位已被占用", AlreadyInBounty: "你已经在这个悬赏里有席位", DuplicateEndpoint: "这个地址已被别的席位登记",
    TooLate: "已到最后一期，不能再加入", BadStatus: "悬赏当前状态不允许这个操作", BadParams: "参数不合法",
    NothingToClaim: "没有可提取的金额", VerifierState: "验证节点当前状态不允许这个操作", NotMiner: "这个席位不是你的",
    NotSponsor: "只有发起人能这样做", WrongWindow: "现在不在这个操作的时间窗口内",
  };
  if (/user (rejected|denied)|ACTION_REJECTED/i.test(m)) return "你在钱包里取消了";
  return custom && zh[custom] ? zh[custom] : m;
}

// ------------------------------------------------------------------ setup

async function loadConfig() {
  const cfg = await (await fetch("config.json", { cache: "no-store" })).json();
  const q = new URLSearchParams(location.search);
  for (const k of ["rpc", "hub", "chainId"]) if (q.get(k)) cfg[k] = q.get(k);
  cfg.chainId = Number(cfg.chainId);
  return cfg;
}

async function init() {
  state.cfg = await loadConfig();
  for (const n of ["SeedstakeHub", "MockUSD"]) state.abi[n] = (await (await fetch(`abi/${n}.json`)).json()).abi;
  try { state.nym.want = localStorage.getItem("seedstake.nym") === "1"; } catch {}
  if (state.nym.want) await enableNym(false); else buildRead();
  if (!state.read) { bind(); route(); return renderNymBlocked(); }
  state.token = new ethers.Contract(await state.hub.token(), state.abi.MockUSD, state.read);
  $("netName").textContent = state.cfg.name || `chain ${state.cfg.chainId}`;
  $("netDot").classList.add("on");
  const h = state.hub;
  const [fee, mul] = await Promise.all([h.feeBps(), h.stakeMultiplierBps()]);
  Object.assign(state.p, { fee: Number(fee), stakeMul: Number(mul) });
  bind();
  route();
  await refresh();
  if (window.ethereum) {
    const accts = await window.ethereum.request({ method: "eth_accounts" }).catch(() => []);
    if (accts.length) await connect().catch(() => {});
    window.ethereum.on?.("accountsChanged", () => connect());
    window.ethereum.on?.("chainChanged", () => location.reload());
  }
}

// ------------------------------------------------------------------ Nym

// Every chain read goes through this function: mixFetch when Nym is on, plain fetch otherwise.
// Each call is counted, so the page can show where its traffic went.
function buildRead() {
  const req = new ethers.FetchRequest(state.cfg.rpc);
  const plain = ethers.FetchRequest.createGetUrlFunc();
  const useNym = state.nym.status === "on" && state.nym.mix;
  req.getUrlFunc = async (r, signal) => {
    try {
      if (!useNym) { const out = await plain(r, signal); state.nym.count.direct++; return out; }
      const headers = {};
      for (const [k, v] of Object.entries(r.headers)) headers[k] = v;
      const resp = await state.nym.mix(r.url, { method: r.method, headers, body: r.body ? new TextDecoder().decode(r.body) : undefined });
      const body = new Uint8Array(await resp.arrayBuffer());
      const h = {};
      resp.headers?.forEach?.((v, k) => (h[k.toLowerCase()] = v));
      state.nym.count.nym++;
      return { statusCode: resp.status, statusMessage: resp.statusText || "", headers: h, body };
    } catch (e) {
      state.nym.count.failed++;
      throw e;
    } finally {
      renderNym();
    }
  };
  req.timeout = useNym ? 120000 : 30000;
  state.read = new ethers.JsonRpcProvider(req, state.cfg.chainId, { staticNetwork: true, batchMaxCount: 1 });
  state.hub = new ethers.Contract(state.cfg.hub, state.abi.SeedstakeHub, state.read);
  if (state.token) state.token = new ethers.Contract(state.token.target, state.abi.MockUSD, state.read);
}

async function enableNym(reload = true) {
  state.nym.want = true;
  try { localStorage.setItem("seedstake.nym", "1"); } catch {}
  state.nym.status = "loading";
  state.nym.err = "";
  renderNym();
  try {
    const mod = await import(state.cfg.nymModule || "./vendor/mix-fetch/index.js");
    const mf = await mod.createMixFetch(state.cfg.nymOptions || {});
    state.nym.mix = typeof mf === "function" ? mf : (mf?.mixFetch || mod.mixFetch);
    state.nym.status = "on";
    armGuard(true);
    buildRead();
  } catch (e) {
    // Fail closed: with Nym wanted but not connected, no chain read is made at all.
    state.nym.status = "error";
    state.nym.err = friendly(e);
    state.read = null;
  }
  renderNym();
  if (reload) { if (state.read) { if (!state.token) state.token = new ethers.Contract(await state.hub.token(), state.abi.MockUSD, state.read); await refresh(); } else renderNymBlocked(); }
}

// The request guard (guard.js) refuses anything that would leave the page without going through Nym.
function armGuard(on) {
  const g = window.__seedstakeGuard;
  if (!g) return;
  try { g.rpcHost = new URL(state.cfg.rpc).hostname; } catch {}
  // a Nym module served from another origin is part of Nym's own traffic; same-origin needs no entry
  for (const u of [state.cfg.nymModule].filter(Boolean)) { try { const o = new URL(u, location.href).origin; if (o !== location.origin) g.allowedOrigins.push(o); } catch {} }
  g.armed = on;
  g.onblock = () => renderNym();
}

async function disableNym() {
  state.nym.want = false;
  try { localStorage.setItem("seedstake.nym", "0"); } catch {}
  try { await (await import(state.cfg.nymModule || "./vendor/mix-fetch/index.js")).disconnectMixTunnel?.(); } catch {}
  state.nym.status = "off";
  state.nym.mix = null;
  armGuard(false);
  buildRead();
  renderNym();
  if (!state.token) state.token = new ethers.Contract(await state.hub.token(), state.abi.MockUSD, state.read);
  await refresh();
}

function renderNymBlocked() {
  $("ledeTitle").textContent = "Nym 没连上，已停止读取";
  $("bountyList").innerHTML = `<div class="empty"><h3>为了不暴露你的 IP，页面没有改用直连</h3><p>${esc(state.nym.err || "正在连接 Nym…")}</p><p>可以稍后重试，或者在右上角关掉 Nym 改为直连。</p><button class="btn" type="button" onclick="document.getElementById('nymBtn').click()">打开 Nym 设置</button></div>`;
}

function renderNym() {
  const n = state.nym, b = $("nymBtn");
  if (!b) return;
  b.className = `nymbtn ${n.status === "on" ? "on" : n.status}`;
  $("nymLabel").textContent = { off: "Nym 关", loading: "连接 Nym…", on: "经 Nym", error: "Nym 未连上" }[n.status];
  $("nymToggle").checked = n.want;
  $("nymStatus").textContent = { off: "现在是直连：RPC 服务商能看到你的 IP。", loading: "正在加入 Nym 混淆网络，第一次可能要半分钟。", on: state.cfg.relayer ? "已连上。读取和交易都经 Nym：交易由钱包离线签名后经 Nym 发给中继上链，你的地址不直接发交易。" : "已连上。每个请求经过 5 跳混淆网络，会比直连慢几秒。", error: `没连上：${n.err}。页面已停止读取，不会改用直连。` }[n.status];
  const c = n.count;
  const blocked = window.__seedstakeGuard?.blocked.length || 0;
  $("nymLedger").innerHTML = `<span>链上读取，经 Nym</span><b>${c.nym}</b><span>链上读取，直连</span><b>${c.direct}</b><span>交易，经 Nym 中继</span><b>${c.relayed}</b><span>交易，经钱包发出</span><b>${c.wallet}</b><span>失败</span><b>${c.failed}</b><span>拦下的绕过请求</span><b>${blocked}</b>`;
}

async function checkEgress() {
  const box = $("ipResult"), btn = $("ipBtn");
  btn.disabled = true;
  box.innerHTML = `<span class="slate">查询中…</span><span></span>`;
  const ask = async (f) => { try { const r = await f(state.cfg.ipEcho || "https://api.ipify.org?format=json"); const t = (await r.text()).trim(); return t.startsWith("{") ? JSON.parse(t).ip : t; } catch (e) { return `失败：${friendly(e)}`; } };
  const g = window.__seedstakeGuard;
  const direct = await ask((u) => (g ? g.allow(() => fetch(u)) : fetch(u)));  // the one deliberate direct request
  const via = state.nym.status === "on" ? await ask((u) => state.nym.mix(u, {})) : "Nym 未开启";
  box.innerHTML = `<span>直连</span><code>${esc(direct)}</code><span>经 Nym</span><code>${esc(via)}</code>${state.nym.status === "on" && direct !== via && !String(via).startsWith("失败") ? `<span></span><span class="chip pq" style="justify-self:start">不同：外部看到的是 Nym 出口网关</span>` : ""}`;
  btn.disabled = false;
}

async function connect() {
  if (!window.ethereum) return toast("没有检测到钱包。装一个 MetaMask 或其他 EVM 钱包后刷新页面。", "err");
  const bp = new ethers.BrowserProvider(window.ethereum);
  await bp.send("eth_requestAccounts", []);
  const net = await bp.getNetwork();
  if (Number(net.chainId) !== state.cfg.chainId) {
    try {
      await bp.send("wallet_switchEthereumChain", [{ chainId: "0x" + state.cfg.chainId.toString(16) }]);
    } catch {
      return toast(`请在钱包里切换到 ${state.cfg.name || "chain " + state.cfg.chainId}`, "err");
    }
  }
  state.signer = await bp.getSigner();
  state.me = await state.signer.getAddress();
  const b = $("connectBtn");
  b.textContent = short(state.me);
  b.classList.add("line");
  b.title = state.me;
  $("faucetBtn").hidden = !state.cfg.testnet;
  await refreshAccount();
  updateCreateButton();
}

async function send(label, fn, btn) {
  if (!state.signer) { await connect(); if (!state.signer) return null; }
  const old = btn?.innerHTML;
  if (btn) { btn.disabled = true; btn.innerHTML = `<i class="spin"></i>${esc(label)}中`; }
  try {
    toast(`${label}：请在钱包里确认`, "wait");
    const tx = await fn(state.hub.connect(state.signer), state.token.connect(state.signer));
    state.nym.count.wallet++;
    renderNym();
    toast(`${label}：已发出，等待上链`, "wait");
    const r = await tx.wait();
    toast(`${label}完成`);
    await refresh();
    return r;
  } catch (e) {
    toast(`${label}没成功：${friendly(e)}`, "err");
    return null;
  } finally {
    if (btn) { btn.disabled = false; btn.innerHTML = old; }
  }
}

// One entry point for every hub write. With Nym on and a relayer configured, the wallet only signs
// (EIP-712, offline) and the signed call goes to the relayer through mixFetch: no transaction leaves the
// user's own network address. Otherwise the wallet sends the transaction as usual.
const GAS = { createBounty: 900000, topUp: 250000, cancel: 200000, withdrawRemainder: 200000, join: 500000,
  joinSealed: 450000, requestLeave: 150000, claim: 150000, registerVerifier: 350000, exitVerifier: 150000,
  withdrawVerifierStake: 150000, settle: 2500000 };

const relaying = () => state.nym.status === "on" && state.cfg.relayer && state.cfg.forwarder;

async function act(label, fn, args = [], { approve = 0n, btn } = {}) {
  if (!relaying()) {
    return send(label, async (hub) => { if (approve) await ensureAllowance(approve); return hub[fn](...args); }, btn);
  }
  if (!state.signer) { await connect(); if (!state.signer) return null; }
  const old = btn?.innerHTML;
  if (btn) { btn.disabled = true; btn.innerHTML = `<i class="spin"></i>${esc(label)}中`; }
  try {
    const chainId = state.cfg.chainId, from = state.me;
    // Deadlines are checked against chain time, which can differ from this computer's clock.
    const chainNow = Number((await state.read.getBlock("latest"))?.timestamp || 0);
    const soon = Math.max(chainNow, Math.floor(Date.now() / 1000)) + 3600;
    let permit = null;
    if (approve && (await state.token.allowance(from, state.cfg.hub)) < approve) {
      toast(`${label}：请在钱包里签名授权（离线签名，不发交易）`, "wait");
      const deadline = soon;
      const nonce = await state.token.nonces(from);
      const sig = ethers.Signature.from(await state.signer.signTypedData(
        { name: await state.token.name(), version: "1", chainId, verifyingContract: state.token.target },
        { Permit: [{ name: "owner", type: "address" }, { name: "spender", type: "address" }, { name: "value", type: "uint256" }, { name: "nonce", type: "uint256" }, { name: "deadline", type: "uint256" }] },
        { owner: from, spender: state.cfg.hub, value: ethers.MaxUint256, nonce, deadline }));
      permit = { owner: from, spender: state.cfg.hub, value: ethers.MaxUint256.toString(), deadline, v: sig.v, r: sig.r, s: sig.s };
    }
    const fwd = new ethers.Contract(state.cfg.forwarder, ["function nonces(address) view returns (uint256)"], state.read);
    const data = state.hub.interface.encodeFunctionData(fn, args);
    const req = { from, to: state.cfg.hub, value: 0n, gas: BigInt(GAS[fn] || 400000), nonce: await fwd.nonces(from), deadline: soon, data };
    toast(`${label}：请在钱包里签名（离线签名，经 Nym 发给中继）`, "wait");
    const signature = await state.signer.signTypedData(
      { name: "SeedstakeForwarder", version: "1", chainId, verifyingContract: state.cfg.forwarder },
      { ForwardRequest: [{ name: "from", type: "address" }, { name: "to", type: "address" }, { name: "value", type: "uint256" }, { name: "gas", type: "uint256" }, { name: "nonce", type: "uint256" }, { name: "deadline", type: "uint48" }, { name: "data", type: "bytes" }] },
      req);
    toast(`${label}：经 Nym 发给中继`, "wait");
    const body = JSON.stringify({ request: { from, to: req.to, value: "0", gas: req.gas.toString(), deadline: req.deadline, data, signature }, permit });
    const resp = await state.nym.mix(state.cfg.relayer.replace(/\/$/, "") + "/relay", { method: "POST", headers: { "content-type": "application/json" }, body });
    const out = JSON.parse(await resp.text());
    if (!out.ok) throw new Error(out.error || `relayer HTTP ${resp.status}`);
    state.nym.count.relayed++;
    renderNym();
    toast(`${label}：已上链，等待确认`, "wait");
    const r = await state.read.waitForTransaction(out.tx, 1, 180000);
    toast(`${label}完成（经 Nym 中继，你的地址没发任何交易）`);
    await refresh();
    return r;
  } catch (e) {
    toast(`${label}没成功：${friendly(e)}`, "err");
    return null;
  } finally {
    if (btn) { btn.disabled = false; btn.innerHTML = old; }
  }
}

async function ensureAllowance(amount) {
  const t = state.token.connect(state.signer);
  if ((await t.allowance(state.me, state.cfg.hub)) < amount) {
    toast("先授权合约使用你的 USDT：请在钱包里确认", "wait");
    await (await t.approve(state.cfg.hub, ethers.MaxUint256)).wait();
  }
}

// ------------------------------------------------------------------ reads

async function loadBounty(id) {
  const b = await state.hub.getBounty(id);
  return {
    id, sponsor: b.sponsor, status: STATUS[Number(b.status)], replicas: Number(b.replicas), perFile: b.perFile,
    epochs: Number(b.epochs), settled: Number(b.settledEpochs), feeBps: Number(b.feeBps), epochLength: Number(b.epochLength),
    start: Number(b.startTime), size: b.sizeBytes, totalBlocks: b.totalBlocks, infohash: b.infohash, contentRoot: b.contentRoot,
    reward: b.rewardPerSlot, stake: b.stakePerSlot, balance: b.balance, metaURI: b.metaURI,
  };
}

async function loadHistory() {
  // Settled(id, epoch, paidMask, failedMask, voided) gives the per-epoch result of every slot.
  const f = state.hub.filters.Settled();
  const from = Number(state.cfg.fromBlock || 0);
  let logs;
  try {
    logs = await state.hub.queryFilter(f, from);
  } catch {
    // Public RPCs often cap the log range: walk back from the head in chunks.
    logs = [];
    const head = await state.read.getBlockNumber();
    for (let hi = head, i = 0; hi >= from && i < 20; hi -= 5000, i++) {
      try { logs.push(...await state.hub.queryFilter(f, Math.max(from, hi - 4999), hi)); } catch { break; }
    }
  }
  const h = new Map();
  for (const l of logs) {
    const [id, epoch, paid, failed, voided] = l.args;
    const k = Number(id);
    if (!h.has(k)) h.set(k, []);
    h.get(k)[Number(epoch)] = { paid: BigInt(paid), failed: BigInt(failed), voided };
  }
  return h;
}

async function refresh() {
  if (!state.read) return renderNymBlocked();
  try {
    const h = state.hub;
    const n = Number(await h.nextBountyId());
    const ids = Array.from({ length: n - 1 }, (_, i) => i + 1);
    const [bounties, block, cw, rw, locked, vcount, history] = await Promise.all([
      Promise.all(ids.map(loadBounty)), state.read.getBlock("latest"), h.commitWindow(), h.revealWindow(),
      h.totalBountyBalance(), h.verifierCount(), loadHistory().catch(() => new Map()),
    ]);
    const slots = await Promise.all(bounties.map((b) => h.getSlots(b.id)));
    bounties.forEach((b, i) => (b.slots = slots[i]));
    state.bounties = bounties;
    state.history = history;
    Object.assign(state.p, { cw: Number(cw), rw: Number(rw), now: Number(block.timestamp) });
    renderLede(locked, vcount);
    renderList();
    if (state.sel) renderDetail(state.sel);
    if (state.me) await refreshAccount();
    onJoinBounty();
  } catch (e) {
    $("netDot").classList.remove("on");
    $("ledeTitle").textContent = "读不到链上数据";
    $("bountyList").innerHTML = `<div class="empty"><h3>连不上这条链</h3><p>${esc(friendly(e))}</p><p>检查网络，或者 config.json 里的 rpc 和 hub 地址。</p></div>`;
  }
}

// ------------------------------------------------------------------ derived

const netReward = (b) => b.reward - (b.reward * BigInt(b.feeBps)) / 10000n;
function bountyName(b) {
  const [url, frag] = b.metaURI.split("#");
  const base = decodeURIComponent((url.split("/").pop() || url).replace(/\.torrent$/i, ""));
  return { name: base || `悬赏 ${b.id}`, file: frag ? decodeURIComponent(frag) : null };
}
const fmtSize = (n) => { n = Number(n); for (const u of ["B", "KB", "MB", "GB", "TB"]) { if (n < 1000 || u === "TB") return `${n.toFixed(u === "B" ? 0 : 1)} ${u}`; n /= 1000; } };
const dur = (s) => {
  s = Math.max(0, Math.round(s));
  if (s >= 86400 * 2) return `${+(s / 86400).toFixed(1)} 天`;
  if (s >= 3600) return `${+(s / 3600).toFixed(1)} 小时`;
  return `${Math.max(1, Math.round(s / 60))} 分钟`;
};
const dateZh = (ts) => new Date(ts * 1000).toLocaleString("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });

function phaseOf(b) {
  const { now, cw, rw } = state.p;
  if (b.status !== "Active") return { label: STATUS_ZH[b.status], dot: "g" };
  const start = b.start + b.settled * b.epochLength, end = start + b.epochLength;
  if (now < end) return { label: "抽查中", dot: "", note: `还剩 ${dur(end - now)}`, start, end };
  if (now < end + cw) return { label: "委员会提交结果", dot: "w", note: `还剩 ${dur(end + cw - now)}`, start, end };
  if (now < end + cw + rw) return { label: "委员会揭示结果", dot: "w", note: `还剩 ${dur(end + cw + rw - now)}`, start, end };
  return { label: "等待结算", dot: "r", note: "任何人都可以点结算", start, end, due: true };
}

// Cell state for slot i in epoch e.
function cellState(b, i, e) {
  const s = b.slots[i];
  const hist = state.history.get(b.id);
  if (b.status === "Pending" || b.status === "Rejected") return "empty";
  if (e < b.settled) {
    const r = hist?.[e];
    if (!r) return "past";
    if (r.voided) return "void";
    const bit = 1n << BigInt(i);
    if (r.paid & bit) return "paid";
    if (r.failed & bit) return "fail";
    return "none";
  }
  if (b.status === "Ended") return "none";
  const live = taken(s) && Number(s.activeFromEpoch) <= e && !(s.leaving && e > b.settled);
  if (e === b.settled) return live ? "now" : "empty";
  return live ? "sched" : "empty";
}
const FILL = { plan: "#A9D0F2", paid: "#2E8BD8", fail: "#E2336B", void: "#B9C5CF", past: "#C6D2DB", none: "#E4EAEE", now: "#8DC1EC", sched: "#D5E8F7", empty: "none" };

function gridSvg(b, { maxW = 200, maxH = 64, cell: fixed, labels = false, rows = null, maxCell = 10, plan = false } = {}) {
  const R = rows ? rows.length : b.replicas, C = b.epochs, gap = labels ? 3 : 2;
  const rowIdx = rows || Array.from({ length: R }, (_, i) => i);
  let cell = fixed || Math.min(Math.floor((maxW + gap) / C) - gap, Math.floor((maxH + gap) / R) - gap, maxCell);
  cell = Math.max(cell, 3);
  const L = labels ? 34 : 0, T = labels ? 18 : 0;
  const W = L + C * (cell + gap) - gap, H = T + R * (cell + gap) - gap;
  let out = `<svg class="rg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="保种格：${R} 个席位 × ${C} 期">`;
  if (b.status === "Active" && b.settled >= 0 && b.settled < C) {
    const x = L + b.settled * (cell + gap);
    out += `<rect x="${x - 1.5}" y="${T - (labels ? 4 : 1.5)}" width="${cell + 3}" height="${H - T + (labels ? 5.5 : 3)}" rx="2" fill="none" stroke="#0C2036" stroke-width="1.2"/>`;
  }
  if (labels) {
    const step = C <= 16 ? 1 : C <= 40 ? 4 : 12;
    for (let e = 0; e < C; e += step) out += `<text x="${L + e * (cell + gap) + cell / 2}" y="11" font-size="10.5" text-anchor="middle" fill="#8695A3" font-family="Archivo,sans-serif">${e + 1}</text>`;
  }
  rowIdx.forEach((i, r) => {
    const y = T + r * (cell + gap);
    if (labels) out += `<text x="0" y="${y + cell / 2 + 3.5}" font-size="10.5" fill="#8695A3" font-family="Archivo,sans-serif">席 ${i}</text>`;
    for (let e = 0; e < C; e++) {
      const st = plan ? "plan" : cellState(b, i, e), x = L + e * (cell + gap);
      out += st === "empty"
        ? `<rect x="${x + .5}" y="${y + .5}" width="${cell - 1}" height="${cell - 1}" rx="1.5" fill="none" stroke="#C3CFD8"><title>席 ${i}，第 ${e + 1} 期：空</title></rect>`
        : `<rect x="${x}" y="${y}" width="${cell}" height="${cell}" rx="1.5" fill="${FILL[st]}"><title>席 ${i}，第 ${e + 1} 期：${CELL_ZH[st]}</title></rect>`;
    }
  });
  return out + "</svg>";
}
const CELL_ZH = { plan: "验证通过才付", paid: "通过，已付", fail: "未通过", void: "本期作废（揭示人数不足）", past: "已结算", none: "无人", now: "本期在保", sched: "已排期", empty: "空" };
const LEGEND = `<div class="legend">${[["paid", "通过已付"], ["fail", "未通过"], ["now", "本期在保"], ["sched", "已排期"], ["void", "作废"]].map(([k, t]) => `<span><i style="background:${FILL[k]}"></i>${t}</span>`).join("")}<span><i style="box-shadow:inset 0 0 0 1px #C3CFD8"></i>空席</span></div>`;

// ------------------------------------------------------------------ bounties view

function renderLede(locked, vcount) {
  const active = state.bounties.filter((b) => b.status === "Active");
  const filled = active.reduce((s, b) => s + b.slots.filter(taken).length, 0);
  const total = active.reduce((s, b) => s + b.replicas, 0);
  if (!state.bounties.length) {
    $("ledeTitle").textContent = "还没有人挂保种悬赏";
    $("ledeSub").textContent = "挂出第一个：选一个开源模型的种子，定好要几份副本、保多久、出多少钱。";
  } else {
    $("ledeTitle").innerHTML = `<span class="num">${filled}</span> 份副本正在保住 <span class="num">${active.length}</span> 个模型`;
    const open = total - filled;
    $("ledeSub").textContent = (open ? `${open} 个席位空着，任何人都可以押金接单。` : "所有席位都有人了。") + "每个格子是一份副本保了一期：蓝色是验证通过、已经付钱，粉色是没通过。";
  }
  $("kLocked").textContent = usd(locked, 0);
  $("kVerifiers").textContent = String(vcount);
  const c = (s) => state.bounties.filter((b) => !s || b.status === s).length;
  $("cAll").textContent = c(""); $("cActive").textContent = c("Active"); $("cPending").textContent = c("Pending"); $("cEnded").textContent = c("Ended");
}

function renderList() {
  const list = state.bounties.filter((b) => !state.filter || b.status === state.filter)
    .sort((a, b) => (a.status === "Active" ? 0 : a.status === "Pending" ? 1 : 2) - (b.status === "Active" ? 0 : b.status === "Pending" ? 1 : 2) || b.id - a.id);
  if (!list.length) {
    $("bountyList").innerHTML = state.bounties.length
      ? `<div class="empty"><p>这个分类下没有悬赏。</p></div>`
      : `<div class="empty"><h3>还没有悬赏</h3><p>挂一个悬赏，开源模型就多了几份不依赖单一平台的副本。</p><a class="btn" href="#create">挂第一个悬赏</a></div>`;
    return;
  }
  $("bountyList").innerHTML = list.map((b) => {
    const { name, file } = bountyName(b);
    const filled = b.slots.filter(taken).length;
    const ph = phaseOf(b);
    const tags = [
      b.status !== "Active" ? `<span class="chip ${b.status === "Pending" ? "line" : ""}">${STATUS_ZH[b.status]}</span>` : "",
      b.perFile ? `<span class="chip seed">单个文件</span>` : "",
      b.totalBlocks === 0n ? `<span class="chip line" title="v1 种子只能整片抽查，没有链上存储证明">v1</span>` : "",
    ].join("");
    return `<button class="bounty${state.sel === b.id ? " sel" : ""}${["Ended", "Rejected"].includes(b.status) ? " done" : ""}" data-id="${b.id}" type="button" aria-label="悬赏 ${b.id} ${esc(name)}">
      <div><div class="t">${esc(name)}</div>
        <div class="sub"><span>#${b.id}</span><span>${fmtSize(b.size)}</span>${file ? `<span class="mono">${esc(file)}</span>` : ""}${tags}</div></div>
      <div class="gridcell">${gridSvg(b)}<small>${filled}/${b.replicas} 席</small></div>
      <div class="ep">${b.status === "Active" ? `<b>第 ${b.settled + 1}/${b.epochs} 期</b><div><i class="dot ${ph.dot}"></i>${ph.label}${ph.note && !ph.due ? `，${ph.note}` : ""}</div>` : `<b>${b.epochs} 期 × ${dur(b.epochLength)}</b><div><i class="dot g"></i>${STATUS_ZH[b.status]}</div>`}</div>
      <div class="money rw"><b>${usd(netReward(b), 0)}</b><span>USDT 每席每期</span></div>
      <div class="money bal"><b>${usd(b.balance, 0)}</b><span>USDT 剩余</span></div>
    </button>`;
  }).join("");
}

function openDetail(id) {
  state.sel = id;
  renderList();
  renderDetail(id);
  $("detail").classList.add("on");
  $("scrim").classList.add("on");
  document.body.style.overflow = "hidden";
  setTimeout(() => $("detail").focus(), 30);
}

function closeDetail() {
  if (!$("detail").classList.contains("on")) return;
  $("detail").classList.remove("on");
  $("scrim").classList.remove("on");
  document.body.style.overflow = "";
  const prev = state.sel;
  state.sel = null;
  renderList();
  document.querySelector(`.bounty[data-id="${prev}"]`)?.focus({ preventScroll: true });
}

async function renderDetail(id) {
  const b = state.bounties.find((x) => x.id === id);
  if (!b) return;
  const { now, cw, rw } = state.p;
  const committee = b.status === "Active" ? await state.hub.getCommittee(b.id, b.settled).catch(() => []) : [];
  const { name, file } = bountyName(b);
  const ph = phaseOf(b);
  const filled = b.slots.filter(taken).length;
  const mine = state.me && b.slots.some((s) => same(s.miner, state.me));
  const isSponsor = same(b.sponsor, state.me);

  let timeline = "";
  if (b.status === "Active") {
    const span = b.epochLength + cw + rw, pct = (t) => Math.max(0, Math.min(100, ((t - ph.start) / span) * 100));
    const a = pct(ph.end), c = pct(ph.end + cw);
    const note = ph.due ? "抽查和揭示都结束了，点下面的“结算本期”就会按委员会结果付钱并抽下一期的委员会。"
      : ph.label === "抽查中" ? `委员会正在抽查各席位，${ph.note}。之后有 ${dur(cw)} 提交加密结果、${dur(rw)} 统一揭示。`
      : `${ph.label}，${ph.note}。`;
    timeline = `<section class="d-sec"><h3>本期进度 <small>第 ${b.settled + 1} 期，${dateZh(ph.start)} 开始</small></h3>
      <div class="timeline" aria-hidden="true"><div class="seg1" style="left:0;width:${a}%"></div><div class="seg2" style="left:${a}%;width:${c - a}%"></div><div class="seg3" style="left:${c}%;width:${100 - c}%"></div><div class="now" style="left:${pct(now)}%"><span>现在</span></div></div>
      <div class="legend"><span><i style="background:var(--seed-tint)"></i>抽查 ${dur(b.epochLength)}</span><span><i style="background:#F6D88B"></i>提交结果 ${dur(cw)}</span><span><i style="background:#F4B7C9"></i>揭示 ${dur(rw)}</span></div>
      <p class="phase-note">${note}</p></section>`;
  }

  const slotRows = b.slots.map((s, i) => {
    if (!taken(s)) return `<div class="slotrow"><span class="i">${i}</span><span class="slate">空席，可以接单</span><span></span></div>`;
    const chips = [
      same(s.miner, state.me) ? `<span class="chip ink">我</span>` : "",
      Number(s.strikes) ? `<span class="chip flare">未通过 ${s.strikes} 次</span>` : "",
      Number(s.softStrikes) ? `<span class="chip">有证明的失败 ${s.softStrikes} 次</span>` : "",
      s.leaving ? `<span class="chip">退出中</span>` : "",
      Number(s.activeFromEpoch) > b.settled ? `<span class="chip seed">第 ${Number(s.activeFromEpoch) + 1} 期起计</span>` : "",
    ].join("");
    const sealed = s.endpointCommit && s.endpointCommit !== ZERO32;
    return `<div class="slotrow"><span class="i">${i}</span><div>${sealed ? `<span class="chip pq" title="承诺 ${esc(s.endpointCommit)}">地址已加密，只有本期委员会能解开</span>` : `<code>${esc(s.endpoint)}</code>`}<div class="who">矿工 ${short(s.miner)}${b.perFile ? `，做种 <span class="mono">${esc(s.torrent.slice(2, 12))}…</span>` : ""}</div></div><div class="st">${chips}</div></div>`;
  }).join("");

  $("detail").innerHTML = `
    <div class="d-head">
      <h2>${esc(name)}</h2>
      <button class="x" type="button" id="dClose" aria-label="关闭">✕</button>
      <div class="d-meta"><span class="chip ${b.status === "Active" ? "ink" : "line"}">${STATUS_ZH[b.status]}</span><span class="chip">#${b.id}</span><span class="chip">${fmtSize(b.size)}</span>${b.perFile ? `<span class="chip seed">单个文件${file ? `：${esc(file)}` : ""}</span>` : ""}${b.totalBlocks === 0n ? `<span class="chip line">v1，无存储证明</span>` : `<span class="chip line">v2，块级抽查</span>`}</div>
    </div>
    <div class="d-body">
      <section class="d-sec"><h3>保种格 <small>${filled}/${b.replicas} 席有人，${b.epochs} 期</small></h3>
        <div class="bigrg">${gridSvg(b, { labels: true, cell: Math.max(8, Math.min(24, Math.floor(500 / b.epochs) - 3)) })}</div>
        <div style="margin-top:12px">${LEGEND}</div></section>
      ${timeline}
      <section class="d-sec"><h3>条款</h3><dl class="kv">
        <dt>每席每期</dt><dd><b>${usd(netReward(b))} USDT</b> <span class="slate">（${usd(b.reward)} 扣 ${b.feeBps / 100}% 协议费）</span></dd>
        <dt>每席押金</dt><dd>${usd(b.stake)} USDT</dd>
        <dt>剩余资金</dt><dd>${usd(b.balance)} USDT</dd>
        <dt>每期长度</dt><dd>${dur(b.epochLength)}${b.start ? `，预计 ${dateZh(b.start + b.epochs * b.epochLength)} 结束` : ""}</dd>
        <dt>${b.perFile ? "文件根" : "infohash"}</dt><dd><code>${esc(b.perFile ? b.infohash : b.infohash.slice(0, 42))}</code></dd>
        <dt>种子地址</dt><dd><code>${esc(b.metaURI)}</code></dd>
        <dt>发起人</dt><dd><code>${esc(b.sponsor)}</code>${isSponsor ? ' <span class="chip ink">我</span>' : ""}</dd>
      </dl></section>
      <section class="d-sec"><h3>席位 <small>${filled}/${b.replicas}</small></h3><div class="slots">${slotRows}</div></section>
      ${committee.length ? `<section class="d-sec"><h3>本期委员会 <small>随机抽出的 ${committee.length} 个验证节点</small></h3><div class="committee">${committee.map((c) => `<span class="chip mono" title="${esc(c)}">${short(c)}</span>`).join("")}</div></section>` : ""}
      ${["Pending", "Active"].includes(b.status) ? `<section class="d-sec"><h3>追加悬赏 <small>平摊到剩下的 ${b.epochs - b.settled} 期，给没人保的模型加价</small></h3>
        <form class="topup" id="topupForm"><div class="unit"><input id="topupAmt" type="number" min="1" step="any" required placeholder="金额" aria-label="追加金额"><em>USDT</em></div><button class="btn line" type="submit">追加</button></form></section>` : ""}
    </div>
    <div class="d-foot">
      ${b.status === "Active" ? (mine ? `<span class="small slate">你在这个悬赏里有一个席位，结果在“矿工”页。</span><a class="btn line" href="#miner" id="joinThis">去矿工页</a>` : `<button class="btn big" id="joinThis" type="button"${filled >= b.replicas ? " disabled" : ""}>${filled >= b.replicas ? "席位已满" : `接这个单，押金 ${usd(b.stake, 0)} USDT`}</button>`) : ""}
      ${ph.due ? `<button id="settleBtn" class="btn line big" type="button">结算本期</button>` : ""}
      ${b.status === "Pending" && isSponsor ? `<button id="cancelBtn" class="btn danger" type="button">撤回悬赏</button>` : ""}
      ${["Ended", "Rejected"].includes(b.status) && isSponsor && b.balance > 0n ? `<button id="remainBtn" class="btn big" type="button">取回剩余 ${usd(b.balance, 0)} USDT</button>` : ""}
      ${b.status === "Pending" && !isSponsor ? `<span class="small slate">审核员确认许可证允许再分发后开放席位。</span>` : ""}
    </div>`;
  $("dClose").addEventListener("click", closeDetail);
  $("topupForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const amt = ethers.parseUnits($("topupAmt").value, 18);
    await act("追加悬赏", "topUp", [b.id, amt], { approve: amt, btn: e.submitter });
  });
  $("settleBtn")?.addEventListener("click", (e) => act("结算", "settle", [b.id], { btn: e.currentTarget }));
  $("cancelBtn")?.addEventListener("click", (e) => act("撤回悬赏", "cancel", [b.id], { btn: e.currentTarget }));
  $("remainBtn")?.addEventListener("click", (e) => act("取回剩余资金", "withdrawRemainder", [b.id], { btn: e.currentTarget }));
  $("joinThis")?.tagName === "BUTTON" && $("joinThis").addEventListener("click", () => { $("jBounty").value = b.id; location.hash = "#miner"; onJoinBounty(); });
}

// ------------------------------------------------------------------ account

async function refreshAccount() {
  if (!state.me) return;
  const [bal, claim, v, cnt, vstake] = await Promise.all([state.token.balanceOf(state.me), state.hub.claimable(state.me), state.hub.verifiers(state.me), state.hub.verifierCount(), state.hub.verifierStake()]);
  $("acctInfo").textContent = `${usd(bal, 0)} USDT`;
  $("myClaim").innerHTML = `${usd(claim)}<small>USDT</small>`;
  $("claimBtn").disabled = claim === 0n;
  $("joinBtn").disabled = false;

  const mine = [];
  for (const b of state.bounties) b.slots.forEach((s, i) => { if (same(s.miner, state.me)) mine.push({ b, s, i }); });
  $("mySlots").innerHTML = mine.length ? `<div class="scroll"><table><thead><tr><th>悬赏</th><th>每期结果</th><th>状态</th><th class="r"></th></tr></thead><tbody>${mine.map(({ b, s, i }) => {
    const { name } = bountyName(b);
    const st = [`${STATUS_ZH[b.status]}${b.status === "Active" ? `，第 ${b.settled + 1}/${b.epochs} 期` : ""}`,
      Number(s.strikes) ? `<span style="color:#B3164A">未通过 ${s.strikes} 次</span>` : "", s.leaving ? "退出中" : ""].filter(Boolean).join("<br>");
    const sealed = s.endpointCommit && s.endpointCommit !== ZERO32;
    return `<tr><td><b>${esc(name)}</b><div class="small slate">#${b.id}，席 ${i}，${sealed ? '<span class="chip pq">地址已加密</span>' : `<code>${esc(s.endpoint)}</code>`}</div></td>
      <td>${gridSvg(b, { rows: [i], cell: 10, maxW: 260 })}</td><td class="small">${st}</td>
      <td class="r">${!s.leaving && b.status === "Active" ? `<button class="btn line" data-leave="${b.id}:${i}">退出</button>` : ""}</td></tr>`;
  }).join("")}</tbody></table></div>` : `<div class="panel-b slate">还没有席位。在右边选一个悬赏接单，或者去<a href="#bounties">悬赏列表</a>挑一个空席。</div>`;
  document.querySelectorAll("[data-leave]").forEach((el) => el.addEventListener("click", () => {
    const [id, i] = el.dataset.leave.split(":").map(Number);
    act("退出席位", "requestLeave", [id, i], { btn: el });
  }));

  const kem = await state.hub.kemKeyHash(state.me).catch(() => ZERO32);
  const unlock = Number(v.unlockAt);
  $("vBadge").textContent = v.active ? "已注册" : unlock ? "已退出" : "未注册";
  $("vBadge").className = `chip ${v.active ? "ink" : "line"}`;
  $("vStatus").innerHTML = `<div><span>押金</span><b>${usd(v.stake, 0)}</b></div><div><span>账户可提取</span><b>${usd(claim, 2)}</b></div><div><span>全网节点</span><b>${cnt}</b></div>`;
  $("vRegister").disabled = v.active || v.stake > 0n;
  $("vRegister").textContent = `押 ${usd(vstake, 0)} USDT 注册`;
  $("vExit").disabled = !v.active;
  $("vWithdraw").disabled = v.active || !unlock || v.stake === 0n || unlock > state.p.now;
  $("vNote").textContent = v.active ? `抗量子密钥${kem !== ZERO32 ? "已发布" : "未发布：运行一次 verifier run 会自动发布"}。分成和矿工收入合并，在“矿工”页提取。` : unlock ? (unlock > state.p.now ? `押金 ${dateZh(unlock)} 解锁` : "押金已解锁，可以取回") : "";
}

async function renderParams() {
  const h = state.hub;
  const [fee, share, size, minR, q, cw, rw, pen, unb, vst] = await Promise.all([h.feeBps(), h.verifierShareBps(), h.committeeSize(), h.minReveals(), h.quorumBps(), h.commitWindow(), h.revealWindow(), h.missPenaltyBps(), h.unbonding(), h.verifierStake()]);
  $("vParams").innerHTML = [
    ["押金", `${usd(vst, 0)} USDT`],
    ["委员会", `每个悬赏每期随机抽 ${size} 个节点；少于 ${minR} 个揭示，这一期作废、不付钱也不罚矿工`],
    ["判定", `揭示的节点里 ${Math.round(Number(q) / 100)}% 以上判通过，这个席位才算通过`],
    ["时间", `每期结束后 ${dur(Number(cw))} 提交加密结果，再 ${dur(Number(rw))} 揭示`],
    ["报酬", `协议费（${Number(fee) / 100}%）的 ${Number(share) / 100}% 平分给按时揭示的节点`],
    ["惩罚", `被抽中却不揭示，扣押金的 ${Number(pen) / 100}%`],
    ["退出", `退出后押金锁 ${dur(Number(unb))}，覆盖可能还在进行的周期`],
  ].map(([k, v]) => `<li><b>${k}</b><span>${v}</span></li>`).join("");
}

// ------------------------------------------------------------------ create

async function onTorrent(file) {
  try {
    const t = await parseTorrent(new Uint8Array(await file.arrayBuffer()));
    state.torrent = t;
    const files = t.isV2 ? t.v2Files : t.files;
    $("drop").classList.add("has");
    $("dropTitle").textContent = file.name;
    $("dropSub").textContent = "点这里换一个文件";
    $("tInfo").innerHTML = `<div class="tfacts">
        <div><span>名称</span><b>${esc(t.name)}</b></div>
        <div><span>大小</span><b>${fmtSize(t.totalLength)}，${files.length} 个文件</b></div>
        <div><span>类型</span><b>${t.isV2 ? "v2 / 混合" : "v1"}</b></div>
      </div>
      <div style="margin-top:14px" class="small"><span class="slate">infohash</span> <code>${hex(t.infohash)}</code></div>
      <div class="notice ${t.isV2 ? "" : "warn"}" style="margin-top:14px">${t.isV2 ? "支持按块抽查和链上存储证明：矿工能自证在存数据，验证节点也没法冤枉人。" : "v1 种子只能整片抽查，没有链上存储证明。能用 v2 / 混合种子的话，保护会强得多。"}</div>`;
    $("cScope").innerHTML = `<option value="">整个种子（${fmtSize(t.totalLength)}）</option>` + (t.isV2 ? t.v2Files.map((f) => `<option value="${esc(f.path)}">只保：${esc(f.path)}（${fmtSize(f.length)}）</option>`).join("") : "");
    if (!$("cMeta").value) $("cMeta").value = `https://example.org/${t.name}.torrent`;
    $("st1").classList.add("done");
    updateCreateButton();
    preview();
  } catch (e) {
    state.torrent = null;
    $("st1").classList.remove("done");
    $("tInfo").innerHTML = `<div class="notice err">读不了这个文件：${esc(e.message)}。确认它是一个 .torrent 文件。</div>`;
    updateCreateButton();
  }
}

function updateCreateButton() {
  const ok = !!state.torrent;
  $("createBtn").disabled = !ok;
  $("createHint").textContent = !ok ? "先在第 1 步选择种子文件。"
    : !state.me ? "点按钮会先连接钱包，再依次确认授权 USDT 和挂悬赏两笔交易。挂出后等审核员确认许可证，席位才开放。"
    : "钱包会依次弹出授权 USDT 和挂悬赏两笔交易。挂出后等审核员确认许可证，席位才开放。";
}

function preview() {
  const r = Number($("cReplicas").value), e = Number($("cEpochs").value), d = Number($("cDays").value), budget = Number($("cBudget").value);
  const ok = r > 0 && r <= 16 && e > 0 && d > 0 && budget > 0;
  $("st3").classList.toggle("done", r > 0 && e > 0 && d > 0);
  $("st4").classList.toggle("done", budget > 0);
  $("st2").classList.toggle("done", !!state.torrent && !!$("cMeta").value);
  if (!ok) { $("cPreview").innerHTML = ""; $("rGrid").innerHTML = ""; $("rCell").textContent = "填好副本数、周期数和金额后这里显示预览。"; $("rTotal").innerHTML = `–<small>USDT</small>`; return; }
  const gross = budget / (r * e), fee = state.p.fee / 10000, net = gross * (1 - fee);
  $("rTotal").innerHTML = `${num(budget, budget % 1 ? 2 : 0)}<small>USDT</small>`;
  $("rGrid").innerHTML = gridSvg({ status: "Pending", replicas: Math.min(r, 16), epochs: Math.min(e, 60), settled: 0, slots: [] }, { maxW: 350, maxH: 130, maxCell: 18, plan: true });
  $("rCell").textContent = `${r} 份副本 × ${e} 期 = ${r * e} 格。每格是一份副本保一期，验证通过才付：${num(gross)} USDT，矿工到手 ${num(net)}。${e > 60 ? "（只画出前 60 期）" : ""}`;
  $("cSpan").textContent = `一共保 ${dur(e * d * 86400)}。每期结束后另有提交和揭示窗口，结算会晚一点。`;
  $("cPreview").innerHTML = `
    <dt>矿工每席每期到手</dt><dd>${num(net)} USDT</dd>
    <dt>每席押金</dt><dd>${num(gross * state.p.stakeMul / 10000)} USDT</dd>
    <dt>协议费（全部通过时）</dt><dd>${num(budget * fee, 0)} USDT</dd>
    <dt>没通过的格子</dt><dd>退给你</dd>`;
}

async function onCreate(e) {
  e.preventDefault();
  if (!state.torrent) return;
  const budget = ethers.parseUnits(String($("cBudget").value), 18);
  const args = await bountyArgs(state.torrent, {
    filePath: $("cScope").value || null, metaURI: $("cMeta").value.trim(),
    replicas: Number($("cReplicas").value), epochs: Number($("cEpochs").value),
    epochLength: Math.round(Number($("cDays").value) * 86400), budget,
  });
  const r = await act("挂悬赏", "createBounty", [args], { approve: budget, btn: $("createBtn") });
  if (r) location.hash = "#bounties";
}

// ------------------------------------------------------------------ miner

function onJoinBounty() {
  const b = state.bounties.find((x) => x.id === Number($("jBounty").value));
  $("jTorrentWrap").hidden = !b?.perFile;
  $("jTorrent").required = !!b?.perFile;
  const ep = $("jEndpoint").value || "<host:port>";
  $("jCheckCmd").textContent = `python -m seedstake miner check ${b?.id ?? "<悬赏编号>"} --endpoint ${ep}${b?.perFile ? ` --torrent-uri ${$("jTorrent").value || "<种子地址>"}` : ""}`;
  $("proveCmd").textContent = `python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file miner.key miner prove ${b?.id ?? "<悬赏编号>"} --dir /data/models`;
  if (!$("jBounty").value) { $("jSummary").innerHTML = `<p class="small slate">不知道选哪个？去<a href="#bounties">悬赏列表</a>点开一个，按“接这个单”会自动填好。</p>`; return; }
  if (!b) { $("jSummary").innerHTML = `<div class="notice err">没有 #${esc($("jBounty").value)} 这个悬赏。</div>`; return; }
  const filled = b.slots.filter(taken).length;
  const { name } = bountyName(b);
  const warn = b.status !== "Active" ? `这个悬赏${STATUS_ZH[b.status]}，现在不能接单。` : filled >= b.replicas ? "席位已满。" : "";
  $("jSummary").innerHTML = `<div class="notice ${warn ? "warn" : ""}"><div><b>${esc(name)}</b><br>${fmtSize(b.size)}，${filled}/${b.replicas} 席，每期到手 ${usd(netReward(b))} USDT，押金 ${usd(b.stake)} USDT。${warn ? `<br>${warn}` : ""}</div></div>`;
}

async function onJoin(e) {
  e.preventDefault();
  const id = Number($("jBounty").value);
  const b = state.bounties.find((x) => x.id === id);
  if (!b) return toast("没有这个悬赏", "err");
  if (b.status !== "Active") return toast("这个悬赏还没开放席位", "err");
  const slot = $("jSlot").value === "" ? b.slots.findIndex((s) => !taken(s)) : Number($("jSlot").value);
  if (slot < 0) return toast("没有空席了", "err");
  let torrent = ZERO32, uri = "";
  if (b.perFile) {
    uri = $("jTorrent").value.trim();
    try {
      const t = await parseTorrent(new Uint8Array(await (await fetch(uri)).arrayBuffer()));
      if (!t.v2Files.some((f) => "0x" + hex(f.root) === b.infohash.toLowerCase())) return toast("这个种子里没有悬赏保护的文件", "err");
      torrent = "0x" + hex(t.infohash) + "00".repeat(12);
    } catch (err) {
      return toast(`取不到这个种子（可能被浏览器的跨域限制挡住）：${err.message}`, "err");
    }
  }
  const endpoint = $("jEndpoint").value.trim();
  if (!$("jSeal").checked) {
    await act("接单", "join", [id, slot, endpoint, torrent, uri], { approve: b.stake, btn: $("joinBtn") });
    return;
  }
  // Sealed: only keccak256(abi.encode(endpoint, salt)) goes on chain. The endpoint and salt go into a
  // state file in the same format `miner seal` reads, shown before the transaction so it cannot be lost.
  const salt = ethers.hexlify(ethers.randomBytes(32));
  const commit = ethers.keccak256(ethers.AbiCoder.defaultAbiCoder().encode(["string", "bytes32"], [endpoint, salt]));
  let st = {};
  try { st = JSON.parse(localStorage.getItem("seedstake.minerState") || "{}"); } catch {}
  const hk = state.cfg.hub.toLowerCase();
  st[hk] = { ...(st[hk] || {}), [`${id}:${slot}`]: { endpoint, salt: salt.slice(2) } };
  try { localStorage.setItem("seedstake.minerState", JSON.stringify(st)); } catch {}
  const text = JSON.stringify(st, null, 1);
  $("jState").textContent = text;
  $("jStateDl").href = URL.createObjectURL(new Blob([text], { type: "application/json" }));
  $("jStateBox").hidden = false;
  await act("接单", "joinSealed", [id, slot, commit, torrent, uri], { approve: b.stake, btn: $("joinBtn") });
}

// ------------------------------------------------------------------ index

function renderIndex(idx) {
  const models = [...(idx.models || [])].sort((a, b) => a.verified_full_copies - b.verified_full_copies);
  const max = Math.max(6, ...models.map((m) => m.verified_full_copies));
  $("indexMeta").textContent = `${idx.method || ""} 生成于 ${idx.generated_at || "未知时间"}。少于 3 份的标红。`;
  $("indexBody").innerHTML = `<div class="scroll"><table><thead><tr><th>模型</th><th>大小</th><th>独立完整副本</th><th class="r">抽查的 peer</th><th>悬赏</th></tr></thead><tbody>
    ${models.map((m) => {
      const n = m.verified_full_copies, low = !!m.endangered;
      const bars = Array.from({ length: Math.min(max, 12) }, (_, i) => `<i class="${i < n ? "" : "ghost"}"></i>`).join("");
      return `<tr><td><b>${esc(m.name)}</b><div class="small slate"><code>${esc(String(m.infohash).slice(0, 16))}…</code></div></td><td>${fmtSize(m.size_bytes)}</td>
        <td><div class="copies ${low ? "low" : ""}" aria-label="${n} 份">${bars}<b>${n}</b>${low ? '<span class="chip flare" style="margin-left:8px">不足 3 份</span>' : ""}</div></td>
        <td class="r">${m.peers_checked}</td>
        <td>${m.bounty ? `<a href="#bounties" data-open="${m.bounty.id}">#${m.bounty.id}，${m.bounty.filled}/${m.bounty.replicas} 席</a>` : low ? `<a href="#create">挂悬赏</a>` : '<span class="slate">暂无</span>'}</td></tr>`;
    }).join("")}
    </tbody></table></div>`;
}

// ------------------------------------------------------------------ wiring

function route() {
  closeDetail();
  toggleNymPanel(false);
  let v = (location.hash || "#bounties").slice(1);
  const deep = /^bounty\/(\d+)$/.exec(v);
  if (deep) {
    // deep link from the network page: #bounty/<id> opens that bounty once the list is loaded
    v = "bounties";
    const id = Number(deep[1]);
    let tries = 0;
    const open = () => { if (state.bounties?.some((b) => b.id === id)) openDetail(id); else if (tries++ < 60) setTimeout(open, 250); };
    setTimeout(open, 0);
  }
  const known = ["bounties", "create", "miner", "verifier", "index"];
  const view = known.includes(v) ? v : "bounties";
  for (const k of known) $(`v-${k}`).classList.toggle("on", k === view);
  document.querySelectorAll("#tabs a").forEach((a) => { a.classList.toggle("on", a.dataset.v === view); a.toggleAttribute("aria-current", a.dataset.v === view); });
  if (view === "verifier") renderParams().catch(() => {});
  window.scrollTo(0, 0);
}

function toggleNymPanel(open) {
  const p = $("nymPanel");
  if (!p) return;
  p.hidden = !open;
  $("nymBtn").setAttribute("aria-expanded", String(open));
}

function bind() {
  window.addEventListener("hashchange", route);
  $("nymBtn").addEventListener("click", (e) => { e.stopPropagation(); toggleNymPanel($("nymPanel").hidden); renderNym(); });
  document.addEventListener("click", (e) => { if (!$("nymPanel").hidden && !e.target.closest("#nymPanel")) toggleNymPanel(false); });
  $("nymToggle").addEventListener("change", (e) => (e.target.checked ? enableNym() : disableNym()));
  $("ipBtn").addEventListener("click", checkEgress);
  $("connectBtn").addEventListener("click", () => connect().catch((e) => toast(friendly(e), "err")));
  $("reloadBtn").addEventListener("click", async (e) => { const b = e.currentTarget; b.disabled = true; await refresh(); b.disabled = false; });
  $("fStatus").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-f]");
    if (!b) return;
    state.filter = b.dataset.f;
    $("fStatus").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
    renderList();
  });
  $("bountyList").addEventListener("click", (e) => { const el = e.target.closest(".bounty"); if (el) openDetail(Number(el.dataset.id)); });
  $("scrim").addEventListener("click", closeDetail);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeDetail(); toggleNymPanel(false); } });
  $("torrentFile").addEventListener("change", (e) => e.target.files[0] && onTorrent(e.target.files[0]));
  const drop = $("drop");
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("hover"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("hover"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("hover"); e.dataTransfer.files[0] && onTorrent(e.dataTransfer.files[0]); });
  for (const id of ["cReplicas", "cEpochs", "cDays", "cBudget", "cMeta"]) $(id).addEventListener("input", preview);
  $("createForm").addEventListener("submit", onCreate);
  $("joinForm").addEventListener("submit", onJoin);
  for (const id of ["jBounty", "jEndpoint", "jTorrent"]) $(id).addEventListener("input", onJoinBounty);
  $("claimBtn").addEventListener("click", (e) => act("提取", "claim", [], { btn: e.currentTarget }));
  $("vRegister").addEventListener("click", (e) => (async () => act("注册验证节点", "registerVerifier", [], { approve: await state.hub.verifierStake(), btn: e.currentTarget }))());
  $("vExit").addEventListener("click", (e) => act("退出验证节点", "exitVerifier", [], { btn: e.currentTarget }));
  $("vWithdraw").addEventListener("click", (e) => act("取回押金", "withdrawVerifierStake", [], { btn: e.currentTarget }));
  $("faucetBtn").addEventListener("click", (e) => send("领测试币", (_hub, token) => token.mint(state.me, ethers.parseUnits("20000", 18)), e.currentTarget));
  $("indexFile").addEventListener("change", async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    try { renderIndex(JSON.parse(await f.text())); } catch (err) { toast(`读不了这个文件：${err.message}`, "err"); }
  });
  $("indexBody").addEventListener("click", (e) => { const a = e.target.closest("[data-open]"); if (a) { e.preventDefault(); location.hash = "#bounties"; setTimeout(() => openDetail(Number(a.dataset.open)), 50); } });
  document.querySelectorAll("[data-copy]").forEach((b) => b.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText($(b.dataset.copy).textContent); b.textContent = "已复制"; setTimeout(() => (b.textContent = "复制"), 1600); } catch { toast("复制失败，请手动选中复制", "err"); }
  }));
  (async () => {  // the index next to the page, or under data/ as the compose setup serves it
    for (const u of ["index.json", "data/index.json"]) {
      try { const r = await fetch(u, { cache: "no-store" }); if (r.ok) return renderIndex(await r.json()); } catch {}
    }
  })();
  preview();
  onJoinBounty();
  renderNym();
}

init().catch((e) => {
  $("netName").textContent = "连接失败";
  $("ledeTitle").textContent = "连不上这条链";
  $("bountyList").innerHTML = `<div class="empty"><h3>初始化失败</h3><p>${esc(friendly(e))}</p><p>检查 config.json 里的 rpc 和 hub 地址。</p></div>`;
});
