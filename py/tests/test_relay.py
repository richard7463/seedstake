"""The relayer: a user with no gas and no direct transaction creates a bounty and joins a slot by signing
offline; the relayer submits through the forwarder. Admin calls, foreign targets and tampered requests are
refused."""

import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import time

import pytest
import requests
from eth_account import Account
from web3 import Web3

from seedstake.__main__ import deploy
from seedstake.chain import Hub
from seedstake.relay import Relayer

ANVIL = shutil.which("anvil") or os.path.expanduser("~/.foundry/bin/anvil")
E18 = 10**18
ADMIN = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"  # anvil's public dev key


def _port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="module")
def chain():
    port = _port()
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
    d = deploy(rpc, ADMIN)
    admin = Hub(rpc, d["hub"], ADMIN)
    admin.send(admin.c.functions.grantRole(admin.c.functions.CURATOR_ROLE().call(), admin.me))
    relayer_acct = Account.create()
    w3.provider.make_request("anvil_setBalance", [relayer_acct.address, hex(10 * E18)])
    rel = Relayer(Hub(rpc, d["hub"], relayer_acct.key.hex()), log=lambda *a: None)
    rport = _port()
    srv = rel.serve("127.0.0.1", rport)
    yield {"rpc": rpc, "w3": w3, "admin": admin, "d": d, "url": f"http://127.0.0.1:{rport}", "relayer": relayer_acct}
    srv.shutdown()
    proc.terminate()


def _sign_request(chain, acct, data: bytes, gas=1_500_000, to=None):
    w3, d = chain["w3"], chain["d"]
    fwd = chain["admin"].w3.eth.contract(address=d["forwarder"], abi=Relayer(chain["admin"]).forwarder.abi)
    nonce = fwd.functions.nonces(acct.address).call()
    deadline = w3.eth.get_block("latest")["timestamp"] + 3600
    msg = {
        "types": {
            "EIP712Domain": [{"name": "name", "type": "string"}, {"name": "version", "type": "string"},
                             {"name": "chainId", "type": "uint256"}, {"name": "verifyingContract", "type": "address"}],
            "ForwardRequest": [{"name": "from", "type": "address"}, {"name": "to", "type": "address"},
                               {"name": "value", "type": "uint256"}, {"name": "gas", "type": "uint256"},
                               {"name": "nonce", "type": "uint256"}, {"name": "deadline", "type": "uint48"},
                               {"name": "data", "type": "bytes"}],
        },
        "primaryType": "ForwardRequest",
        "domain": {"name": "SeedstakeForwarder", "version": "1", "chainId": w3.eth.chain_id, "verifyingContract": d["forwarder"]},
        "message": {"from": acct.address, "to": to or d["hub"], "value": 0, "gas": gas, "nonce": nonce,
                    "deadline": deadline, "data": data},
    }
    sig = Account.sign_typed_data(acct.key, full_message=msg).signature
    return {"from": acct.address, "to": to or d["hub"], "value": 0, "gas": gas, "deadline": deadline,
            "data": "0x" + data.hex(), "signature": "0x" + bytes(sig).hex()}


def _sign_permit(chain, acct, value: int):
    w3, d, token = chain["w3"], chain["d"], chain["admin"].token
    deadline = w3.eth.get_block("latest")["timestamp"] + 3600
    msg = {
        "types": {
            "EIP712Domain": [{"name": "name", "type": "string"}, {"name": "version", "type": "string"},
                             {"name": "chainId", "type": "uint256"}, {"name": "verifyingContract", "type": "address"}],
            "Permit": [{"name": "owner", "type": "address"}, {"name": "spender", "type": "address"},
                       {"name": "value", "type": "uint256"}, {"name": "nonce", "type": "uint256"},
                       {"name": "deadline", "type": "uint256"}],
        },
        "primaryType": "Permit",
        "domain": {"name": "Mock USD", "version": "1", "chainId": w3.eth.chain_id, "verifyingContract": d["token"]},
        "message": {"owner": acct.address, "spender": d["hub"], "value": value,
                    "nonce": token.functions.nonces(acct.address).call(), "deadline": deadline},
    }
    s = Account.sign_typed_data(acct.key, full_message=msg)
    return {"owner": acct.address, "spender": d["hub"], "value": value, "deadline": deadline, "v": s.v,
            "r": hex(s.r), "s": hex(s.s)}


