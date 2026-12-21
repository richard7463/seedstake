"""Fill a local anvil chain with a realistic demo: several model bounties, miners in slots,
five verifiers and a few settled epochs (one slot failing). Used to review the web app.

    anvil --port 8545 &
    python tools/demo_chain.py --rpc http://127.0.0.1:8545 --site /tmp/seedstake-demo

Writes <site>/config.json and <site>/index.json next to a copy of web/.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))
sys.path.insert(0, str(ROOT / "deploy"))

from eth_account import Account  # noqa: E402
from web3 import Web3  # noqa: E402

import deploy as deploy_mod  # noqa: E402
from seedstake.chain import Hub  # noqa: E402

E18 = 10**18
GB = 1_000_000_000
ANVIL0 = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"  # anvil's public test key
EPOCH = 3600

# name, size, replicas, epochs, budget, filled, per_file
MODELS = [
    ("Qwen2.5-72B-Instruct", 145.4, 5, 12, 18000, 5, None),
    ("DeepSeek-R1-Distill-Llama-70B", 141.1, 4, 8, 9600, 3, None),
    ("Llama-3.3-70B-Instruct", 4.98, 3, 6, 2700, 2, "model-00003-of-00030.safetensors"),
    ("Mistral-Small-24B-Instruct-2501", 47.2, 3, 6, 3600, 1, None),
    ("Phi-4", 29.3, 3, 2, 1200, 3, None),
    ("gemma-3-27b-it", 54.8, 4, 10, 6000, 0, None),  # stays pending
]


def h32(s: str) -> bytes:
    return hashlib.sha256(s.encode()).digest()


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--rpc", default="http://127.0.0.1:8545")
    p.add_argument("--site", default="/tmp/seedstake-demo")
    a = p.parse_args(argv)
    w3 = Web3(Web3.HTTPProvider(a.rpc))
    site = Path(a.site)
    if site.exists():
        shutil.rmtree(site)
    shutil.copytree(ROOT / "web", site, ignore=shutil.ignore_patterns("node_modules", "tests"))
    keyfile = site.parent / "demo-admin.key"
    keyfile.write_text(ANVIL0)
    dep = deploy_mod.main(["--rpc", a.rpc, "--key-file", str(keyfile), "--profile", "testnet",
                           "--name", "本地演示链", "--web-config", str(site / "config.json")])
    hub_addr = dep["hub"]
    admin = Hub(a.rpc, hub_addr, ANVIL0)

    def acct(tag):
        k = Account.from_key(h32("seedstake-demo-" + tag))
        w3.provider.make_request("anvil_setBalance", [k.address, hex(100 * E18)])
        admin.send(admin.token.functions.mint(k.address, 200_000 * E18))
        return Hub(a.rpc, hub_addr, k.key.hex())

    sponsor = acct("sponsor")
    verifiers = [acct(f"verifier{i}") for i in range(5)]
    miners = [acct(f"miner{i}") for i in range(10)]
    for v in verifiers:
        v.ensure_allowance(10**30)
        v.send(v.c.functions.registerVerifier())
    sponsor.ensure_allowance(10**30)
    for m in miners:
        m.ensure_allowance(10**30)

    ids = []
    for name, size_gb, reps, eps, budget, _, per_file in MODELS:
        size = int(size_gb * GB)
        blocks = (size + 16383) // 16384
        if per_file:
            root = h32(name + per_file)
            content = hashlib.sha256(root + size.to_bytes(8, "big") + (0).to_bytes(8, "big")).digest()
            args = (root, f"https://seeds.example.org/{name}.torrent#{per_file}", size, reps, eps, EPOCH,
                    budget * E18, content, 0, blocks, True)
        else:
            args = (h32(name)[:20] + b"\0" * 12, f"https://seeds.example.org/{name}.torrent", size, reps, eps, EPOCH,
                    budget * E18, h32(name + "content"), 12, blocks, False)
        sponsor.send(sponsor.c.functions.createBounty(args))
        ids.append(admin.next_id() - 1)
    for bid, m in zip(ids, MODELS):
        if m[5] or m[0] != "gemma-3-27b-it":
            admin.send(admin.c.functions.curate(bid, True))

    mi = 0
    for bid, (name, _, _, _, _, filled, per_file) in zip(ids, MODELS):
        for s in range(filled):
            m = miners[mi % len(miners)]
            mi += 1
            ep = f"203.0.{113 + bid}.{10 + s}:6881"
            if per_file:
                t = h32("mirror" + str(s))[:20] + b"\0" * 12
                m.send(m.c.functions.join(bid, s, ep, t, f"https://mirror{s}.example.net/{name}.torrent"))
            elif s % 2 == 0:  # every other slot joins sealed: only a commitment on chain
                m.send(m.c.functions.joinSealed(bid, s, h32(ep + "salt"), b"\0" * 32, ""))
            else:
                m.send(m.c.functions.join(bid, s, ep, b"\0" * 32, ""))

    cw, rw = admin.windows()

    def advance(sec):
        w3.provider.make_request("evm_increaseTime", [sec])
        w3.provider.make_request("evm_mine", [])

    def advance_to(ts):
        now = w3.eth.get_block("latest")["timestamp"]
        if ts > now:
            advance(ts - now)

    starts = [admin.bounty(b).start_time for b in ids if admin.bounty(b).status == "Active"]

    failing = {(ids[1], 2): {1, 3}, (ids[0], 4): {2}}  # (bounty, slot) -> epochs it fails
    for epoch in range(4):
        end = max(starts) + (epoch + 1) * EPOCH
        advance_to(end + 2)
        active = [b for b in ids if admin.bounty(b).status == "Active" and admin.bounty(b).settled_epochs == epoch]
        votes = {}
        for bid in active:
            slots = admin.slots(bid)
            mask = 0
            for i, s in enumerate(slots):
                if s.taken and epoch not in failing.get((bid, i), set()):
                    mask |= 1 << i
            for vi, v in enumerate(verifiers):
                if not v.in_committee(bid, epoch, v.me):
                    continue
                if vi == 4 and epoch == 2:
                    continue  # one verifier sleeps through an epoch
                salt = h32(f"{bid}-{epoch}-{vi}")
                rh = h32(f"report-{bid}-{epoch}-{vi}")
                c = v.c.functions.commitmentOf(bid, epoch, mask, rh, salt, v.me).call()
                v.send(v.c.functions.commit(bid, epoch, c))
                votes[(bid, vi)] = (mask, rh, salt)
        advance_to(end + cw + 2)
        for (bid, vi), (mask, rh, salt) in votes.items():
            v = verifiers[vi]
            v.send(v.c.functions.reveal(bid, epoch, mask, rh, salt))
        advance_to(end + cw + rw + 2)
        for bid in active:
            admin.send(admin.c.functions.settle(bid))
        print(f"epoch {epoch} settled for {active}")
    advance_to(max(starts) + 4 * EPOCH + int(EPOCH * 0.35))  # leave the current epoch a third of the way in

    index = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()),
        "method": "向每个 peer 随机要 4 个 16 KiB 块并核对 v2 证明；同一 /24 网段只算一份。",
        "models": [],
    }
    copies = {"Qwen2.5-72B-Instruct": 9, "DeepSeek-R1-Distill-Llama-70B": 4, "Llama-3.3-70B-Instruct": 6,
              "Mistral-Small-24B-Instruct-2501": 1, "Phi-4": 3, "gemma-3-27b-it": 2, "Falcon3-10B-Instruct": 0}
    for name, n in copies.items():
        bid = next((b for b, m in zip(ids, MODELS) if m[0] == name), None)
        b = admin.bounty(bid) if bid else None
        index["models"].append({
            "name": name, "infohash": h32(name)[:20].hex(), "size_bytes": int(dict((m[0], m[1]) for m in MODELS).get(name, 20.6) * GB),
            "verified_full_copies": n, "peers_checked": n * 3 + 5, "endangered": n < 3,
            "bounty": {"id": bid, "filled": sum(s.taken for s in admin.slots(bid)), "replicas": b.replicas} if b and b.status == "Active" else None,
        })
    (site / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1))
    info = {"hub": hub_addr, "miner": miners[0].me, "miner_key": miners[0].key if hasattr(miners[0], "key") else None,
            "verifier": verifiers[0].me, "sponsor": sponsor.me}
    (site.parent / "demo.json").write_text(json.dumps({k: v for k, v in info.items() if v}, indent=1))
    print(json.dumps(info, default=str))


if __name__ == "__main__":
    main()
