"""Bencode, torrent parsing and tracker clients (HTTP + UDP) against local fake trackers."""

import asyncio
import hashlib
import os
import socket
import struct
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from seedstake import bencode, torrent, tracker
from seedstake.peerwire import parse_endpoint
from seedstake.verifier import subnet_key


def test_bencode_roundtrip():
    v = {b"a": 1, b"b": [b"x", 2, {b"c": b"d"}], b"z": -5}
    assert bencode.decode(bencode.encode(v)) == v
    assert bencode.encode({"b": 1, "a": 2}) == b"d1:ai2e1:bi1ee"


@pytest.mark.parametrize("bad", [b"i01e", b"i-0e", b"ie", b"5:abc", b"d1:ae", b"x"])
def test_bencode_rejects(bad):
    with pytest.raises(Exception):
        bencode.decode(bad)


def test_torrent_single_and_multi():
    d = tempfile.mkdtemp()
    one = os.path.join(d, "one.bin")
    data = os.urandom(70_000)
    open(one, "wb").write(data)
    m = torrent.parse(torrent.create(one, piece_length=16384, announce=["udp://t.example:80"]))
    assert m.total_length == 70_000 and m.num_pieces == 5
    assert m.pieces[0] == hashlib.sha1(data[:16384]).digest()
    assert m.piece_size(4) == 70_000 - 4 * 16384
    assert m.announce == ["udp://t.example:80"]
    assert len(m.infohash_bytes32) == 32

    folder = os.path.join(d, "repo")
    os.makedirs(os.path.join(folder, "sub"))
    open(os.path.join(folder, "a.json"), "wb").write(b"{}" * 10)
    open(os.path.join(folder, "sub", "b.safetensors"), "wb").write(os.urandom(40_000))
    mm = torrent.parse(torrent.create(folder, piece_length=16384))
    assert mm.total_length == 40_020
    assert sorted(p for p, _ in mm.files) == ["a.json", "sub/b.safetensors"]


def test_torrent_rejects_bad_piece_count():
    info = {"name": "x", "length": 100000, "piece length": 16384, "pieces": b"\x00" * 20}
    with pytest.raises(ValueError):
        torrent.parse(bencode.encode({"info": info}))


def test_endpoint_and_subnet():
    assert parse_endpoint("1.2.3.4:6881") == ("1.2.3.4", 6881)
    assert parse_endpoint("[::1]:51413") == ("::1", 51413)
    for bad in ("1.2.3.4", "1.2.3.4:0", ":80", "h:99999"):
        with pytest.raises(ValueError):
            parse_endpoint(bad)
    assert subnet_key("10.1.2.3") == subnet_key("10.1.2.200") == "10.1.2.0/24"
    assert subnet_key("10.1.3.3") != subnet_key("10.1.2.3")


PEERS = [("10.0.0.1", 6881), ("10.0.1.2", 51413)]
COMPACT = b"".join(socket.inet_aton(h) + struct.pack(">H", p) for h, p in PEERS)


def test_http_tracker():
    seen = {}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            seen["path"] = self.path
            body = bencode.encode({b"interval": 1800, b"peers": COMPACT})
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.handle_request, daemon=True).start()
    ih = os.urandom(20)
    peers = tracker.announce_http(f"http://127.0.0.1:{srv.server_port}/announce", ih)
    assert peers == PEERS
    assert "compact=1" in seen["path"]


def test_udp_tracker():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    ih = os.urandom(20)

    def serve():
        data, addr = sock.recvfrom(2048)
        proto, action, tid = struct.unpack(">QII", data[:16])
        assert proto == 0x41727101980 and action == 0
        sock.sendto(struct.pack(">IIQ", 0, tid, 0xDEADBEEF), addr)
        data, addr = sock.recvfrom(2048)
        conn, action, tid = struct.unpack(">QII", data[:16])
        assert conn == 0xDEADBEEF and action == 1 and data[16:36] == ih
        sock.sendto(struct.pack(">IIIII", 1, tid, 1800, 0, 2) + COMPACT, addr)

    threading.Thread(target=serve, daemon=True).start()
    peers = asyncio.run(tracker.announce_udp(f"udp://127.0.0.1:{port}/announce", ih))
    assert peers == PEERS
    sock.close()


def test_discover_collects_errors():
    peers, errors = asyncio.run(tracker.discover(["udp://127.0.0.1:9/announce", "ftp://nope"], os.urandom(20)))
    assert peers == []
