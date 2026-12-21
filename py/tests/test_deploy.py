"""deploy/deploy.py on a local chain: deploys, applies the testnet profile, grants curators,
and writes a web config the dApp can use."""

import importlib.util
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

from eth_account import Account
from web3 import Web3

from seedstake.chain import Hub

ROOT = Path(__file__).resolve().parents[2]
ANVIL = shutil.which("anvil") or "/root/.foundry/bin/anvil"


def test_deploy_script():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    proc = subprocess.Popen([ANVIL, "--port", str(port), "--silent"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    tmp = tempfile.mkdtemp()
    try:
        rpc = f"http://127.0.0.1:{port}"
        w3 = Web3(Web3.HTTPProvider(rpc))
        for _ in range(100):
            try:
                if w3.is_connected():
                    break
            except Exception:
                pass
            time.sleep(0.1)
        admin, extra = Account.create(), Account.create()
        w3.provider.make_request("anvil_setBalance", [admin.address, hex(10**20)])
        key = os.path.join(tmp, "admin.key")
        open(key, "w").write(admin.key.hex())
        spec = importlib.util.spec_from_file_location("deploy_script", ROOT / "deploy" / "deploy.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        web_cfg = os.path.join(tmp, "config.json")
        rec = mod.main(["--rpc", rpc, "--key-file", key, "--profile", "testnet", "--curator", extra.address,
                        "--name", "Local", "--web-config", web_cfg])

        hub = Hub(rpc, rec["hub"])
        c = hub.c.functions
        assert c.commitWindow().call() == 600 and c.revealWindow().call() == 600
        assert c.maxEpochLength().call() == 86400 and c.verifierStake().call() == 100 * 10**18
        role = c.CURATOR_ROLE().call()
        assert c.hasRole(role, admin.address).call() and c.hasRole(role, extra.address).call()
        cfg = json.load(open(web_cfg))
        assert cfg == {"name": "Local", "chainId": 31337, "rpc": rpc, "hub": rec["hub"], "testnet": True, "fromBlock": rec["deployBlock"],
                       "forwarder": rec["forwarder"], "vault": rec["vault"], "registry": rec["registry"]}
        dep = ROOT / "deploy" / "deployments" / "31337.json"
        assert json.load(open(dep))["hub"] == rec["hub"]
        dep.unlink()
    finally:
        proc.terminate()
        shutil.rmtree(tmp, ignore_errors=True)
