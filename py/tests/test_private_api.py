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
    yield dict(w3=pw3, d=d, user=user, node_acct=node_acct, usd=usd, vault=vault, issuer=issuer, node=node, admin=admin, key=key,
               client=client, issuer_url=f"http://127.0.0.1:{isrv.server_port}", tmp=tmp,
               node_url=f"http://127.0.0.1:{nsrv.server_port}")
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


def test_anonymous_trial_with_proof_of_work(world, tmp_path):
    """No wallet, no identity: solve a small proof of work, get trial tokens paid from a sponsor deposit."""
    admin, w3, vault = world["admin"], world["w3"], world["vault"]
    api.send(w3, admin, world["usd"].functions.mint(admin.address, E18))
    api.send(w3, admin, world["usd"].functions.approve(vault.address, E18))
    api.send(w3, admin, vault.functions.deposit(E18 // 25))  # budget: 4 tokens of 0.01
    iss = api.Issuer(w3, vault, [world["key"]], str(tmp_path / "trial-ledger.json"), trial_account=admin.address,
                     trial_count=3, trial_bits=8)
    srv = iss.serve("127.0.0.1", 0)
    url = f"http://127.0.0.1:{srv.server_port}"
    try:
        anon = api.Client(w3, vault, world["client"].registry, str(tmp_path / "anon.json"))
        assert anon.trial(url) == 3
        out = anon.ask("Demo-0.5B", {"messages": [{"role": "user", "content": "trial"}]})
        assert out["choices"][0]["message"]["content"] == "echo: trial"
        # a solved challenge cannot be replayed
        s_ = net.session()
        c = s_.get(url + "/trial", timeout=30).json()
        ch, i = bytes.fromhex(c["challenge"]), 0
        while not api.pow_ok(ch, i.to_bytes(8, "big"), c["bits"]):
            i += 1
        p = blind.blind(1, world["key"].n, bytes(vault.functions.domain().call()), w3.eth.chain_id)
        body = {"challenge": c["challenge"], "solution": i.to_bytes(8, "big").hex(), "key_id": 1, "blinded": [hex(p.blinded)]}
        assert s_.post(url + "/trial", json=body, timeout=30).status_code == 200
        assert s_.post(url + "/trial", json=body, timeout=30).status_code == 401
        # the sponsor budget (4 tokens) is now used up
        with pytest.raises(api.ApiError, match="budget"):
            anon.trial(url)
        # a wrong proof of work is refused
        c = s_.get(url + "/trial", timeout=30).json()
        bad = {**body, "challenge": c["challenge"], "solution": "00" * 8}
        r = s_.post(url + "/trial", json=bad, timeout=30)
        assert r.status_code in (401, 402)
    finally:
        srv.shutdown()


def test_try_page_in_a_browser(world, tmp_path):
    """The web page does the whole thing in the browser: proof of work, blind tokens, ML-KEM sealing, answer."""
    import functools
    import http.server
    import threading
    admin, w3, vault = world["admin"], world["w3"], world["vault"]
    api.send(w3, admin, world["usd"].functions.mint(admin.address, E18))
    api.send(w3, admin, world["usd"].functions.approve(vault.address, E18))
    api.send(w3, admin, vault.functions.deposit(E18 // 10))
    iss = api.Issuer(w3, vault, [world["key"]], str(tmp_path / "web-ledger.json"), trial_account=admin.address,
                     trial_count=3, trial_bits=10)
    isrv = iss.serve("127.0.0.1", 0)
    web = ROOT_WEB = os.path.join(os.path.dirname(__file__), "..", "..", "web")
    site = tmp_path / "site"
    shutil.copytree(web, site, ignore=shutil.ignore_patterns("node_modules", "tests"))
    shutil.copy(os.path.join(web, "tests", "mock-mixfetch.js"), site / "mock-mixfetch.js")
    rpc = world["w3"].provider.endpoint_uri
    (site / "config.json").write_text(json.dumps({"rpc": rpc, "chainId": 31337, "hub": world["d"]["hub"], "vault": vault.address,
                                                 "registry": world["d"]["registry"], "issuer": f"http://127.0.0.1:{isrv.server_port}",
                                                 "models": ["Demo-0.5B"], "nymModule": "../mock-mixfetch.js",
                                                 "inferenceOrigins": [world["node_url"], f"http://127.0.0.1:{isrv.server_port}"]}))
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
    from build_site import apply_csp
    apply_csp(site, json.loads((site / "config.json").read_text()))
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site))
    h.log_message = lambda *a: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        r = subprocess.run(["node", os.path.join(web, "tests", "try.mjs"), f"http://127.0.0.1:{srv.server_port}/try/"],
                           capture_output=True, text=True, timeout=180)
        out = json.loads(r.stdout.strip().splitlines()[-1])
        assert out["errs"] == [], out
        assert out["before"] == "0" and out["tokens"] == "3" and out["left"] == "2"
        assert out["answer"] == "echo: hello from the browser"
        assert "Nym connected" in out["net"] and "Nym mixnet" in out["tech"]
        assert out["blocked"] == 0
    finally:
        srv.shutdown()
        isrv.shutdown()


def test_routing_report_private_inference_section(world, tmp_path):
    """tools/nym_evidence.py evidences the private flow: trial tokens, verified node key, one sealed answer, no
    direct connection (here the proxy is a local SOCKS5 stand-in for Nym)."""
    import types
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
    import nym_evidence
    admin, w3, vault = world["admin"], world["w3"], world["vault"]
    api.send(w3, admin, world["usd"].functions.mint(admin.address, E18))
    api.send(w3, admin, world["usd"].functions.approve(vault.address, E18))
    api.send(w3, admin, vault.functions.deposit(E18 // 10))
    iss = api.Issuer(w3, vault, [world["key"]], str(tmp_path / "ev-ledger.json"), trial_account=admin.address,
                     trial_count=2, trial_bits=8)
    isrv = iss.serve("127.0.0.1", 0)
    socks = net._proxy
    a = types.SimpleNamespace(socks=socks, rpc=world["w3"].provider.endpoint_uri, issuer=f"http://127.0.0.1:{isrv.server_port}",
                              vault=vault.address, registry=world["d"]["registry"], model="Demo-0.5B",
                              prompt="hello report", runs=1)
    lat = []
    res = nym_evidence.private_inference(a, lat)
    net.configure(socks)
    assert res["trial_tokens"] == 2 and res["nodes_with_verified_key"] == 1, res
    assert res["answer_preview"] == "echo: hello report" and res["tokens_left"] == 1
    assert res["tripwire"]["direct"] == 0 and res["tripwire"]["blocked"] == 0 and res["tripwire"]["through_nym"] > 0
    assert res["ok"] and net.tripwire_armed()
    assert [x["flow"] for x in lat] == ["Issuer: token key (GET /keys)", "Inference node: ML-KEM key (GET /v1/key)"]
    md = nym_evidence.render({"generated_at": "now", "chain_id": 31337, "rpc_host": "x", "socks": socks, "flows": [],
                              "observed": {"by_kind": {}, "ledgers": []}, "echo": [], "bypass": [], "latency": lat,
                              "transactions": [], "inference": res})
    assert "## 6. Private inference, end to end through Nym" in md and "**PASS**" in md


def test_mcp_server_for_agents(world, tmp_path):
    """An agent talks MCP over stdio to `seedstake api mcp`: it lists the tools, gets trial tokens on demand and gets
    a private answer. The server process routes through the SOCKS5 stand-in with its own tripwire armed and refuses
    to start without a proxy."""
    admin, w3, vault = world["admin"], world["w3"], world["vault"]
    api.send(w3, admin, world["usd"].functions.mint(admin.address, E18))
    api.send(w3, admin, world["usd"].functions.approve(vault.address, E18))
    api.send(w3, admin, vault.functions.deposit(E18 // 10))
    iss = api.Issuer(w3, vault, [world["key"]], str(tmp_path / "mcp-ledger.json"), trial_account=admin.address,
                     trial_count=2, trial_bits=8)
    isrv = iss.serve("127.0.0.1", 0)
    rpc = world["w3"].provider.endpoint_uri
    base = [sys.executable, "-m", "seedstake", "--rpc", rpc]
    tail = ["api", "mcp", "--vault", vault.address, "--registry", world["d"]["registry"], "--model", "Demo-0.5B",
            "--issuer", f"http://127.0.0.1:{isrv.server_port}", "--wallet", str(tmp_path / "agent-credits.json")]
    env = {**os.environ, "SEEDSTAKE_SOCKS": ""}
    env.pop("SEEDSTAKE_SOCKS")
    cwd = os.path.join(os.path.dirname(__file__), "..")
    no_proxy = subprocess.run(base + tail, input="", capture_output=True, text=True, timeout=60, cwd=cwd, env=env)
    assert no_proxy.returncode != 0 and "needs --nym" in no_proxy.stderr
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                                                           "clientInfo": {"name": "test-agent", "version": "1"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "private_ask", "arguments": {"prompt": "hello agent"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "token_balance", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 5, "method": "nope"}]
    led = tmp_path / "mcp-run-ledger.json"
    r = subprocess.run(base[:3] + ["--nym", net._proxy, "--ledger", str(led)] + base[3:] + tail,
                       input="\n".join(json.dumps(m) for m in msgs) + "\n", capture_output=True, text=True, timeout=180, cwd=cwd, env=env)
    out = [json.loads(x) for x in r.stdout.splitlines() if x.strip()]
    assert [m["id"] for m in out] == [1, 2, 3, 4, 5], r.stderr[-2000:]
    assert out[0]["result"]["serverInfo"]["name"] == "seedstake-private-inference"
    assert {t["name"] for t in out[1]["result"]["tools"]} == {"private_ask", "token_balance", "get_trial_tokens", "list_private_nodes"}
    assert out[2]["result"] == {"content": [{"type": "text", "text": "echo: hello agent"}], "isError": False}
    assert out[3]["result"]["content"][0]["text"] == "1 anonymous tokens left"
    assert out[4]["error"]["code"] == -32601
    s = json.loads(led.read_text())["summary"]
    assert s["direct"] == 0 and s["blocked"] == 0 and s["via_nym"] > 0


def test_node_backend_url_model_name_and_loopback_rule(world, tmp_path):
    """A node pointed at an Ollama-style base URL posts to .../chat/completions with the backend's own model name,
    and refuses a backend on another host unless told otherwise."""
    import http.server
    import threading
    assert api.normalize_backend("http://127.0.0.1:11434/v1") == "http://127.0.0.1:11434/v1/chat/completions"
    assert api.normalize_backend("http://localhost:8000/v1/chat/completions/") == "http://localhost:8000/v1/chat/completions"
    assert api.normalize_backend("echo") == "echo"
    with pytest.raises(ValueError, match="on this machine"):
        api.normalize_backend("https://api.example.com/v1")
    assert api.normalize_backend("https://api.example.com/v1", allow_remote=True).endswith("/v1/chat/completions")
    with pytest.raises(ValueError):
        api.normalize_backend("ftp://127.0.0.1/x")
    seen = {}

    class B(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            seen["path"] = self.path
            seen["body"] = json.loads(self.rfile.read(int(self.headers["content-length"])))
            out = json.dumps({"choices": [{"message": {"role": "assistant", "content": "real backend"}}]}).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), B)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    kem = pq.KemKeys.load_or_create(str(tmp_path / "k.json"))
    n = api.Node(world["w3"], world["vault"], kem, world["node_acct"].address, f"http://127.0.0.1:{srv.server_port}/v1",
                 str(tmp_path / "spent.json"), "Qwen2.5-0.5B-Instruct", backend_model="qwen2.5:0.5b")
    out = n._infer({"model": "Qwen2.5-0.5B-Instruct", "messages": [{"role": "user", "content": "hi"}], "stream": True})
    srv.shutdown()
    assert out["choices"][0]["message"]["content"] == "real backend"
    assert seen["path"] == "/v1/chat/completions"
    assert seen["body"]["model"] == "qwen2.5:0.5b" and seen["body"]["stream"] is False


def test_token_kept_when_the_request_never_reaches_the_node(world, tmp_path):
    """If the connection to the node fails, the token goes back into the wallet instead of being lost."""
    import requests
    c = api.Client(world["w3"], world["vault"], api.contracts(world["w3"], world["vault"].address, world["d"]["registry"])[1],
                   str(tmp_path / "w.json"))
    c.wallet["tokens"] = [{"serial": "0x01", "key_id": 1, "sig": "0x02"}]
    kem = pq.KemKeys.load_or_create(str(tmp_path / "k2.json"))
    dead = _port()
    c.nodes = lambda model, require_tee=False: [{"address": world["node_acct"].address, "endpoint": f"http://127.0.0.1:{dead}", "kem": kem.ek}]
    with pytest.raises(requests.ConnectionError):
        c.ask("Demo-0.5B", {"messages": [{"role": "user", "content": "x"}]})
    assert c.balance == 1
