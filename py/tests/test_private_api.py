"""Private inference end to end on a local chain: deposit, anonymous tokens, a sealed request answered by a node,
on-chain redemption, and an OpenAI-compatible proxy. Every client request goes through a SOCKS5 proxy (Nym in
production; pproxy here) with the bypass tripwire armed."""

import json
import os
import shutil
import socket
import subprocess
import sys
import time

import pytest
import requests
from eth_account import Account
from web3 import Web3

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from seedstake import api, blind, net, pq  # noqa: E402
from seedstake.__main__ import deploy  # noqa: E402
from seedstake.chain import load_artifact  # noqa: E402

ANVIL = shutil.which("anvil") or "/root/.foundry/bin/anvil"
ADMIN = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"  # anvil's public dev key
E18 = 10**18


def _port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _wait(port):
    for _ in range(200):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            return
        except OSError:
            time.sleep(0.05)


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("api")
    port = _port()
    anv = subprocess.Popen([ANVIL, "--port", str(port), "--silent"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _wait(port)
    rpc = f"http://127.0.0.1:{port}"
    d = deploy(rpc, ADMIN)
    w3 = Web3(Web3.HTTPProvider(rpc))
    admin = Account.from_key(ADMIN)
    user, node_acct = Account.create(), Account.create()
    usd = w3.eth.contract(address=d["token"], abi=load_artifact("MockUSD")["abi"])
    for a in (user, node_acct):
        w3.provider.make_request("anvil_setBalance", [a.address, hex(10 * E18)])
        api.send(w3, admin, usd.functions.mint(a.address, 1000 * E18))
    # from here on, everything (issuer, node, client) reaches the chain through the proxy, tripwire armed
    sp = _port()
    exe = os.path.join(os.path.dirname(sys.executable), "pproxy")
    proxy = subprocess.Popen([exe if os.path.exists(exe) else "pproxy", "-l", f"socks5://127.0.0.1:{sp}"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _wait(sp)
    net.configure(f"socks5h://127.0.0.1:{sp}")
    net.reset_ledger()
    net.arm_tripwire()
    pw3 = api.w3_for(rpc)
    vault, registry = api.contracts(pw3, d["vault"], d["registry"])
    key = blind.IssuerKey.generate(1)
    now = pw3.eth.get_block("latest")["timestamp"]
    api.send(pw3, admin, vault.functions.addKey(1, key.modulus, E18 // 100, now + 86400, now + 7 * 86400))
    issuer = api.Issuer(pw3, vault, [key], str(tmp / "issuer-ledger.json"))
    isrv = issuer.serve("127.0.0.1", 0)
    kem = pq.KemKeys.load_or_create(str(tmp / "node-kem.json"))
    node = api.Node(pw3, vault, kem, node_acct.address, "echo", str(tmp / "node-spent.json"), "Demo-0.5B")
    nsrv = node.serve("127.0.0.1", 0)
    api.send(pw3, node_acct, usd.functions.approve(d["registry"], 100 * E18))
    api.send(pw3, node_acct, registry.functions.register(api.model_id("Demo-0.5B"), f"http://127.0.0.1:{nsrv.server_port}",
                                                         kem.ek, b"\x00" * 32))
    client = api.Client(pw3, vault, registry, str(tmp / "credits.json"))
    yield dict(w3=pw3, d=d, user=user, node_acct=node_acct, usd=usd, vault=vault, issuer=issuer, node=node,
               client=client, issuer_url=f"http://127.0.0.1:{isrv.server_port}", tmp=tmp)
    net.disarm_tripwire()
    net.configure(None)
    for s in (isrv, nsrv):
        s.shutdown()
    proxy.terminate()
    anv.terminate()


def test_buy_ask_and_redeem(world):
    c, user = world["client"], world["user"]
    c.deposit(user, E18 // 20)  # 0.05 USD
    assert c.buy(user, world["issuer_url"], 5) == 5
    out = c.ask("Demo-0.5B", {"messages": [{"role": "user", "content": "hello"}]})
    assert out["choices"][0]["message"]["content"] == "echo: hello"
    assert c.balance == 4
    # the node redeems on chain and is paid one token's value
    before = world["usd"].functions.balanceOf(world["node_acct"].address).call()
    assert len(world["node"].redeem(world["node_acct"])) == 1
    assert world["usd"].functions.balanceOf(world["node_acct"].address).call() - before == E18 // 100
    assert world["node"].redeem(world["node_acct"]) == []


def test_issuer_cannot_link_tokens_to_the_depositor(world):
    c = world["client"]
    ledger = (world["tmp"] / "issuer-ledger.json").read_text()
    serials = [t["serial"][2:] for t in c.wallet["tokens"]] + [t["serial"][2:] for t in world["node"].spent["tokens"]]
    sigs = [t["sig"][2:] for t in c.wallet["tokens"]]
    assert serials and not any(s in ledger for s in serials) and not any(s[:40] in ledger for s in sigs)
    assert json.loads(ledger)["issued"][world["user"].address] == str(5 * E18 // 100)


def test_cannot_buy_beyond_the_deposit(world):
    with pytest.raises(api.ApiError, match="not enough credit"):
        world["client"].buy(world["user"], world["issuer_url"], 1)


def test_a_token_is_accepted_once(world):
    c = world["client"]
    tok = c.wallet["tokens"][0]
    c.ask("Demo-0.5B", {"messages": [{"role": "user", "content": "one"}]})
    c.wallet["tokens"].insert(0, tok)  # try to spend it again
    with pytest.raises(api.ApiError, match="already spent"):
        c.ask("Demo-0.5B", {"messages": [{"role": "user", "content": "two"}]})


def test_wrong_node_key_cannot_read_the_request(world):
    other = pq.KemKeys(*__import__("kyber_py.ml_kem", fromlist=["ML_KEM_768"]).ML_KEM_768.keygen())
    blob = pq.seal(world["node"].kem.ek, b'{"x":1}', api.INFO + bytes.fromhex(world["node"].address[2:]))
    with pytest.raises(Exception):
        pq.open_sealed(other.dk, blob, api.INFO + bytes.fromhex(world["node"].address[2:]))


def test_openai_compatible_proxy(world):
    c = world["client"]
    srv = c.proxy("Demo-0.5B", "127.0.0.1", 0)
    try:
        with net.allow_direct("local app talking to the local proxy"):
            s = requests.Session()
            s.trust_env = False
            r = s.post(f"http://127.0.0.1:{srv.server_port}/v1/chat/completions",
                       json={"model": "Demo-0.5B", "messages": [{"role": "user", "content": "via proxy"}]}, timeout=60)
        assert r.status_code == 200 and r.json()["choices"][0]["message"]["content"] == "echo: via proxy"
    finally:
        srv.shutdown()


def test_nothing_went_around_the_proxy(world):
    s = net.summary()
    assert s["blocked"] == 0 and s["direct"] == 0 and s["via_nym"] > 10
