"""BitTorrent v2 block-level probe: real libtorrent seeder plus adversarial fake peers."""

import asyncio
import os
import shutil
import socket
import struct
import tempfile
import threading
import time

import pytest

from seedstake import torrent
from seedstake.peerwire import choose_blocks, probe_v2
from seedstake.seeder import Seeder

PIECE = 256 * 1024  # 16 blocks per piece


def _port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="module")
def repo():
    d = tempfile.mkdtemp(prefix="ss-v2-")
    root = os.path.join(d, "Demo-7B")
    os.makedirs(root)
    files = {
        "model-00001-of-00002.safetensors": os.urandom(PIECE * 5 + 12345),
        "model-00002-of-00002.safetensors": os.urandom(PIECE * 3),
        "tokenizer.json": os.urandom(40_000),  # smaller than a piece, several blocks
        "config.json": b'{"arch":"demo"}',  # a single block
    }
    for n, b in files.items():
        with open(os.path.join(root, n), "wb") as f:
            f.write(b)
    tpath = os.path.join(d, "demo.torrent")
    with open(tpath, "wb") as f:
        f.write(torrent.create_hybrid(root, piece_length=PIECE))
    yield d, root, tpath, files
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture(scope="module")
def seeder(repo):
    d, _, tpath, _ = repo
    port = _port()
    s = Seeder(listen=f"127.0.0.1:{port}", public=False)
    s.add(tpath, d)
    assert s.wait_seeding(60)
    yield port
    s.close()


def test_metainfo_v2(repo):
    _, _, tpath, files = repo
    m = torrent.load(tpath)
    assert m.is_v2
    by = {f.path: f for f in m.v2_files}
    for name, data in files.items():
        f = by[name]
        assert f.length == len(data)
        assert f.offset % PIECE == 0  # hybrid torrents piece-align every file
        assert torrent.merkle_tree(torrent.block_hashes(data))[-1][0] == f.root


def test_honest_v2_seeder_passes(repo, seeder):
    m = torrent.load(repo[2])
    r = asyncio.run(probe_v2("127.0.0.1", seeder, m, n_blocks=64))
    assert r.ok, r
    assert r.bytes_received <= (64 + 8) * 16384  # bulk blocks + timing blocks
    assert len(r.timing_ms) == 8


def test_every_file_kind(repo, seeder):
    """Big file (piece-layer check), sub-piece file (root check), single block (leaf = root)."""
    m = torrent.load(repo[2])
    picks = []
    for fi, f in enumerate(m.v2_files):
        picks += [(fi, 0), (fi, f.num_blocks - 1)]
    r = asyncio.run(probe_v2("127.0.0.1", seeder, m, blocks=sorted(set(picks))))
    assert r.ok, r


def test_v1_only_torrent_is_refused(repo):
    d = repo[0]
    p = os.path.join(d, "v1.bin")
    open(p, "wb").write(os.urandom(50_000))
    m = torrent.parse(torrent.create(p, piece_length=16384))
    with pytest.raises(ValueError):
        asyncio.run(probe_v2("127.0.0.1", 1, m))


