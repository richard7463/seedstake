"""Availability index: how many independent, verified full copies does each model have?

For each torrent in a catalog, discover peers (trackers, plus bounty endpoints from
the chain, plus any static peers), probe each one lightly over the peer wire
protocol (handshake, full piece map, one random piece checked against its SHA-1),
and count verified full copies, one per /24 (IPv4) or /48 (IPv6) network.
No HTTP source is ever used, so the count answers: "if Hugging Face went away
today, who could still serve this model?"
"""

from __future__ import annotations

import asyncio
import datetime as dt
import html
import json
from pathlib import Path

from . import torrent, tracker
from .chain import Hub, fetch_torrent
from .peerwire import parse_endpoint, probe, probe_v2
from .verifier import subnet_key

ENDANGERED_BELOW = 3


def load_catalog(path: str) -> list[dict]:
    """Catalog: JSON list of {"name", "torrent": path-or-url, "hf_repo"?, "peers"?: ["host:port"]}."""
    with open(path) as f:
        items = json.load(f)
    for it in items:
        if "name" not in it or "torrent" not in it:
            raise ValueError("each catalog entry needs name and torrent")
    return items


def _load_meta(src: str, base: Path) -> torrent.Metainfo:
    if src.startswith(("http://", "https://", "file://")):
        return fetch_torrent(src, None)
    p = Path(src)
    if not p.is_absolute():
        p = base / p
    return torrent.load(str(p))


async def build(catalog_path: str, hub: Hub | None = None, concurrency: int = 16, max_peers: int = 30,
                use_trackers: bool = True) -> dict:
    base = Path(catalog_path).resolve().parent
    catalog = load_catalog(catalog_path)
    bounties = {}
    if hub is not None:
        for b in hub.bounties("Active"):
            bounties.setdefault(b.infohash20, []).append((b, hub.slots(b.id)))
    sem = asyncio.Semaphore(concurrency)
    models = []
    for item in catalog:
        meta = _load_meta(item["torrent"], base)
        candidates: dict[str, str] = {}  # endpoint -> source
        errors: list[str] = []
        if use_trackers and meta.announce:
            found, errors = await tracker.discover(meta.announce, meta.infohash)
            for h, p in found:
                candidates.setdefault(f"{h}:{p}", "tracker")
        for ep in item.get("peers", []):
            candidates.setdefault(ep, "static")
        bounty_info = None
        for b, slots in bounties.get(meta.infohash, []):
            filled = [s for s in slots if s.taken]
            for s in filled:
                candidates[s.endpoint] = "bounty"
            bounty_info = {
                "id": b.id, "replicas": b.replicas, "filled": len(filled), "epochs": b.epochs,
                "settled_epochs": b.settled_epochs, "net_reward_per_epoch": b.net_reward / 1e18,
                "stake_per_slot": b.stake_per_slot / 1e18,
            }
        eps = list(candidates.items())[:max_peers]

        async def one(ep, src):
            try:
                host, port = parse_endpoint(ep)
            except ValueError:
                return None
            async with sem:
                if meta.is_v2:
                    r = await probe_v2(host, port, meta, n_blocks=16, connect_timeout=5, unchoke_timeout=10, min_rate=500_000)
                else:
                    r = await probe(host, port, meta, k=1, connect_timeout=5, unchoke_timeout=10, min_rate=500_000)
            return {"endpoint": ep, "source": src, "ok": r.ok, "reason": r.reason, "subnet": subnet_key(host)}

        results = [r for r in await asyncio.gather(*(one(ep, src) for ep, src in eps)) if r]
        subnets = {r["subnet"] for r in results if r["ok"]}
        copies = len(subnets)
        models.append({
            "name": item["name"],
            "hf_repo": item.get("hf_repo"),
            "infohash": meta.infohash_hex,
            "size_bytes": meta.total_length,
            "peers_checked": len(results),
            "verified_full_copies": copies,
            "endangered": copies < ENDANGERED_BELOW,
            "bounty": bounty_info,
            "bounty_copies": len({r["subnet"] for r in results if r["ok"] and r["source"] == "bounty"}),
            "tracker_errors": errors,
            "peers": results,
        })
    models.sort(key=lambda m: (m["verified_full_copies"], -m["size_bytes"]))
    return {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "method": "只走 BitTorrent 连接，不碰任何 HTTP 源。v2 种子：每个 peer 随机抽 16 个 16 KiB 小块并校验默克尔证明；"
                  "v1 种子：随机抽 1 个分片校验 SHA-1。同一 /24 网段只算一份。",
        "models": models,
    }