def _new_user(chain):
    acct = Account.create()
    chain["admin"].send(chain["admin"].token.functions.mint(acct.address, 50_000 * E18))
    return acct


def test_health(chain):
    j = requests.get(chain["url"] + "/health", timeout=10).json()
    assert j["hub"] == chain["d"]["hub"] and j["forwarder"] == chain["d"]["forwarder"]
    assert "createBounty" in j["functions"] and "curate" not in j["functions"]


def test_user_without_gas_creates_bounty_and_joins(chain):
    admin, w3 = chain["admin"], chain["w3"]
    alice = _new_user(chain)
    assert w3.eth.get_balance(alice.address) == 0
    params = (secrets.token_bytes(20) + b"\0" * 12, "https://seeds.example.org/m.torrent", 10**9, 2, 4, 3600,
              1000 * E18, b"\0" * 32, 0, 0, False)
    data = admin.c.encode_abi("createBounty", args=[params])
    r = requests.post(chain["url"] + "/relay", json={"request": _sign_request(chain, alice, bytes.fromhex(data[2:])),
                                                     "permit": _sign_permit(chain, alice, 2**256 - 1)}, timeout=60).json()
    assert r["ok"], r
    bid = admin.next_id() - 1
    assert admin.bounty(bid).sponsor == alice.address
    admin.send(admin.c.functions.curate(bid, True))

    bob = _new_user(chain)
    commit = Web3.keccak(b"commit")
    data = admin.c.encode_abi("joinSealed", args=[bid, 0, commit, b"\0" * 32, ""])
    r = requests.post(chain["url"] + "/relay", json={"request": _sign_request(chain, bob, bytes.fromhex(data[2:])),
                                                     "permit": _sign_permit(chain, bob, 2**256 - 1)}, timeout=60).json()
    assert r["ok"], r
    s = admin.slots(bid)[0]
    assert s.miner == bob.address and s.endpoint_commit == bytes(commit)
    # neither user ever held gas or sent a transaction
    assert w3.eth.get_balance(alice.address) == 0 and w3.eth.get_transaction_count(alice.address) == 0
    assert w3.eth.get_balance(bob.address) == 0 and w3.eth.get_transaction_count(bob.address) == 0


def test_refusals(chain):
    admin = chain["admin"]
    eve = _new_user(chain)
    post = lambda body: requests.post(chain["url"] + "/relay", json=body, timeout=30)  # noqa: E731

    # admin function
    data = bytes.fromhex(admin.c.encode_abi("curate", args=[1, True])[2:])
    r = post({"request": _sign_request(chain, eve, data)})
    assert r.status_code == 400 and "cannot be relayed" in r.json()["error"]
    # another target
    r = post({"request": _sign_request(chain, eve, data, to=chain["d"]["token"])})
    assert r.status_code == 400 and "own hub" in r.json()["error"]
    # tampered call under a valid signature
    good = _sign_request(chain, eve, bytes.fromhex(admin.c.encode_abi("claim", args=[])[2:]))
    good["data"] = admin.c.encode_abi("registerVerifier", args=[])
    r = post({"request": good})
    assert r.status_code == 400 and "signature" in r.json()["error"]
    # a call that would revert is not sent
    r = post({"request": _sign_request(chain, eve, bytes.fromhex(admin.c.encode_abi("claim", args=[])[2:]))})
    assert r.status_code == 400 and "revert" in r.json()["error"]
    assert chain["w3"].eth.get_transaction_count(eve.address) == 0