class FakeV2Peer:
    """Serves the torrent from memory. mode: 'zero_data' sends wrong bytes with honest proofs;
    'bad_proof' sends honest bytes with a forged uncle; 'no_v2' never answers hash requests."""

    def __init__(self, meta, files, mode):
        self.meta, self.mode = meta, mode
        self.trees = {}
        for f in meta.v2_files:
            data = files[f.path]
            self.trees[f.root] = torrent.merkle_tree(torrent.block_hashes(data))
        self.stream = bytearray(meta.num_pieces * meta.piece_length)
        for f in meta.v2_files:
            self.stream[f.offset:f.offset + f.length] = files[f.path]
        self.port = _port()
        threading.Thread(target=self.serve, daemon=True).start()
        time.sleep(0.1)

    def serve(self):
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", self.port))
        srv.listen(1)
        srv.settimeout(10)
        c, _ = srv.accept()
        hs = c.recv(68)
        res = bytearray(8)
        if self.mode != "no_v2":
            res[7] |= 0x10
        c.sendall(hs[:20] + bytes(res) + self.meta.infohash + b"-XX0000-000000000000")
        nb = (self.meta.num_pieces + 7) // 8
        c.sendall(struct.pack(">IB", 1 + nb, 5) + b"\xff" * nb + struct.pack(">IB", 1, 1))
        buf = b""
        c.settimeout(15)
        try:
            while True:
                chunk = c.recv(65536)
                if not chunk:
                    break
                buf += chunk
                while len(buf) >= 4:
                    (n,) = struct.unpack(">I", buf[:4])
                    if len(buf) < 4 + n:
                        break
                    msg, buf = buf[4:4 + n], buf[4 + n:]
                    if not n:
                        continue
                    if msg[0] == 6:
                        i, off, ln = struct.unpack(">III", msg[1:13])
                        start = i * self.meta.piece_length + off
                        blk = bytes(self.stream[start:start + ln])
                        if self.mode == "zero_data":
                            blk = b"\x00" * ln
                        if self.mode == "slow_relay":
                            time.sleep(0.2)  # as if fetching each block from somewhere else
                        c.sendall(struct.pack(">IBII", 9 + ln, 7, i, off) + blk)
                    elif msg[0] == 21 and self.mode != "no_v2":
                        root = msg[1:33]
                        base, idx, length, layers = struct.unpack(">IIII", msg[33:49])
                        lv = self.trees[root]
                        hs_ = lv[base][idx:idx + length]
                        pos = (idx // length)
                        for L in range(base + (length.bit_length() - 1), base + (length.bit_length() - 1) + layers):
                            sib = pos ^ 1
                            hs_.append(lv[L][sib] if sib < len(lv[L]) else torrent.ZERO32)
                            pos //= 2
                        if self.mode == "bad_proof" and len(hs_) > 2:
                            hs_[-1] = b"\x11" * 32
                        body = msg[1:49] + b"".join(hs_)
                        c.sendall(struct.pack(">IB", 1 + len(body), 22) + body)
        except OSError:
            pass
        c.close()
        srv.close()


@pytest.mark.parametrize("mode,reason", [("zero_data", "hash_mismatch"), ("bad_proof", "bad_proof"), ("no_v2", "no_v2")])
def test_adversarial_peers(repo, mode, reason):
    _, _, tpath, files = repo
    m = torrent.load(tpath)
    big = next(i for i, f in enumerate(m.v2_files) if f.length > PIECE)
    peer = FakeV2Peer(m, files, mode)
    r = asyncio.run(probe_v2("127.0.0.1", peer.port, m, blocks=[(big, 3), (big, 40)]))
    assert not r.ok
    assert r.reason == reason, r


def test_fake_peer_honest_mode_passes(repo):
    """Sanity check of the fake peer itself: honest mode must pass."""
    _, _, tpath, files = repo
    m = torrent.load(tpath)
    peer = FakeV2Peer(m, files, "honest")
    r = asyncio.run(probe_v2("127.0.0.1", peer.port, m, blocks=choose_blocks(m, 20)))
    assert r.ok, r


def test_honest_seeder_random_reads_are_fast(repo, seeder):
    m = torrent.load(repo[2])
    r = asyncio.run(probe_v2("127.0.0.1", seeder, m, n_blocks=16, timing_rounds=8, max_excess_ms=100))
    assert r.ok, r
    assert len(r.timing_ms) == 8
    assert r.excess_ms is not None and r.excess_ms < 100


def test_relaying_peer_is_caught_by_timing(repo):
    """Serves correct data and proofs, but every block takes 200 ms to arrive: a relay."""
    _, _, tpath, files = repo
    m = torrent.load(tpath)
    peer = FakeV2Peer(m, files, "slow_relay")
    r = asyncio.run(probe_v2("127.0.0.1", peer.port, m, n_blocks=2, timing_rounds=5, max_excess_ms=100))
    assert not r.ok
    assert r.reason == "slow_random_access", r
    assert r.excess_ms > 150


def test_timing_is_only_recorded_without_a_limit(repo):
    _, _, tpath, files = repo
    m = torrent.load(tpath)
    peer = FakeV2Peer(m, files, "slow_relay")
    r = asyncio.run(probe_v2("127.0.0.1", peer.port, m, n_blocks=2, timing_rounds=3))
    assert r.ok, r
    assert r.excess_ms > 150
