"""End to end on a local anvil chain with real BitTorrent seeding and open verification.

- Two honest miners seed with libtorrent on different /24 networks (127.0.1.1, 127.0.2.1);
  a third miner stakes but never seeds.
- Four verifiers register with a stake. Three run the full commit/reveal cycle; the fourth
  stays silent every epoch.
- On v2 torrents, miner 2 also submits an on-chain storage proof each epoch, built from its
  local files, which checks the Python merkle code against the contract.

Expected: honest miners are paid and get their stake back; the offline miner is slashed;
the silent verifier loses 10% of its stake per epoch; revealing verifiers share half of
the protocol fee; every revealed report hash matches the published report; the contract
ends exactly empty once everyone withdraws.
"""

import asyncio
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time

import pytest
from eth_account import Account
from web3 import Web3

from seedstake import index as index_mod
from seedstake import torrent
from seedstake.__main__ import deploy, main
from seedstake.chain import Hub
from seedstake.seeder import Seeder
from seedstake.verifier import Verifier, VerifierConfig, report_hash

ANVIL = shutil.which("anvil") or "/root/.foundry/bin/anvil"
EPOCH = 3600
CW = RW = 300
E18 = 10**18


def free_port(host="127.0.0.1"):
    s = socket.socket()
    s.bind((host, 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="module")
def env():
    tmp = tempfile.mkdtemp(prefix="ss-e2e-")
    port = free_port()
    proc = subprocess.Popen([ANVIL, "--port", str(port), "--silent"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    rpc = f"http://127.0.0.1:{port}"
    w3 = Web3(Web3.HTTPProvider(rpc))
    for _ in range(100):
        try:
            if w3.is_connected():
                break
        except Exception:
            pass
        time.sleep(0.1)
    yield {"tmp": tmp, "rpc": rpc, "w3": w3}
    proc.terminate()
    shutil.rmtree(tmp, ignore_errors=True)


def warp_to(w3, ts):
    now = w3.eth.get_block("latest")["timestamp"]
    if ts > now:
        w3.provider.make_request("evm_increaseTime", [int(ts - now)])
        w3.provider.make_request("evm_mine", [])


@pytest.mark.parametrize("kind", ["v1", "v2"])
def test_full_flow(env, kind):
    w3 = env["w3"]
    tmp = os.path.join(env["tmp"], kind)
    os.makedirs(tmp)
    names = ["admin", "sponsor", "m1", "m2", "m3", "v1", "v2", "v3", "v4"]
    accts = {n: Account.create() for n in names}
    keys = {}
    for n, a in accts.items():
        w3.provider.make_request("anvil_setBalance", [a.address, hex(100 * E18)])
        keys[n] = os.path.join(tmp, f"{n}.key")
        with open(keys[n], "w") as f:
            f.write(a.key.hex())

    out = deploy(env["rpc"], accts["admin"].key.hex())
    hub_addr = out["hub"]

    def cli(who, *args):
        main(["--rpc", env["rpc"], "--hub", hub_addr, "--key-file", keys[who],
              "--cache", os.path.join(tmp, f"cache-{who}"), *args])

    admin = Hub(env["rpc"], hub_addr, accts["admin"].key.hex())
    cli("admin", "admin", "grant", accts["admin"].address)
    cli("admin", "admin", "params", "--commit-window", str(CW), "--reveal-window", str(RW),
        "--max-epoch", str(EPOCH), "--unbonding", str(EPOCH + CW + RW), "--verifier-stake", "100")
    for n in names[1:]:
        admin.send(admin.token.functions.mint(accts[n].address, 100_000 * E18))
    for v in ("v1", "v2", "v3", "v4"):
        cli(v, "verifier", "register", "--db", os.path.join(tmp, f"{v}.db"), "--reports", os.path.join(tmp, f"rep-{v}"),
            "--kem-file", os.path.join(tmp, f"{v}.kem"))
    assert admin.c.functions.verifierCount().call() == 4
    assert all(admin.kem_key(accts[v].address) for v in ("v1", "v2", "v3", "v4"))

    # ---- the model
    src = os.path.join(tmp, "model")
    os.makedirs(src)
    with open(os.path.join(src, "model-00001-of-00001.safetensors"), "wb") as f:
        f.write(os.urandom(6 * 1024 * 1024 + 777))
    with open(os.path.join(src, "config.json"), "w") as f:
        f.write('{"arch":"demo"}')
    tpath = os.path.join(tmp, "model.torrent")
    with open(tpath, "wb") as f:
        f.write(torrent.create_hybrid(src, 256 * 1024) if kind == "v2" else torrent.create(src, 256 * 1024))
    meta = torrent.load(tpath)

    cli("sponsor", "sponsor", "create", tpath, "--replicas", "3", "--epochs", "3",
        "--epoch-length", str(EPOCH), "--budget", "3000")
    with pytest.raises(SystemExit):  # approving requires checking the torrent
        cli("admin", "admin", "curate", "1")
    cli("admin", "admin", "curate", "1", "--torrent", tpath)
    b = admin.bounty(1)
    assert b.status == "Active" and b.has_storage_proofs == (kind == "v2")
    assert len(admin.committee(1, 0)) == 4

    # ---- miners
    seeders, endpoints = [], {}
    for name, host in (("m1", "127.0.1.1"), ("m2", "127.0.2.1")):
        port = free_port(host)
        s = Seeder(listen=f"{host}:{port}", public=False)
        s.add(tpath, tmp)
        seeders.append(s)
        endpoints[name] = f"{host}:{port}"
    assert all(s.wait_seeding(60) for s in seeders)
    endpoints["m3"] = f"127.0.3.1:{free_port('127.0.3.1')}"
    # m1 and m2 seal their endpoints (the default); m3 publishes its endpoint in the clear
    state = {m: os.path.join(tmp, f"{m}-state.json") for m in ("m1", "m2", "m3")}
    cli("m1", "miner", "join", "1", "--endpoint", endpoints["m1"], "--state", state["m1"])
    cli("m2", "miner", "join", "1", "--endpoint", endpoints["m2"], "--state", state["m2"])
    with pytest.raises(SystemExit):
        cli("m3", "miner", "join", "1", "--endpoint", endpoints["m3"], "--public-endpoint")
    cli("m3", "miner", "join", "1", "--endpoint", endpoints["m3"], "--skip-check", "--public-endpoint")
    sl = admin.slots(1)
    assert sl[0].sealed and sl[0].endpoint == "" and sl[1].sealed and sl[1].endpoint == ""
    assert not sl[2].sealed and sl[2].endpoint == endpoints["m3"]

    # ---- verifiers v1..v3 are active; v4 registered but silent
    active = []
    for v in ("v1", "v2", "v3"):
        cfg = VerifierConfig(min_rounds=2, subnet_rule=True, max_excess_ms=150, kem_path=os.path.join(tmp, f"{v}.kem"))
        vv = Verifier(Hub(env["rpc"], hub_addr, accts[v].key.hex()), os.path.join(tmp, f"{v}.db"),
                      os.path.join(tmp, f"cache-{v}"), os.path.join(tmp, f"rep-{v}"), cfg)
        vv.log = lambda *a: None
        active.append(vv)

    def run_epoch(e, prove=False):
        bb = admin.bounty(1)
        start = bb.start_time + e * EPOCH
        warp_to(w3, start + int(EPOCH * 0.1))
        for m in ("m1", "m2"):  # this epoch's committee needs the sealed endpoints
            cli(m, "miner", "seal", "--state", state[m])
        for frac in (0.4, 0.8):
            warp_to(w3, start + int(EPOCH * frac))
            for vv in active:
                asyncio.run(vv.run_round())
        if prove:
            cli("m2", "miner", "prove", "1", "--dir", tmp)
            assert admin.c.functions.storageProven(1, e, 1).call()
        end = bb.epoch_end(e)
        warp_to(w3, end + 1)
        commits = [vv.vote_due() for vv in active]
        warp_to(w3, end + CW + 1)
        reveals = [vv.vote_due() for vv in active]
        warp_to(w3, end + CW + RW + 1)
        active[0].settle_due()
        return commits, reveals

    net = b.net_reward
    stake = b.stake_per_slot
    fee = b.reward_per_slot - net
    vcut = fee * 5000 // 10_000

    run_epoch(0, prove=kind == "v2")
    assert admin.claimable(accts["m1"].address) == 0
    _, reveals = run_epoch(1, prove=kind == "v2")
    assert all(r[0][0] == "reveal" and r[0][3] == 0b011 for r in reveals), reveals
    assert admin.claimable(accts["m1"].address) == net
    assert admin.slots(1)[2].strikes == 1
    run_epoch(2, prove=kind == "v2")

    assert admin.bounty(1).status == "Ended"
    assert admin.claimable(accts["m1"].address) == 2 * net + stake
    assert admin.claimable(accts["m2"].address) == 2 * net + stake
    assert admin.claimable(accts["m3"].address) == 0

    # Silent verifier: 10% of stake lost per epoch, three epochs.
    v4_stake = admin.c.functions.verifiers(accts["v4"].address).call()[0]
    expect = 100 * E18
    for _ in range(3):
        expect -= expect * 1000 // 10_000
    assert v4_stake == expect
    # Revealing verifiers share half the fee of each paid slot-epoch (2 slots in epochs 1 and 2).
    share = 2 * ((2 * vcut) // 3)
    for v in ("v1", "v2", "v3"):
        assert admin.claimable(accts[v].address) == share
    assert admin.token.functions.balanceOf(hub_addr).call() == admin.c.functions.accounted().call()

    # Every revealed report hash matches the report that verifier published.
    logs = admin.c.events.Revealed().get_logs(from_block=0)
    assert len(logs) == 9
    # sealed endpoints never reach the published reports
    for v in ("v1", "v2", "v3"):
        for root, _, files in os.walk(os.path.join(tmp, f"rep-{v}")):
            for fn in files:
                text = open(os.path.join(root, fn)).read()
                assert endpoints["m1"] not in text and endpoints["m2"] not in text
                assert "sealed:" in text
    for lg in logs:
        who = next(n for n in ("v1", "v2", "v3") if accts[n].address == lg["args"]["verifier"])
        rep = json.load(open(os.path.join(tmp, f"rep-{who}", "1", f"{lg['args']['epoch']}.json")))
        assert bytes(lg["args"]["reportHash"]) == report_hash(rep["probes"])
        if kind == "v2" and lg["args"]["epoch"] >= 1:
            ok = [p for p in rep["probes"] if p["ok"]]
            assert ok and all(p["excess_ms"] is not None and p["excess_ms"] < 150 for p in ok)

    # Everyone withdraws; the contract ends empty.
    for n in ("m1", "m2", "v1", "v2", "v3"):
        cli(n, "miner", "claim")
    cli("sponsor", "sponsor", "withdraw", "1")
    cli("admin", "admin", "fees")
    for v in ("v1", "v2", "v3", "v4"):
        cli(v, "verifier", "exit", "--db", os.path.join(tmp, f"{v}.db"))
    warp_to(w3, admin.now() + EPOCH + CW + RW + 1)
    for v in ("v1", "v2", "v3", "v4"):
        cli(v, "verifier", "withdraw", "--db", os.path.join(tmp, f"{v}.db"))
    assert admin.token.functions.balanceOf(hub_addr).call() == 0

    # Availability index over the same swarm.
    catalog = os.path.join(tmp, "catalog.json")
    with open(catalog, "w") as f:
        json.dump([{"name": "Demo-Model", "torrent": tpath, "peers": list(endpoints.values())}], f)
    idx = asyncio.run(index_mod.build(catalog, hub=None, use_trackers=False))
    assert idx["models"][0]["verified_full_copies"] == 2
    index_mod.write(idx, os.path.join(tmp, "index-out"))

    for s in seeders:
        s.close()


def test_per_file_bounty_across_mirrors(env):
    """One bounty protects one weight shard. Two miners seed two different torrents (an original
    repo and a repackaged mirror) that both contain the shard; both are verified and paid, and the
    mirror's miner proves storage on chain from its own files."""
    w3 = env["w3"]
    tmp = os.path.join(env["tmp"], "perfile")
    os.makedirs(tmp)
    names = ["admin", "sponsor", "m1", "m2", "v1", "v2", "v3"]
    accts = {n: Account.create() for n in names}
    keys = {}
    for n, a in accts.items():
        w3.provider.make_request("anvil_setBalance", [a.address, hex(100 * E18)])
        keys[n] = os.path.join(tmp, f"{n}.key")
        with open(keys[n], "w") as f:
            f.write(a.key.hex())
    hub_addr = deploy(env["rpc"], accts["admin"].key.hex())["hub"]

    def cli(who, *args):
        main(["--rpc", env["rpc"], "--hub", hub_addr, "--key-file", keys[who],
              "--cache", os.path.join(tmp, f"cache-{who}"), *args])

    admin = Hub(env["rpc"], hub_addr, accts["admin"].key.hex())
    cli("admin", "admin", "grant", accts["admin"].address)
    cli("admin", "admin", "params", "--commit-window", str(CW), "--reveal-window", str(RW),
        "--max-epoch", str(EPOCH), "--unbonding", str(EPOCH + CW + RW), "--verifier-stake", "100")
    for n in names[1:]:
        admin.send(admin.token.functions.mint(accts[n].address, 100_000 * E18))
    for v in ("v1", "v2", "v3"):
        cli(v, "verifier", "register", "--db", os.path.join(tmp, f"{v}.db"), "--reports", os.path.join(tmp, f"rep-{v}"),
            "--kem-file", os.path.join(tmp, f"{v}.kem"))

    # Same shard, two different repos.
    shard = os.urandom(3 * 1024 * 1024 + 4321)
    torrents = {}
    for name, extra in (("Demo-7B", ("config.json", b'{"a":1}')), ("Demo-7B-mirror", ("README.md", b"mirror of Demo-7B"))):
        d = os.path.join(tmp, "data", name)
        os.makedirs(d)
        open(os.path.join(d, "model.safetensors"), "wb").write(shard)
        open(os.path.join(d, extra[0]), "wb").write(extra[1])
        t = os.path.join(tmp, f"{name}.torrent")
        open(t, "wb").write(torrent.create_hybrid(d, 256 * 1024))
        torrents[name] = t
    ma, mb = torrent.load(torrents["Demo-7B"]), torrent.load(torrents["Demo-7B-mirror"])
    ra = ma.v2_files[torrent.find_file(ma, [f for f in ma.v2_files if f.path == "model.safetensors"][0].root)].root
    assert ma.infohash != mb.infohash
    assert torrent.find_file(mb, ra) is not None, "the shard has the same v2 root in both torrents"

    cli("sponsor", "sponsor", "create", torrents["Demo-7B"], "--file", "model.safetensors", "--replicas", "2",
        "--epochs", "3", "--epoch-length", str(EPOCH), "--budget", "2000")
    cli("admin", "admin", "curate", "1", "--torrent", torrents["Demo-7B-mirror"])  # any torrent with the file
    b = admin.bounty(1)
    assert b.per_file and b.file_root == ra and b.total_blocks == (len(shard) + 16383) // 16384

    seeders, eps = [], {}
    for who, host, name in (("m1", "127.0.1.1", "Demo-7B"), ("m2", "127.0.2.1", "Demo-7B-mirror")):
        port = free_port(host)
        s = Seeder(listen=f"{host}:{port}", public=False)
        s.add(torrents[name], os.path.join(tmp, "data"))
        seeders.append(s)
        eps[who] = (f"{host}:{port}", f"file://{torrents[name]}")
    assert all(s.wait_seeding(60) for s in seeders)
    with pytest.raises(SystemExit):  # per-file bounties need the torrent you seed
        cli("m1", "miner", "join", "1", "--endpoint", eps["m1"][0])
    state = {m: os.path.join(tmp, f"{m}-state.json") for m in ("m1", "m2")}
    for who in ("m1", "m2"):
        cli(who, "miner", "join", "1", "--endpoint", eps[who][0], "--torrent-uri", eps[who][1], "--state", state[who])
    sl = admin.slots(1)
    assert sl[0].torrent[:20] == ma.infohash and sl[1].torrent[:20] == mb.infohash
    assert sl[0].sealed and sl[1].sealed

    active = []
    for v in ("v1", "v2", "v3"):
        cfg = VerifierConfig(min_rounds=2, subnet_rule=True, max_excess_ms=150, kem_path=os.path.join(tmp, f"{v}.kem"))
        vv = Verifier(Hub(env["rpc"], hub_addr, accts[v].key.hex()), os.path.join(tmp, f"{v}.db"),
                      os.path.join(tmp, f"cache-{v}"), os.path.join(tmp, f"rep-{v}"), cfg)
        vv.log = lambda *a: None
        active.append(vv)

    for e in range(3):
        bb = admin.bounty(1)
        start = bb.start_time + e * EPOCH
        warp_to(w3, start + int(EPOCH * 0.1))
        for m in ("m1", "m2"):
            cli(m, "miner", "seal", "--state", state[m])
        for frac in (0.4, 0.8):
            warp_to(w3, start + int(EPOCH * frac))
            for vv in active:
                recs = asyncio.run(vv.run_round())
                assert all(r["ok"] for r in recs), [r["reason"] for r in recs]
        cli("m2", "miner", "prove", "1", "--dir", os.path.join(tmp, "data"))
        assert admin.c.functions.storageProven(1, e, 1).call()
        end = bb.epoch_end(e)
        warp_to(w3, end + 1)
        for vv in active:
            vv.vote_due()
        warp_to(w3, end + CW + 1)
        for vv in active:
            vv.vote_due()
        warp_to(w3, end + CW + RW + 1)
        active[0].settle_due()

    assert admin.bounty(1).status == "Ended"
    for who in ("m1", "m2"):
        assert admin.claimable(accts[who].address) == 2 * b.net_reward + b.stake_per_slot
    assert admin.token.functions.balanceOf(hub_addr).call() == admin.c.functions.accounted().call()
    for s in seeders:
        s.close()
