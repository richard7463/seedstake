"""Privacy layer: ML-KEM sealing of endpoints, and routing through a SOCKS5 proxy (a Nym client in
production; pproxy stands in for it here). Routing must cover RPC, downloads and probes, and must fail
closed when the proxy is down."""

import asyncio
import http.server
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time

import pytest

from seedstake import net, pq, torrent, tracker
from seedstake.chain import fetch_torrent
from seedstake.peerwire import choose_blocks, probe_v2

sys.path.insert(0, os.path.dirname(__file__))
from test_probe_v2 import FakeV2Peer, repo  # noqa: E402,F401  (fixture reused)

HUB = "0x" + "11" * 20
V1, V2 = "0x" + "aa" * 20, "0x" + "bb" * 20


def _port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


# ---------------------------------------------------------------------- ML-KEM sealing

@pytest.fixture(scope="module")
def keys(tmp_path_factory):
    d = tmp_path_factory.mktemp("kem")
    return pq.KemKeys.load_or_create(str(d / "v1.kem")), pq.KemKeys.load_or_create(str(d / "v2.kem"))


def test_key_file_is_private_and_reloads(tmp_path):
    p = str(tmp_path / "k.kem")
    k = pq.KemKeys.load_or_create(p)
    assert len(k.ek) == pq.EK_LEN
    assert oct(os.stat(p).st_mode & 0o777) == "0o600"
    assert pq.KemKeys.load_or_create(p).dk == k.dk


def test_seal_open_roundtrip(keys):
    k1, k2 = keys
    salt = os.urandom(32)
    commit = pq.endpoint_commit("203.0.113.7:6881", salt)
    to, blobs = pq.seal_for([(V1, k1.ek), (V2, k2.ek)], "203.0.113.7:6881", salt, 97, HUB, 3, 1, 5)
    assert [t.lower() for t in to] == [V1, V2]
    assert b"203.0.113.7" not in blobs[0]
    for who, k, blob in ((V1, k1, blobs[0]), (V2, k2, blobs[1])):
        assert pq.open_endpoint(k, blob, commit, 97, HUB, 3, 1, 5, who) == "203.0.113.7:6881"


def test_blob_is_useless_to_anyone_else(keys):
    k1, k2 = keys
    salt = os.urandom(32)
    commit = pq.endpoint_commit("198.51.100.4:51413", salt)
    _, blobs = pq.seal_for([(V1, k1.ek)], "198.51.100.4:51413", salt, 97, HUB, 3, 1, 5)
    with pytest.raises(ValueError):  # another verifier's key
        pq.open_endpoint(k2, blobs[0], commit, 97, HUB, 3, 1, 5, V1)
    with pytest.raises(ValueError):  # replayed into the next epoch
        pq.open_endpoint(k1, blobs[0], commit, 97, HUB, 3, 1, 6, V1)
    with pytest.raises(ValueError):  # replayed into another slot / bounty / chain
        pq.open_endpoint(k1, blobs[0], commit, 97, HUB, 3, 2, 5, V1)
    with pytest.raises(ValueError):
        pq.open_endpoint(k1, blobs[0], commit, 56, HUB, 3, 1, 5, V1)
    tampered = bytearray(blobs[0])
    tampered[-1] ^= 1
    with pytest.raises(ValueError):
        pq.open_endpoint(k1, bytes(tampered), commit, 97, HUB, 3, 1, 5, V1)


def test_miner_cannot_show_different_endpoints(keys):
    """The commitment on chain pins the endpoint: a different one does not verify."""
    k1, _ = keys
    salt = os.urandom(32)
    commit = pq.endpoint_commit("203.0.113.7:6881", salt)
    _, blobs = pq.seal_for([(V1, k1.ek)], "203.0.113.99:6881", salt, 97, HUB, 3, 1, 5)
    with pytest.raises(ValueError, match="commitment"):
        pq.open_endpoint(k1, blobs[0], commit, 97, HUB, 3, 1, 5, V1)


def test_commitment_matches_solidity_encoding():
    # keccak256(abi.encode("a:1", bytes32(uint256(1)))), as in Sealed.t.sol
    from eth_abi import encode
    from eth_utils import keccak
    salt = (1).to_bytes(32, "big")
    assert pq.endpoint_commit("a:1", salt) == keccak(encode(["string", "bytes32"], ["a:1", salt]))


# ---------------------------------------------------------------------- routing

