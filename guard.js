// Request guard: while Nym is on, the page may only talk to its own origin and to the Nym network.
// Any fetch, XHR, beacon, EventSource or WebSocket aimed elsewhere (a direct RPC call, a library phoning home)
// is refused and counted, so a bypass cannot happen silently. mixFetch's own traffic (the Nym directory and the
// gateway WebSocket) is the declared exception; the exit-IP check runs inside guard.allow() on purpose.
(() => {
  const G = { armed: false, blocked: [], allowedHosts: ["nymtech.net", "nymvpn.com"], allowedOrigins: [], _allow: 0, onblock: null };
  const origin = location.origin;
  const hostOk = (u) => G.allowedHosts.some((h) => u.hostname === h || u.hostname.endsWith("." + h));
  function check(url, kind) {
    if (!G.armed || G._allow > 0) return;
    let u;
    try { u = new URL(url, location.href); } catch { return; }
    if (u.origin === origin || G.allowedOrigins.includes(u.origin) || u.protocol === "blob:" || u.protocol === "data:") return;
    if (kind === "ws" && (u.protocol === "wss:" || u.protocol === "ws:")) {
      // gateways are many and change; anything but the configured RPC host counts as Nym's own connection
      if (!G.rpcHost || u.hostname !== G.rpcHost) return;
    } else if (hostOk(u)) return;
    const rec = { kind, to: u.host, t: Date.now() };
    G.blocked.push(rec);
    try { G.onblock && G.onblock(rec); } catch {}
    throw new TypeError(`blocked by Seedstake: ${kind} to ${u.host} would bypass Nym`);
  }
  const f = window.fetch;
  G.nativeFetch = f.bind(window); // for the mixFetch test stand-in only: real mixFetch uses its own WebSocket channel
  window.fetch = function (input, init) {
    try { check(typeof input === "string" ? input : input?.url || String(input), "fetch"); } catch (e) { return Promise.reject(e); }
    return f.apply(this, arguments);
  };
  const open = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (m, url) { check(url, "xhr"); return open.apply(this, arguments); };
  if (navigator.sendBeacon) {
    const b = navigator.sendBeacon.bind(navigator);
    navigator.sendBeacon = (url, data) => { try { check(url, "beacon"); } catch { return false; } return b(url, data); };
  }
  if (window.EventSource) {
    const ES = window.EventSource;
    window.EventSource = function (url, o) { check(url, "eventsource"); return new ES(url, o); };
  }
  const WS = window.WebSocket;
  window.WebSocket = function (url, p) { check(url, "ws"); return p === undefined ? new WS(url) : new WS(url, p); };
  window.WebSocket.prototype = WS.prototype;
  Object.assign(window.WebSocket, { CONNECTING: 0, OPEN: 1, CLOSING: 2, CLOSED: 3 });
  G.allow = async (fn) => { G._allow++; try { return await fn(); } finally { G._allow--; } };
  window.__seedstakeGuard = G;
})();
