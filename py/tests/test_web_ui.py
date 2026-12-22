"""The dApp in headless Chrome against a local chain: a sponsor posts a bounty by uploading a
.torrent (the browser computes the infohash and v2 commitment), the curator approves it, and a
miner takes a slot through the UI. Skipped when Chrome or puppeteer-core is missing."""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from eth_account import Account
from web3 import Web3

from seedstake import pq, torrent
from seedstake.__main__ import deploy, main
from seedstake.chain import Hub

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
ANVIL = shutil.which("anvil") or "/root/.foundry/bin/anvil"
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
HAVE = os.path.exists(CHROME) and (WEB / "tests" / "node_modules" / "puppeteer-core").exists() and shutil.which("node")
E18 = 10**18


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def ui(*args, shim_key: str = ""):
    env = {**os.environ, "SHIM_KEY": shim_key}
    out = subprocess.run(["node", str(WEB / "tests" / "ui.mjs"), *args], capture_output=True, text=True, timeout=180, env=env)
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.mark.skipif(not HAVE, reason="needs Chrome and web/tests/node_modules (npm i in web/tests)")
def test_dapp_create_and_join():
    tmp = tempfile.mkdtemp(prefix="ss-ui-")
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
    try:
        admin, sponsor, miner = Account.create(), Account.create(), Account.create()
        for a in (admin, sponsor, miner):
            w3.provider.make_request("anvil_setBalance", [a.address, hex(100 * E18)])
        for a in (sponsor, miner):
            w3.provider.make_request("anvil_impersonateAccount", [a.address])
        dep = deploy(rpc, admin.key.hex())
        hub_addr = dep["hub"]
        hub = Hub(rpc, hub_addr, admin.key.hex())
        for a in (sponsor, miner):
            hub.send(hub.token.functions.mint(a.address, 100_000 * E18))
        hub.send(hub.c.functions.grantRole(hub.c.functions.CURATOR_ROLE().call(), admin.address))

        # relayer for the Nym-relayed write test; carol has tokens but no gas at all
        rel_acct, carol = Account.create(), Account.create()
        w3.provider.make_request("anvil_setBalance", [rel_acct.address, hex(10 * E18)])
        hub.send(hub.token.functions.mint(carol.address, 1_000 * E18))
        from seedstake.relay import Relayer
        rel_srv = Relayer(Hub(rpc, hub_addr, rel_acct.key.hex()), log=lambda *a: None).serve("127.0.0.1", 0)
        relayer_url = f"http://127.0.0.1:{rel_srv.server_port}"

        site = Path(tmp) / "site"
        shutil.copytree(WEB, site, ignore=shutil.ignore_patterns("node_modules", "tests"))
        shutil.copy(WEB / "tests" / "mock-mixfetch.js", site / "mock-mixfetch.js")
        (site / "config.json").write_text(json.dumps({"name": "Local anvil", "chainId": 31337, "rpc": rpc, "hub": hub_addr,
                                                      "testnet": True, "nymModule": "./mock-mixfetch.js",
                                                      "forwarder": dep["forwarder"], "relayer": relayer_url}))
        sys.path.insert(0, str(ROOT / "tools"))
        from build_site import apply_csp
        apply_csp(site, json.loads((site / "config.json").read_text()))  # the local chain instead of the deployment's
        class Quiet(SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_port}/app.html"

        repo = Path(tmp) / "Demo-7B"
        repo.mkdir()
        (repo / "model.safetensors").write_bytes(os.urandom(2 * 1024 * 1024 + 99))
        (repo / "config.json").write_text('{"arch":"demo"}')
        tpath = Path(tmp) / "demo.torrent"
        tpath.write_bytes(torrent.create_hybrid(str(repo), 256 * 1024))
        meta = torrent.load(str(tpath))

        r = ui("create", url, rpc, sponsor.address, str(tpath), str(Path(tmp) / "create.png"))
        assert r["ok"], r
        assert r["scopeOptions"] == 1 + len(meta.v2_files)  # whole torrent + one per file
        assert not [l for l in r["logs"] if l.startswith("pageerror")], r["logs"]
        b = hub.bounty(1)
        assert b.sponsor == sponsor.address and b.infohash20 == meta.infohash
        assert (b.content_root, b.content_depth, b.total_blocks) == torrent.content_commitment(meta)
        assert b.replicas == 2 and b.epochs == 3

        main(["--rpc", rpc, "--hub", hub_addr, "--key-file", _keyfile(tmp, admin), "--cache", tmp,
              "admin", "curate", "1", "--torrent", str(tpath)])

        r = ui("join", url, rpc, miner.address, "1", "203.0.113.7:6881", str(Path(tmp) / "detail.png"))
        assert r["ok"], r
        assert "203.0.113.7:6881" in r["checkCmd"]
        s = hub.slots(1)[0]
        # joined sealed (the default): nothing readable on chain, and the state file opens the commitment
        assert s.miner == miner.address and s.endpoint == "" and s.sealed
        assert r["stateShown"]
        st = json.loads(r["state"])[hub_addr.lower()]["1:0"]
        assert st["endpoint"] == "203.0.113.7:6881"
        assert pq.endpoint_commit(st["endpoint"], bytes.fromhex(st["salt"])) == s.endpoint_commit
        assert "203.0.113.7" not in r["mySlots"] and "地址已加密" in r["mySlots"]

        r = ui("nym", url, rpc, miner.address, str(Path(tmp) / "nym.png"))
        assert r["ok"], r
        assert r["afterToggle"][0] > 0 and r["afterToggle"][1] == r["before"][1]  # reads moved to Nym
        assert r["afterReload"][1] == 0 and r["afterReload"][0] > 0, r  # fresh page: zero direct reads
        assert r["label"] == "经 Nym"

        before = hub.bounty(1).balance
        r = ui("relay", url, rpc, carol.address, "1", "10", str(Path(tmp) / "relay.png"), shim_key=carol.key.hex())
        assert r["ok"] and "完成" in r["toast"], r
        assert hub.bounty(1).balance == before + 10 * E18
        assert r["walletTx"] == 0 and r["ledger"][2] == 1  # relayed through Nym, nothing from the wallet
        assert w3.eth.get_transaction_count(carol.address) == 0 and w3.eth.get_balance(carol.address) == 0

        # English mode leaves no Chinese on any view (list, drawer, Nym panel, create, miner, verifier, index)
        en = subprocess.run(["node", str(WEB / "tests" / "check_en.mjs"), url, rpc, miner.address],
                            capture_output=True, text=True, timeout=180)
        en = json.loads(en.stdout.strip().splitlines()[-1])
        assert en["left"] == [], en["left"]

        # with Nym on, the request guard blocks every bypass: a direct RPC call, a third-party XHR, a beacon
        gd = subprocess.run(["node", str(WEB / "tests" / "guard.mjs"), url], capture_output=True, text=True, timeout=120)
        gd = json.loads(gd.stdout.strip().splitlines()[-1])
        assert gd["armed"] and gd["csp"] and gd["errs"] == []
        assert (gd["directRpc"], gd["xhr"], gd["beacon"]) == ("CAUGHT", "CAUGHT", "CAUGHT") and gd["blocked"] == 3

        out = os.environ.get("SEEDSTAKE_UI_SHOTS")
        if out:
            for name in ("create.png", "detail.png", "nym.png", "relay.png"):
                shutil.copy(Path(tmp) / name, Path(out) / name)
            for h, name in (("#verifier", "verifier.png"), ("#miner", "miner.png")):
                ui("look", url, rpc, miner.address, h, str(Path(out) / name))
        srv.shutdown()
    finally:
        proc.terminate()
        shutil.rmtree(tmp, ignore_errors=True)


def _keyfile(tmp, acct):
    p = os.path.join(tmp, "admin.key")
    with open(p, "w") as f:
        f.write(acct.key.hex())
    return p