@pytest.fixture(scope="module")
def socks():
    port = _port()
    exe = shutil.which("pproxy") or os.path.join(os.path.dirname(sys.executable), "pproxy")
    proc = subprocess.Popen([exe, "-l", f"socks5://127.0.0.1:{port}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            break
        except OSError:
            time.sleep(0.05)
    yield f"socks5h://127.0.0.1:{port}"
    proc.terminate()


@pytest.fixture()
def routed(socks):
    net.configure(socks)
    net.reset_ledger()
    yield socks
    net.configure(None)
    net.reset_ledger()


@pytest.fixture(scope="module")
def web(repo):  # noqa: F811
    d, _, tpath, _ = repo

    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=d, **k)

        def log_message(self, *a):
            pass

        def do_POST(self):  # a stand-in JSON-RPC endpoint
            n = int(self.headers.get("content-length", 0))
            req = json.loads(self.rfile.read(n))
            body = json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": "0x61"}).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}", os.path.basename(tpath)
    srv.shutdown()


def test_rpc_and_downloads_go_through_the_proxy(routed, web, repo):  # noqa: F811
    base, tname = web
    from web3 import Web3
    w3 = Web3(Web3.HTTPProvider(base, session=net.session()))
    assert w3.eth.chain_id == 97
    meta = fetch_torrent(f"{base}/{tname}", None)
    assert meta.name == "Demo-7B"
    s = net.summary()
    assert s["direct"] == 0 and s["by_kind"]["rpc"]["via_nym"] >= 1 and s["by_kind"]["http"]["via_nym"] >= 1


def test_fails_closed_when_the_proxy_is_down(web):
    base, tname = web
    net.configure(f"socks5h://127.0.0.1:{_port()}")  # nothing listens there
    net.reset_ledger()
    try:
        with pytest.raises(Exception):
            fetch_torrent(f"{base}/{tname}", None)
        from web3 import Web3
        with pytest.raises(Exception):
            Web3(Web3.HTTPProvider(base, session=net.session())).eth.chain_id
        assert net.summary()["direct"] == 0  # no silent fallback
    finally:
        net.configure(None)


def test_udp_trackers_are_skipped_not_leaked(routed):
    peers, errors = asyncio.run(tracker.discover(["udp://127.0.0.1:1/announce"], b"\x00" * 20))
    assert peers == [] and any("skipped" in e for e in errors)
    assert net.summary()["total"] == 0


def test_probe_through_the_proxy_checks_data_but_not_timing(routed, repo):  # noqa: F811
    _, _, tpath, files = repo
    m = torrent.load(tpath)
    peer = FakeV2Peer(m, files, "honest")
    r = asyncio.run(probe_v2("127.0.0.1", peer.port, m, blocks=choose_blocks(m, 12), timing_rounds=8,
                             max_excess_ms=1, via_proxy=True))
    assert r.ok, r
    assert r.timing_ms == [] and "mixnet" in r.detail
    assert net.summary()["by_kind"]["peer"]["via_nym"] == 1


def test_probe_is_direct_unless_asked(routed, repo):  # noqa: F811
    _, _, tpath, files = repo
    m = torrent.load(tpath)
    peer = FakeV2Peer(m, files, "honest")
    net.arm_tripwire()
    try:  # the timed probe is a declared exception: it gets past the tripwire and is logged as one
        r = asyncio.run(probe_v2("127.0.0.1", peer.port, m, blocks=choose_blocks(m, 8), timing_rounds=4))
    finally:
        net.disarm_tripwire()
    assert r.ok and len(r.timing_ms) == 4
    assert net.summary()["by_kind"]["peer"]["exception"] == 1 and net.summary()["blocked"] == 0


def test_ledger_file(routed, web, tmp_path):
    base, tname = web
    fetch_torrent(f"{base}/{tname}", None)
    out = tmp_path / "ledger.json"
    s = net.write_ledger(str(out))
    j = json.loads(out.read_text())
    assert j["proxy"] == routed and s["via_nym"] == len(j["connections"]) >= 1


def test_tripwire_blocks_any_bypass(routed, web):
    """Negative control: code that ignores the proxy is caught, and DNS does not leak either."""
    import requests
    base, tname = web
    net.arm_tripwire()
    try:
        # the routed path still works
        assert net.http_get(f"{base}/{tname}")[:1] == b"d"
        # a library that opens its own direct connection is refused
        plain = requests.Session()
        plain.trust_env = False
        with pytest.raises(requests.exceptions.ConnectionError):
            plain.get(f"{base}/{tname}", timeout=5)
        # so is a raw socket and a UDP datagram
        with pytest.raises(net.BypassBlocked):
            socket.create_connection(("127.0.0.1", int(base.rsplit(":", 1)[1])), 2)
        with pytest.raises(net.BypassBlocked):
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("127.0.0.1", 6881))
        # and a DNS lookup, which would tell the resolver which host we are about to visit
        with pytest.raises(net.BypassBlocked):
            socket.getaddrinfo("example.com", 443)
        # a declared exception is let through
        with net.allow_direct("test"):
            socket.create_connection(("127.0.0.1", int(base.rsplit(":", 1)[1])), 2).close()
    finally:
        net.disarm_tripwire()
    s = net.summary()
    assert s["blocked"] >= 4 and s["direct"] == 0
    kinds = {r["kind"] for r in net.LEDGER if r["route"] == "blocked"}
    assert {"bypass", "dns"} <= kinds
    assert not net.tripwire_armed()
