"""Generate the Nym routing report in the four parts the Nym track asks for.

Run a Nym SOCKS5 client first (deploy/NYM.md), then:

    python tools/nym_evidence.py --socks socks5h://127.0.0.1:1080 \
        --rpc https://bsc-testnet-rpc.publicnode.com --hub 0x... \
        --torrent-url https://.../model.torrent \
        --ledger miner-ledger.json --ledger verifier-ledger.json --tx 0xabc... --out routing-report

Writes <out>/ROUTING_REPORT.md and <out>/routing-report.json:

  1. Flow inventory: every outbound flow, mixnet or clearnet, with the reason for each clearnet exception,
     plus what the ledgers of real runs (--ledger) actually observed.
  2. Source IP seen by echo services with and without the mixnet (your direct IP is masked unless --show-ip).
  3. Bypass checks: a negative control (a direct connection and a DNS lookup attempted on purpose are caught
     by the tripwire) and fail-closed behaviour (proxy down: requests fail, nothing goes direct).
  4. Latency of at least three real flows, with and without the mixnet (median and p90 of --runs runs).
  5. End to end on BNB Chain: the transactions given with --tx, with explorer links.
  6. Private inference end to end (with --issuer, --vault, --registry, --model): anonymous trial tokens by proof of
     work, a node's ML-KEM key checked against the chain, and one sealed question and answer, all with the tripwire
     armed, so any connection that is not to the proxy would be refused and counted.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import statistics
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))

from seedstake import net  # noqa: E402
from seedstake.flows import as_dicts  # noqa: E402

ECHO = ["https://api.ipify.org?format=json", "https://icanhazip.com", "https://ifconfig.me/ip"]
EXPLORERS = {97: "https://testnet.bscscan.com", 56: "https://bscscan.com", 5611: "https://opbnb-testnet.bscscan.com"}


def mask(ip: str | None, show: bool) -> str | None:
    if not ip or show:
        return ip
    if ":" in ip:
        return ":".join(ip.split(":")[:2]) + ":…"
    a = ip.split(".")
    return f"{a[0]}.{a[1]}.x.x" if len(a) == 4 else "…"


def echo(url: str, timeout: float) -> str:
    body = net.http_get(url, timeout=timeout, max_bytes=4096).decode().strip()
    return json.loads(body)["ip"] if body.startswith("{") else body


def rpc(url: str, method: str, params=None, timeout: float = 90):
    r = net.session().post(url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or []}, timeout=timeout)
    r.raise_for_status()
    j = r.json()
    if "error" in j:
        raise RuntimeError(j["error"])
    return j.get("result")


def timed(fn, runs: int):
    out, errs = [], 0
    for _ in range(runs):
        t = time.monotonic()
        try:
            fn()
            out.append((time.monotonic() - t) * 1000)
        except Exception:
            errs += 1
    if not out:
        return {"runs": runs, "ok": 0}
    out.sort()
    p90 = out[min(len(out) - 1, int(round(0.9 * (len(out) - 1))))]
    return {"runs": runs, "ok": len(out), "median_ms": round(statistics.median(out)), "p90_ms": round(p90), "errors": errs}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--socks", default=os.environ.get("SEEDSTAKE_SOCKS", "socks5h://127.0.0.1:1080"))
    p.add_argument("--rpc", required=True)
    p.add_argument("--hub")
    p.add_argument("--torrent-url", help="a real .torrent (e.g. on Greenfield) to time as a download flow")
    p.add_argument("--ledger", action="append", default=[], help="ledger JSON from a real run (repeatable)")
    p.add_argument("--tx", action="append", default=[], help="transaction hash sent through Nym (repeatable)")
    p.add_argument("--runs", type=int, default=5)
    p.add_argument("--show-ip", action="store_true", help="print your direct IP unmasked")
    p.add_argument("--echo", action="append", default=[], help="IP echo URL to use instead of the defaults (repeatable)")
    p.add_argument("--issuer", help="token issuer URL, to evidence the private inference flows")
    p.add_argument("--vault", default=os.environ.get("SEEDSTAKE_VAULT"))
    p.add_argument("--registry", default=os.environ.get("SEEDSTAKE_REGISTRY"))
    p.add_argument("--model", default="Qwen2.5-0.5B-Instruct")
    p.add_argument("--prompt", default="In one sentence, what does a mixnet hide?")
    p.add_argument("--out", default="routing-report")
    a = p.parse_args(argv)
    global ECHO
    if a.echo:
        ECHO = a.echo + a.echo[:1]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    u = urlparse(a.socks)
    try:
        socket.create_connection((u.hostname, u.port), 3).close()
    except OSError as e:
        sys.exit(f"no SOCKS5 proxy at {a.socks}: {e}. Start nym-socks5-client first (deploy/NYM.md).")

    rep: dict = {"generated_at": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), "socks": a.socks,
                 "rpc_host": urlparse(a.rpc).netloc}
    net.configure(None)
    try:
        rep["chain_id"] = int(rpc(a.rpc, "eth_chainId"), 16)
    except Exception:
        rep["chain_id"] = None

    # ---- 1. flows: the inventory, plus what real runs observed
    observed: dict = {}
    for f in a.ledger:
        j = json.loads(Path(f).read_text())
        for r in j.get("connections", []):
            k = observed.setdefault(r["kind"], {})
            k[r["route"]] = k.get(r["route"], 0) + 1
    rep["flows"] = as_dicts()
    rep["observed"] = {"ledgers": [os.path.basename(f) for f in a.ledger], "by_kind": observed}

    # ---- 2. echo IP with and without the mixnet
    rows = []
    for url in ECHO[:2]:
        row = {"service": urlparse(url).netloc}
        net.configure(None)
        try:
            row["direct"] = echo(url, 15)
        except Exception as e:
            row["direct_error"] = type(e).__name__
        net.configure(a.socks)
        try:
            row["via_nym"] = echo(url, 120)
        except Exception as e:
            row["via_nym_error"] = type(e).__name__
        row["different"] = bool(row.get("direct") and row.get("via_nym") and row["direct"] != row["via_nym"])
        rows.append(row)
    rep["echo"] = [{**r, "direct": mask(r.get("direct"), a.show_ip)} for r in rows]

    # ---- 3. bypass checks
    checks = []
    net.configure(a.socks)
    net.reset_ledger()
    net.arm_tripwire()
    try:
        import requests
        plain = requests.Session()
        plain.trust_env = False
        try:
            plain.get(ECHO[0], timeout=10)
            checks.append({"check": "Direct HTTP request that ignores the proxy (negative control)", "result": "LEAKED"})
        except Exception:
            checks.append({"check": "Direct HTTP request that ignores the proxy (negative control)", "result": "CAUGHT"})
        try:
            socket.getaddrinfo("api.ipify.org", 443)
            checks.append({"check": "Local DNS lookup (would reveal the destination to the resolver)", "result": "LEAKED"})
        except net.BypassBlocked:
            checks.append({"check": "Local DNS lookup (would reveal the destination to the resolver)", "result": "CAUGHT"})
        try:
            raw = socket.create_connection(("1.1.1.1", 443), 5)
            raw.close()
            checks.append({"check": "Raw TCP connect to 1.1.1.1:443", "result": "LEAKED"})
        except net.BypassBlocked:
            checks.append({"check": "Raw TCP connect to 1.1.1.1:443", "result": "CAUGHT"})
        except OSError:
            checks.append({"check": "Raw TCP connect to 1.1.1.1:443", "result": "LEAKED (attempted)"})
        try:
            u_ = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                u_.sendto(b"\x00", ("8.8.8.8", 53))
                checks.append({"check": "UDP datagram to 8.8.8.8:53", "result": "LEAKED"})
            finally:
                u_.close()
        except net.BypassBlocked:
            checks.append({"check": "UDP datagram to 8.8.8.8:53", "result": "CAUGHT"})
        try:
            echo(ECHO[0], 120)
            checks.append({"check": "The same request through the proxy", "result": "PASS"})
        except Exception as e:
            checks.append({"check": "The same request through the proxy", "result": f"FAIL ({type(e).__name__})"})
    finally:
        net.disarm_tripwire()
    s = net.summary()
    checks.append({"check": "Tripwire ledger: blocked attempts / direct connections", "result": f"{s['blocked']} / {s['direct']}"})
    dead = socket.socket()
    dead.bind(("127.0.0.1", 0))
    port = dead.getsockname()[1]
    dead.close()
    net.configure(f"socks5h://127.0.0.1:{port}")
    net.reset_ledger()
    try:
        rpc(a.rpc, "eth_chainId", timeout=10)
        checks.append({"check": "Proxy down: RPC call fails instead of going direct", "result": "LEAKED"})
    except Exception:
        checks.append({"check": "Proxy down: RPC call fails instead of going direct",
                       "result": "PASS" if net.summary()["direct"] == 0 else "LEAKED"})
    rep["bypass"] = checks

    # ---- 4. latency, with and without
    flows = [("eth_blockNumber (RPC)", lambda: rpc(a.rpc, "eth_blockNumber")),
             ("eth_getBlockByNumber latest (RPC)", lambda: rpc(a.rpc, "eth_getBlockByNumber", ["latest", False]))]
    if a.hub:
        flows.append(("Hub read: nextBountyId (eth_call)",
                      lambda: rpc(a.rpc, "eth_call", [{"to": a.hub, "data": "0xfd14fad4"}, "latest"])))
    if a.torrent_url:
        flows.append((".torrent download", lambda: net.http_get(a.torrent_url, timeout=180)))
    flows.append(("IP echo (HTTPS)", lambda: echo(ECHO[1], 120)))
    lat = []
    for name, fn in flows:
        net.configure(None)
        d = timed(fn, a.runs)
        net.configure(a.socks)
        n = timed(fn, a.runs)
        lat.append({"flow": name, "direct": d, "via_nym": n,
                    "overhead_x": round(n["median_ms"] / d["median_ms"], 1) if d.get("median_ms") and n.get("median_ms") else None})
    rep["latency"] = lat

    # ---- 5. end to end
    ex = EXPLORERS.get(rep["chain_id"])
    rep["transactions"] = [{"hash": h, "url": f"{ex}/tx/{h}" if ex else None} for h in a.tx]

    # ---- 6. private inference end to end
    if a.issuer and a.vault and a.registry:
        rep["inference"] = private_inference(a, rep["latency"])

    (out / "routing-report.json").write_text(json.dumps(rep, indent=1))
    (out / "ROUTING_REPORT.md").write_text(render(rep))
    print(render(rep))
    print(f"\nwrote {out / 'ROUTING_REPORT.md'} and {out / 'routing-report.json'}")


def private_inference(a, lat: list) -> dict:
    """Trial tokens, node key and one sealed question, through Nym with the tripwire armed."""
    import tempfile
    from seedstake import api
    res: dict = {"issuer_host": urlparse(a.issuer).netloc, "model": a.model}
    net.configure(a.socks)
    w3 = api.w3_for(a.rpc)
    vault, registry = api.contracts(w3, a.vault, a.registry)
    # latency of the two public reads, with and without the mixnet (no tokens or prompts are sent directly)
    try:
        nodes = registry.functions.nodesFor(api.model_id(a.model)).call()
        endpoint = registry.functions.nodes(nodes[0]).call()[1] if nodes else None
    except Exception:
        endpoint = None
    reads = [("Issuer: token key (GET /keys)", lambda: net.http_get(a.issuer.rstrip("/") + "/keys", timeout=120))]
    if endpoint:
        reads.append(("Inference node: ML-KEM key (GET /v1/key)", lambda: net.http_get(endpoint.rstrip("/") + "/v1/key", timeout=120)))
    for name, fn in reads:
        net.configure(None)
        d = timed(fn, a.runs)
        net.configure(a.socks)
        n = timed(fn, a.runs)
        lat.append({"flow": name, "direct": d, "via_nym": n,
                    "overhead_x": round(n["median_ms"] / d["median_ms"], 1) if d.get("median_ms") and n.get("median_ms") else None})
    # the private flow itself: only ever through Nym
    net.configure(a.socks)
    net.reset_ledger()
    was_armed = net.tripwire_armed()
    net.arm_tripwire()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            c = api.Client(w3, vault, registry, os.path.join(tmp, "credits.json"))
            t = time.monotonic()
            try:
                res["trial_tokens"] = c.trial(a.issuer)
                res["trial_ms"] = round((time.monotonic() - t) * 1000)
            except Exception as e:
                res["trial_error"] = f"{type(e).__name__}: {e}"[:200]
            if c.balance:
                t = time.monotonic()
                try:
                    found = c.nodes(a.model)
                    res["nodes_with_verified_key"] = len(found)
                    out = c.ask(a.model, {"model": a.model, "messages": [{"role": "user", "content": a.prompt}]})
                    res["ask_ms"] = round((time.monotonic() - t) * 1000)
                    res["answer_chars"] = len(out["choices"][0]["message"]["content"])
                    res["answer_preview"] = out["choices"][0]["message"]["content"][:160]
                    res["tokens_left"] = c.balance
                except Exception as e:
                    res["ask_error"] = f"{type(e).__name__}: {e}"[:200]
    finally:
        if not was_armed:
            net.disarm_tripwire()
    s = net.summary()
    res["tripwire"] = {"through_nym": s["via_nym"], "direct": s["direct"], "blocked": s["blocked"]}
    res["ok"] = bool(res.get("answer_chars")) and s["direct"] == 0 and s["blocked"] == 0
    return res


def render(r: dict) -> str:
    L = ["# Seedstake routing report (Nym track)", "",
         f"Generated {r['generated_at']} · chain id {r.get('chain_id')} · RPC `{r['rpc_host']}` · proxy `{r['socks']}`", "",
         "## 1. Every outbound flow", "",
         "| Component | Flow | Destination | Route | Clearnet exception: why | Enforced by |", "|---|---|---|---|---|---|"]
    for f in r["flows"]:
        L.append(f"| {f['component']} | {f['flow']} | {f['destination']} | **{f['route']}** | {f['reason_en'] or '–'} | {f['enforced']} |")
    if r["observed"]["by_kind"]:
        L += ["", f"Observed in real runs ({', '.join(r['observed']['ledgers'])}):", "", "| Kind | Routes |", "|---|---|"]
        for k, v in sorted(r["observed"]["by_kind"].items()):
            L.append(f"| {k} | " + ", ".join(f"{route}: {n}" for route, n in sorted(v.items())) + " |")
    L += ["", "## 2. Source IP seen by an echo service", "", "| Service | Without the mixnet | Through Nym | Different |", "|---|---|---|---|"]
    for e in r["echo"]:
        L.append(f"| {e['service']} | `{e.get('direct') or e.get('direct_error')}` | `{e.get('via_nym') or e.get('via_nym_error')}` | {'yes' if e['different'] else '**no**'} |")
    L += ["", "The direct address is masked; the Nym address is a public exit gateway.", "",
          "## 3. Bypass detection", "", "| Check | Result |", "|---|---|"]
    L += [f"| {c['check']} | **{c['result']}** |" for c in r["bypass"]]
    L += ["", "The tripwire (`seedstake.net.arm_tripwire`, on whenever `--nym` is set) refuses any TCP connect, UDP send or "
          "DNS lookup that is not addressed to the proxy. In the browser the same job is done by a Content Security Policy "
          "and a request guard in the app.", "",
          "## 4. Latency with and without the mixnet", "",
          "| Flow | Direct median / p90 (ms) | Through Nym median / p90 (ms) | Overhead |", "|---|---|---|---|"]
    for x in r["latency"]:
        d, n = x["direct"], x["via_nym"]
        L.append(f"| {x['flow']} | {d.get('median_ms', '–')} / {d.get('p90_ms', '–')} | {n.get('median_ms', '–')} / {n.get('p90_ms', '–')} | "
                 f"{str(x['overhead_x']) + '×' if x['overhead_x'] else '–'} |")
    if r["transactions"]:
        L += ["", "## 5. Transactions sent through Nym", ""]
        L += [f"- [{t['hash']}]({t['url']})" if t["url"] else f"- `{t['hash']}`" for t in r["transactions"]]
    if r.get("inference"):
        i = r["inference"]
        tw = i["tripwire"]
        L += ["", "## 6. Private inference, end to end through Nym", "",
              f"Issuer `{i['issuer_host']}`, model `{i['model']}`. The tripwire was armed for the whole flow.", "",
              "| Step | Result |", "|---|---|",
              f"| Anonymous trial tokens (proof of work, blind signatures) | {i.get('trial_tokens', i.get('trial_error'))}"
              + (f" in {i['trial_ms']} ms" if i.get("trial_ms") else "") + " |",
              f"| Nodes whose ML-KEM key matched the on-chain hash | {i.get('nodes_with_verified_key', '–')} |",
              f"| Sealed question answered | {('yes, ' + str(i['answer_chars']) + ' characters in ' + str(i['ask_ms']) + ' ms') if i.get('answer_chars') else i.get('ask_error', '–')} |",
              f"| Connections through Nym / direct / blocked | {tw['through_nym']} / {tw['direct']} / {tw['blocked']} |",
              f"| Verdict | **{'PASS' if i['ok'] else 'FAIL'}** |"]
        if i.get("answer_preview"):
            L += ["", f"> {i['answer_preview']}"]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