def _size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1000
    return str(n)


def render_html(index: dict) -> str:
    """A self-contained page; data is embedded so it can be hosted as one file."""
    rows = []
    max_copies = max([m["verified_full_copies"] for m in index["models"]] + [ENDANGERED_BELOW, 1])
    for m in index["models"]:
        c = m["verified_full_copies"]
        w = c / max_copies * 100
        b = m["bounty"]
        bounty = (f"#{b['id']} · {b['filled']}/{b['replicas']} 席 · 每席每期 {b['net_reward_per_epoch']:,.0f} USDT"
                  if b else "暂无悬赏")
        rows.append(
            f"<tr class='{'hot' if m['endangered'] else ''}'>"
            f"<td><b>{html.escape(m['name'])}</b><small>{html.escape(m['infohash'][:16])}…</small></td>"
            f"<td>{_size(m['size_bytes'])}</td>"
            f"<td><div class='bar'><i style='width:{w:.0f}%'></i><span>{c}</span></div></td>"
            f"<td>{m['peers_checked']}</td>"
            f"<td>{html.escape(bounty)}</td></tr>"
        )
    endangered = sum(1 for m in index["models"] if m["endangered"])
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Seedstake 可用性指数</title>
<style>
:root{{color-scheme:dark;--bg:#0a2540;--deep:#061a2e;--sky:#8fd3ff;--dim:#b9cde0;--pink:#ff5c8a;--line:rgba(143,211,255,.22)}}
*{{box-sizing:border-box;min-width:0}}
body{{margin:0;background:var(--bg);color:#fff;font:16px/1.6 system-ui,"PingFang SC","Microsoft YaHei",sans-serif}}
main{{max-width:1100px;margin:0 auto;padding:40px max(4vw,16px)}}
h1{{font-size:clamp(30px,4.5vw,44px);margin:0;line-height:1.1}}
p{{color:var(--dim);max-width:70ch}}
.kpi{{display:flex;gap:32px;flex-wrap:wrap;margin:24px 0}}
.kpi b{{display:block;font-size:40px;font-weight:300;color:var(--sky);line-height:1}}
.kpi b.hot{{color:var(--pink)}}
.wrap{{overflow-x:auto}}
table{{width:100%;border-collapse:collapse;font-size:15px}}
th,td{{text-align:left;padding:12px 10px;border-bottom:1px solid var(--line);vertical-align:middle}}
th{{color:var(--dim);font-weight:400;font-size:13px}}
td small{{display:block;color:var(--dim);font-size:12px}}
.bar{{position:relative;height:22px;background:rgba(143,211,255,.12);border-radius:6px;min-width:120px}}
.bar i{{position:absolute;inset:0 auto 0 0;background:var(--sky);border-radius:6px}}
tr.hot .bar i{{background:var(--pink)}}
.bar span{{position:relative;padding-left:8px;font-weight:700;color:#0a2540;mix-blend-mode:normal}}
tr.hot .bar span{{color:#fff}}
footer{{color:var(--dim);font-size:13px;margin-top:24px}}
</style></head><body><main>
<h1>如果 Hugging Face 今天关掉，这些模型还剩几份？</h1>
<p>{html.escape(index['method'])}</p>
<div class="kpi"><div><b>{len(index['models'])}</b>收录模型</div><div><b class="hot">{endangered}</b>独立副本不足 {ENDANGERED_BELOW} 份</div></div>
<div class="wrap"><table><thead><tr><th>模型</th><th>大小</th><th>经验证的独立完整副本</th><th>检查的 peer</th><th>保种悬赏</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>
<footer>生成时间 {html.escape(index['generated_at'])} · Seedstake</footer>
</main></body></html>"""


def write(index: dict, out_dir: str) -> tuple[Path, Path]:
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    j = d / "index.json"
    h = d / "index.html"
    j.write_text(json.dumps(index, indent=1, ensure_ascii=False))
    h.write_text(render_html(index))
    return j, h
