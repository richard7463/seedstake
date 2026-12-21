"""Probe client against a real libtorrent seeder on localhost.

Covers the six cases in the dev doc: pass, wrong infohash, missing pieces,
tampered data, connection timeout, and a peer that never unchokes.
"""

import asyncio
import os
import shutil
import socket
import tempfile
import threading

import pytest

from seedstake import torrent
from seedstake.peerwire import probe
from seedstake.seeder import Seeder

PIECE = 64 * 1024


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="module")
def data():
    d = tempfile.mkdtemp(prefix="ss-probe-")
    payload = os.urandom(PIECE * 20 + 1234)  # 21 pieces, short last piece
    src = os.path.join(d, "src")
    os.makedirs(src)
    with open(os.path.join(src, "model.safetensors"), "wb") as f:
        f.write(payload)
    tbytes = torrent.create(os.path.join(src, "model.safetensors"), piece_length=PIECE)
    tpath = os.path.join(d, "model.torrent")
    with open(tpath, "wb") as f:
        f.write(tbytes)
    yield d, src, tpath, payload
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture(scope="module")
def honest(data):
    d, src, tpath, _ = data
    port = _free_port()
    s = Seeder(listen=f"127.0.0.1:{port}", public=False)
    s.add(tpath, src)
    assert s.wait_seeding(60)
    yield port
    s.close()


def run(coro):
    return asyncio.run(coro)


def test_honest_seeder_passes(data, honest):
    _, _, tpath, _ = data
    meta = torrent.load(tpath)
    r = run(probe("127.0.0.1", honest, meta, k=3))
    assert r.ok, r
    assert r.reason == "ok"
    assert r.bytes_received == sum(meta.piece_size(i) for i in r.pieces)


def test_last_short_piece(data, honest):
    _, _, tpath, _ = data
    meta = torrent.load(tpath)
    r = run(probe("127.0.0.1", honest, meta, pieces=[meta.num_pieces - 1]))
    assert r.ok, r
    assert r.bytes_received == 1234


def test_wrong_infohash(data, honest):
    d, _, _, _ = data
    other = os.path.join(d, "other.bin")
    with open(other, "wb") as f:
        f.write(os.urandom(PIECE * 3))
    meta = torrent.parse(torrent.create(other, piece_length=PIECE))
    r = run(probe("127.0.0.1", honest, meta))
    assert not r.ok
    assert r.reason in ("infohash", "handshake", "protocol")


def test_missing_pieces(data):
    d, src, tpath, payload = data
    partial_dir = os.path.join(d, "partial")
    os.makedirs(partial_dir, exist_ok=True)
    with open(os.path.join(partial_dir, "model.safetensors"), "wb") as f:
        f.write(payload[: PIECE * 10])  # only the first half
    port = _free_port()
    s = Seeder(listen=f"127.0.0.1:{port}", public=False)
    s.add(tpath, partial_dir)
    import time
    time.sleep(3)
    try:
        meta = torrent.load(tpath)
        r = run(probe("127.0.0.1", port, meta, k=2))
        assert not r.ok
        assert r.reason in ("incomplete", "choked")
    finally:
        s.close()


def test_tampered_data(data, honest):
    """A raw peer that serves wrong bytes for every block."""
    _, _, tpath, _ = data
    meta = torrent.load(tpath)
    port = _free_port()
    stop = threading.Event()

    def fake_peer():
        import struct
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", port))
        srv.listen(1)
        srv.settimeout(10)
        conn, _ = srv.accept()
        hs = conn.recv(68)
        conn.sendall(hs[:28] + meta.infohash + b"-XX0000-000000000000")
        nbytes = (meta.num_pieces + 7) // 8
        bf = bytearray(b"\xff" * nbytes)
        conn.sendall(struct.pack(">IB", 1 + nbytes, 5) + bytes(bf))
        conn.sendall(struct.pack(">IB", 1, 1))  # unchoke
        buf = b""
        conn.settimeout(5)
        try:
            while not stop.is_set():
                chunk = conn.recv(65536)
                if not chunk:
                    break
                buf += chunk
                while len(buf) >= 4:
                    (n,) = struct.unpack(">I", buf[:4])
                    if len(buf) < 4 + n:
                        break
                    msg, buf = buf[4:4 + n], buf[4 + n:]
                    if n and msg[0] == 6:
                        i, off, ln = struct.unpack(">III", msg[1:13])
                        block = b"\x00" * ln
                        conn.sendall(struct.pack(">IBII", 9 + ln, 7, i, off) + block)
        except OSError:
            pass
        conn.close()
        srv.close()

    t = threading.Thread(target=fake_peer, daemon=True)
    t.start()
    import time
    time.sleep(0.2)
    r = run(probe("127.0.0.1", port, meta, k=1))
    stop.set()
    assert not r.ok
    assert r.reason == "hash_mismatch"


def test_connect_timeout(data):
    _, _, tpath, _ = data
    meta = torrent.load(tpath)
    # 10.255.255.1 is unroutable here: the connect attempt times out.
    r = run(probe("10.255.255.1", 6881, meta, connect_timeout=1.0))
    assert not r.ok
    assert r.reason == "connect"


def test_never_unchokes(data):
    """A peer that completes the handshake, claims everything, and stays choked."""
    _, _, tpath, _ = data
    meta = torrent.load(tpath)
    port = _free_port()

    def choky():
        import struct
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", port))
        srv.listen(1)
        srv.settimeout(10)
        conn, _ = srv.accept()
        hs = conn.recv(68)
        conn.sendall(hs[:28] + meta.infohash + b"-XX0000-000000000000")
        nbytes = (meta.num_pieces + 7) // 8
        conn.sendall(struct.pack(">IB", 1 + nbytes, 5) + b"\xff" * nbytes)
        import time
        time.sleep(4)
        conn.close()
        srv.close()

    threading.Thread(target=choky, daemon=True).start()
    import time
    time.sleep(0.2)
    r = run(probe("127.0.0.1", port, meta, unchoke_timeout=2.0))
    assert not r.ok
    assert r.reason == "choked"
