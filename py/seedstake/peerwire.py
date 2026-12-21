"""Probe a single BitTorrent peer over the peer wire protocol (BEP 3).

A probe connects to a peer like an ordinary downloader, checks that it serves the
expected infohash and claims every piece, then downloads `k` randomly chosen whole
pieces and checks each against the SHA-1 in the torrent. It never touches HTTP
sources, so passing proves the peer itself can serve the data.
"""

from __future__ import annotations

import asyncio
import hashlib
import secrets
import socket
import string
import struct
import time
from dataclasses import asdict, dataclass, field

from .torrent import BLOCK as _B, Metainfo
from . import net

PSTR = b"BitTorrent protocol"
BLOCK = 16 * 1024
MAX_IN_FLIGHT = 16

CHOKE, UNCHOKE, INTERESTED, NOT_INTERESTED, HAVE, BITFIELD, REQUEST, PIECE, CANCEL = range(9)
HAVE_ALL, HAVE_NONE, REJECT = 0x0E, 0x0F, 0x10

_rand = secrets.SystemRandom()


def random_peer_id() -> bytes:
    """A peer id shaped like a common client, so verifiers do not stand out."""
    alphabet = string.ascii_letters + string.digits
    return b"-qB4650-" + "".join(_rand.choice(alphabet) for _ in range(12)).encode()


@dataclass
class ProbeResult:
    ok: bool
    reason: str
    endpoint: str
    infohash: str
    pieces: list[int] = field(default_factory=list)
    bytes_received: int = 0
    connect_ms: int | None = None
    unchoke_ms: int | None = None
    transfer_ms: int | None = None
    deadline_ms: int | None = None
    started_at: float = 0.0
    detail: str = ""
    rtt_ms: float | None = None  # TCP connect time, about one network round trip
    excess_ms: float | None = None  # median random-read latency beyond the round trip and transfer time
    timing_ms: list[float] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


class ProbeFailure(Exception):
    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


async def _read_msg(reader: asyncio.StreamReader, max_len: int) -> tuple[int | None, bytes]:
    hdr = await reader.readexactly(4)
    (n,) = struct.unpack(">I", hdr)
    if n == 0:
        return None, b""  # keep-alive
    if n > max_len:
        raise ProbeFailure("protocol", f"message of {n} bytes is too large")
    body = await reader.readexactly(n)
    return body[0], body[1:]


def _msg(msg_id: int, payload: bytes = b"") -> bytes:
    return struct.pack(">IB", 1 + len(payload), msg_id) + payload


def _has_all(bitfield: bytes, n: int) -> bool:
    if len(bitfield) < (n + 7) // 8:
        return False
    full, rem = divmod(n, 8)
    if any(b != 0xFF for b in bitfield[:full]):
        return False
    if rem:
        mask = (0xFF << (8 - rem)) & 0xFF
        if bitfield[full] & mask != mask:
            return False
    return True


def choose_pieces(meta: Metainfo, k: int, rng: secrets.SystemRandom | None = None) -> list[int]:
    rng = rng or _rand
    k = max(1, min(k, meta.num_pieces))
    return sorted(rng.sample(range(meta.num_pieces), k))


async def probe(
    host: str,
    port: int,
    meta: Metainfo,
    k: int = 2,
    pieces: list[int] | None = None,
    connect_timeout: float = 10.0,
    unchoke_timeout: float = 15.0,
    base_deadline: float = 10.0,
    min_rate: float = 2_000_000.0,
    require_full: bool = True,
    via_proxy: bool = False,
) -> ProbeResult:
    """Probe one peer. Never raises; failures come back as ProbeResult(ok=False)."""
    endpoint = f"{host}:{port}"
    res = ProbeResult(ok=False, reason="", endpoint=endpoint, infohash=meta.infohash_hex, started_at=time.time())
    chosen = pieces if pieces is not None else choose_pieces(meta, k)
    res.pieces = list(chosen)
    total = sum(meta.piece_size(i) for i in chosen)
    deadline = base_deadline + total / min_rate
    res.deadline_ms = int(deadline * 1000)
    writer = None
    t0 = time.monotonic()
    try:
        try:
            reader, writer = await net.open_tcp(host, port, connect_timeout, via_proxy=via_proxy)
        except (OSError, asyncio.TimeoutError) as e:
            raise ProbeFailure("connect", str(e) or type(e).__name__)
        writer.write(bytes([len(PSTR)]) + PSTR + b"\x00" * 8 + meta.infohash + random_peer_id())
        await writer.drain()
        try:
            hs = await asyncio.wait_for(reader.readexactly(68), connect_timeout)
        except (asyncio.IncompleteReadError, asyncio.TimeoutError, OSError) as e:
            raise ProbeFailure("handshake", type(e).__name__)
        if hs[0] != len(PSTR) or hs[1:20] != PSTR:
            raise ProbeFailure("handshake", "not a BitTorrent peer")
        if hs[28:48] != meta.infohash:
            raise ProbeFailure("infohash", hs[28:48].hex())
        res.connect_ms = int((time.monotonic() - t0) * 1000)

        writer.write(_msg(INTERESTED))
        await writer.drain()

        max_len = 13 + max(BLOCK, (meta.num_pieces + 7) // 8)
        bitfield = bytearray((meta.num_pieces + 7) // 8)
        saw_bitfield = False
        choked = True

        def mark_have(i: int) -> None:
            if 0 <= i < meta.num_pieces:
                bitfield[i // 8] |= 0x80 >> (i % 8)

        # Phase 1: learn what the peer has, and wait to be unchoked.
        t1 = time.monotonic()
        while choked or not saw_bitfield:
            left = unchoke_timeout - (time.monotonic() - t1)
            if left <= 0:
                raise ProbeFailure("choked" if saw_bitfield else "incomplete", "no unchoke or no piece map in time")
            try:
                mid, payload = await asyncio.wait_for(_read_msg(reader, max_len), left)
            except asyncio.TimeoutError:
                continue
            except asyncio.IncompleteReadError:
                raise ProbeFailure("protocol", "peer closed the connection")
            if mid == BITFIELD:
                bitfield[:] = payload[: len(bitfield)].ljust(len(bitfield), b"\x00")
                saw_bitfield = True
            elif mid == HAVE and len(payload) == 4:
                mark_have(struct.unpack(">I", payload)[0])
                saw_bitfield = saw_bitfield or _has_all(bitfield, meta.num_pieces)
            elif mid == HAVE_ALL:
                bitfield[:] = b"\xff" * len(bitfield)
                saw_bitfield = True
            elif mid == HAVE_NONE:
                saw_bitfield = True
            elif mid == UNCHOKE:
                choked = False
            elif mid == CHOKE:
                choked = True
        res.unchoke_ms = int((time.monotonic() - t0) * 1000)
        if require_full and not _has_all(bitfield, meta.num_pieces):
            raise ProbeFailure("incomplete", "peer does not hold every piece")
        for i in chosen:
            if not bitfield[i // 8] & (0x80 >> (i % 8)):
                raise ProbeFailure("incomplete", f"peer lacks piece {i}")

        # Phase 2: download the chosen pieces within the deadline.
        bufs = {i: bytearray(meta.piece_size(i)) for i in chosen}
        todo = [(i, off, min(BLOCK, meta.piece_size(i) - off)) for i in chosen for off in range(0, meta.piece_size(i), BLOCK)]
        pending: set[tuple[int, int]] = set()
        got: set[tuple[int, int]] = set()
        queue = list(todo)
        t2 = time.monotonic()

        async def fill() -> None:
            while queue and len(pending) < MAX_IN_FLIGHT and not choked:
                i, off, ln = queue.pop(0)
                writer.write(_msg(REQUEST, struct.pack(">III", i, off, ln)))
                pending.add((i, off))
            await writer.drain()

        await fill()
        while len(got) < len(todo):
            left = deadline - (time.monotonic() - t2)
            if left <= 0:
                raise ProbeFailure("timeout", f"{len(got)}/{len(todo)} blocks in {deadline:.1f}s")
            try:
                mid, payload = await asyncio.wait_for(_read_msg(reader, max_len), left)
            except asyncio.TimeoutError:
                continue
            except asyncio.IncompleteReadError:
                raise ProbeFailure("protocol", "peer closed the connection during transfer")
            if mid == PIECE and len(payload) >= 8:
                i, off = struct.unpack(">II", payload[:8])
                block = payload[8:]
                if (i, off) in pending and i in bufs:
                    bufs[i][off:off + len(block)] = block
                    pending.discard((i, off))
                    got.add((i, off))
                    res.bytes_received += len(block)
            elif mid == CHOKE:
                choked = True
                # Requests are dropped on choke; queue them again.
                for i, off in sorted(pending):
                    queue.insert(0, (i, off, min(BLOCK, meta.piece_size(i) - off)))
                pending.clear()
            elif mid == UNCHOKE:
                choked = False
            elif mid == REJECT and len(payload) >= 12:
                i, off, ln = struct.unpack(">III", payload[:12])
                if (i, off) in pending:
                    pending.discard((i, off))
                    queue.append((i, off, ln))
            await fill()
        res.transfer_ms = int((time.monotonic() - t2) * 1000)

        for i in chosen:
            if hashlib.sha1(bytes(bufs[i])).digest() != meta.pieces[i]:
                raise ProbeFailure("hash_mismatch", f"piece {i}")
        res.ok = True
        res.reason = "ok"
    except ProbeFailure as f:
        res.reason = f.reason
        res.detail = f.detail
    except Exception as e:  # never let one peer crash a verifier
        res.reason = "error"
        res.detail = f"{type(e).__name__}: {e}"
    finally:
        if writer is not None:
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), 2)
            except Exception:
                pass
    return res


def parse_endpoint(ep: str) -> tuple[str, int]:
    ep = ep.strip()
    if ep.startswith("["):  # [ipv6]:port
        host, _, port = ep[1:].partition("]:")
    else:
        host, _, port = ep.rpartition(":")
    if not host or not port.isdigit():
        raise ValueError(f"bad endpoint {ep!r}, expected host:port")
    p = int(port)
    if not 0 < p < 65536:
        raise ValueError(f"bad port in {ep!r}")
    return host, p


# ---------------------------------------------------------------------------
# BitTorrent v2 block-level probe (BEP 52)
# ---------------------------------------------------------------------------

HASH_REQUEST, HASHES, HASH_REJECT = 21, 22, 23


def _v2_target(meta: Metainfo, f) -> tuple[int, bytes | None]:
    """Layer at which a block's proof is checked against trusted metainfo, and that layer's
    hashes for the file (None means compare with the file's root)."""
    import math
    nblocks = f.num_blocks
    if f.length > meta.piece_length:
        return int(math.log2(meta.piece_length // BLOCK)), meta.piece_layers.get(f.root)
    n = 1
    while n < nblocks:
        n *= 2
    return int(math.log2(n)), None


def choose_blocks(meta: Metainfo, n: int, rng: secrets.SystemRandom | None = None,
                  only_file: int | None = None) -> list[tuple[int, int]]:
    """n random (file index, block index) pairs, weighted by file size, without repeats.
    With only_file, every block comes from that file."""
    rng = rng or _rand
    weights = [f.num_blocks if only_file is None or i == only_file else 0 for i, f in enumerate(meta.v2_files)]
    total = sum(weights)
    n = max(1, min(n, total))
    chosen: set[tuple[int, int]] = set()
    while len(chosen) < n:
        x = rng.randrange(total)
        for fi, w in enumerate(weights):
            if x < w:
                chosen.add((fi, x))
                break
            x -= w
    return sorted(chosen)


async def probe_v2(
    host: str,
    port: int,
    meta: Metainfo,
    n_blocks: int = 64,
    blocks: list[tuple[int, int]] | None = None,
    connect_timeout: float = 10.0,
    unchoke_timeout: float = 15.0,
    base_deadline: float = 5.0,
    min_rate: float = 2_000_000.0,
    timing_rounds: int = 8,
    max_excess_ms: float | None = None,
    only_root: bytes | None = None,
    via_proxy: bool = False,
) -> ProbeResult:
    """Random 16 KiB blocks from across the whole model, each checked with a merkle proof the
    peer must supply (BEP 52 hash request) against the piece layer in the torrent.

    Compared with the v1 probe, this samples many scattered blocks for a fraction of the
    traffic (64 blocks = 1 MiB), so a peer that does not hold the data would have to fetch
    dozens of random byte ranges from elsewhere within the deadline.
    """
    if not meta.is_v2:
        raise ValueError("probe_v2 needs a v2 or hybrid torrent")
    # Anti-outsourcing timing: after the bulk transfer, ask for a few more random blocks one
    # at a time and time each one. A peer reading its own disk answers in about one network
    # round trip plus transfer time; a peer that has to fetch each block from somewhere else
    # adds that fetch on top. The timing blocks are proof-checked like the rest.
    endpoint = f"{host}:{port}"
    res = ProbeResult(ok=False, reason="", endpoint=endpoint, infohash=meta.infohash_hex, started_at=time.time())
    if via_proxy and net.enabled():
        # Through the mixnet every round trip carries deliberate random delay, so read latency says
        # nothing about the peer's disk: the data and proofs are still checked, the timing test is not run.
        timing_rounds, max_excess_ms = 0, None
        res.detail = "probed through the Nym mixnet; timing test not run"
    only_file = None
    if only_root is not None:  # per-file bounty: probe only that file, wherever it sits in this torrent
        from .torrent import find_file
        only_file = find_file(meta, only_root)
        if only_file is None:
            res.reason = "file_not_in_torrent"
            res.detail = f"torrent {meta.infohash_hex} does not contain file root {only_root.hex()}"
            return res
    picks = blocks if blocks is not None else choose_blocks(meta, n_blocks, only_file=only_file)
    timing_picks: list[tuple[int, int]] = []
    total_blocks = (meta.v2_files[only_file].num_blocks if only_file is not None
                    else sum(f.num_blocks for f in meta.v2_files))
    if timing_rounds > 0 and total_blocks > len(picks):
        taken = set(picks)
        while len(timing_picks) < min(timing_rounds, total_blocks - len(picks)):
            for c in choose_blocks(meta, 1, only_file=only_file):
                if c not in taken:
                    taken.add(c)
                    timing_picks.append(c)
    res.pieces = [fi * 10**9 + bi for fi, bi in picks]  # compact record of (file, block)
    sizes = [min(BLOCK, meta.v2_files[fi].length - bi * BLOCK) for fi, bi in picks]
    deadline = base_deadline + sum(sizes) / min_rate
    res.deadline_ms = int(deadline * 1000)
    writer = None
    t0 = time.monotonic()
    try:
        try:
            tc = time.monotonic()
            reader, writer = await net.open_tcp(host, port, connect_timeout, via_proxy=via_proxy)
            res.rtt_ms = round((time.monotonic() - tc) * 1000, 2)
            sock = writer.get_extra_info("socket")
            if sock is not None and sock.family in (socket.AF_INET, socket.AF_INET6):  # no Nagle / delayed ACK
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except (OSError, asyncio.TimeoutError) as e:
            raise ProbeFailure("connect", str(e) or type(e).__name__)
        reserved = bytearray(8)
        reserved[7] |= 0x10  # BEP 52: we speak v2
        writer.write(bytes([len(PSTR)]) + PSTR + bytes(reserved) + meta.infohash + random_peer_id())
        await writer.drain()
        try:
            hs = await asyncio.wait_for(reader.readexactly(68), connect_timeout)
        except (asyncio.IncompleteReadError, asyncio.TimeoutError, OSError) as e:
            raise ProbeFailure("handshake", type(e).__name__)
        if hs[0] != len(PSTR) or hs[1:20] != PSTR:
            raise ProbeFailure("handshake", "not a BitTorrent peer")
        # A hybrid torrent's peer may answer with the v1 infohash or the truncated v2 one.
        if hs[28:48] not in (meta.infohash, meta.infohash_v2[:20]):
            raise ProbeFailure("infohash", hs[28:48].hex())
        # libtorrent answers hash requests without always setting the v2 reserved bit, so we just ask.
        res.connect_ms = int((time.monotonic() - t0) * 1000)
        writer.write(_msg(INTERESTED))
        await writer.drain()

        max_len = 64 + max(BLOCK, (meta.num_pieces + 7) // 8, 32 * 600)
        bitfield = bytearray((meta.num_pieces + 7) // 8)
        saw_bitfield = False
        choked = True
        t1 = time.monotonic()
        while choked or not saw_bitfield:
            left = unchoke_timeout - (time.monotonic() - t1)
            if left <= 0:
                raise ProbeFailure("choked" if saw_bitfield else "incomplete", "no unchoke or no piece map in time")
            try:
                mid, payload = await asyncio.wait_for(_read_msg(reader, max_len), left)
            except asyncio.TimeoutError:
                continue
            except asyncio.IncompleteReadError:
                raise ProbeFailure("protocol", "peer closed the connection")
            if mid == BITFIELD:
                bitfield[:] = payload[: len(bitfield)].ljust(len(bitfield), b"\x00")
                saw_bitfield = True
            elif mid == HAVE_ALL:
                bitfield[:] = b"\xff" * len(bitfield)
                saw_bitfield = True
            elif mid == HAVE and len(payload) == 4:
                i = struct.unpack(">I", payload)[0]
                if 0 <= i < meta.num_pieces:
                    bitfield[i // 8] |= 0x80 >> (i % 8)
            elif mid == UNCHOKE:
                choked = False
            elif mid == CHOKE:
                choked = True
        res.unchoke_ms = int((time.monotonic() - t0) * 1000)
        if only_file is None:
            if not _has_all(bitfield, meta.num_pieces):
                raise ProbeFailure("incomplete", "peer does not hold every piece")
        else:  # it only has to hold the pieces of the protected file
            f = meta.v2_files[only_file]
            first, last = f.offset // meta.piece_length, (f.offset + f.length - 1) // meta.piece_length
            for i in range(first, last + 1):
                if not bitfield[i // 8] & (0x80 >> (i % 8)):
                    raise ProbeFailure("incomplete", f"peer lacks piece {i} of the protected file")

        # Build requests: one data request and (unless trivially small) one hash request per block.
        want_data: dict[tuple[int, int], tuple[int, int, int]] = {}
        want_hash: dict[tuple[bytes, int], tuple[int, int]] = {}
        targets = {}
        for (fi, bi), size in zip(picks, sizes):
            f = meta.v2_files[fi]
            off = f.offset + bi * BLOCK
            want_data[(off // meta.piece_length, off % meta.piece_length)] = (fi, bi, size)
            target, layer = _v2_target(meta, f)
            targets[(fi, bi)] = (target, layer)
            if target > 0:
                want_hash[(f.root, bi - bi % 2)] = (fi, target - 1)
        timing_data: dict[tuple[int, int], tuple[int, int, int]] = {}
        for fi, bi in timing_picks:
            f = meta.v2_files[fi]
            off = f.offset + bi * BLOCK
            timing_data[(off // meta.piece_length, off % meta.piece_length)] = (fi, bi, min(BLOCK, f.length - bi * BLOCK))
            target, layer = _v2_target(meta, f)
            targets[(fi, bi)] = (target, layer)
            if target > 0:
                want_hash[(f.root, bi - bi % 2)] = (fi, target - 1)
        data: dict[tuple[int, int], bytes] = {}
        proofs: dict[tuple[bytes, int], list[bytes]] = {}

        def build_outbox() -> list[bytes]:
            out = []
            for (piece, begin), (_fi, _bi, size) in want_data.items():
                if (piece, begin) not in data:
                    out.append(_msg(REQUEST, struct.pack(">III", piece, begin, size)))
            for (root, idx), (_fi, layers) in want_hash.items():
                if (root, idx) not in proofs:
                    out.append(_msg(HASH_REQUEST, root + struct.pack(">IIII", 0, idx, 2, layers)))
            return out

        state = {"outbox": build_outbox(), "sent": 0, "recv": 0}
        t2 = time.monotonic()

        async def pump():
            ob = state["outbox"]
            while state["sent"] < len(ob) and state["sent"] - state["recv"] < MAX_IN_FLIGHT * 2 and not choked:
                writer.write(ob[state["sent"]])
                state["sent"] += 1
            await writer.drain()

        await pump()
        while len(data) < len(want_data) or len(proofs) < len(want_hash):
            left = deadline - (time.monotonic() - t2)
            if left <= 0:
                if len(data) == len(want_data) and not proofs and want_hash:
                    raise ProbeFailure("no_v2", "peer serves data but answers no merkle proof requests")
                raise ProbeFailure("timeout", f"{len(data)}/{len(want_data)} blocks, {len(proofs)}/{len(want_hash)} proofs in {deadline:.1f}s")
            try:
                mid, payload = await asyncio.wait_for(_read_msg(reader, max_len), left)
            except asyncio.TimeoutError:
                continue
            except asyncio.IncompleteReadError:
                raise ProbeFailure("protocol", "peer closed the connection during transfer")
            if mid == PIECE and len(payload) >= 8:
                piece, begin = struct.unpack(">II", payload[:8])
                if (piece, begin) in want_data and (piece, begin) not in data:
                    data[(piece, begin)] = payload[8:]
                    res.bytes_received += len(payload) - 8
                    state["recv"] += 1
            elif mid == HASHES and len(payload) >= 48:
                root = payload[:32]
                _base, idx, length, _layers = struct.unpack(">IIII", payload[32:48])
                hs_ = payload[48:]
                if (root, idx) in want_hash and (root, idx) not in proofs:
                    proofs[(root, idx)] = [hs_[i:i + 32] for i in range(0, len(hs_), 32)]
                    state["recv"] += 1
            elif mid == HASH_REJECT:
                raise ProbeFailure("proof_rejected", "peer refused a merkle proof")
            elif mid == CHOKE:
                choked = True  # outstanding requests are dropped on choke; resend after unchoke
                state.update(outbox=build_outbox(), sent=0, recv=0)
            elif mid == UNCHOKE:
                choked = False
            await pump()
        res.transfer_ms = int((time.monotonic() - t2) * 1000)

        # Timing phase: one request at a time.
        rate = res.bytes_received / max(time.monotonic() - t2, 1e-3)
        sock = writer.get_extra_info("socket")

        def quickack() -> None:
            # Our delayed ACKs would hold back a peer that uses Nagle's algorithm (about 40 ms),
            # which looks like slow disk. Linux only; elsewhere this is a no-op.
            if sock is not None and hasattr(socket, "TCP_QUICKACK"):
                try:
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_QUICKACK, 1)
                except OSError:
                    pass

        for (piece, begin), (fi, bi, size) in timing_data.items():
            quickack()
            writer.write(_msg(REQUEST, struct.pack(">III", piece, begin, size)))
            await writer.drain()
            ts = time.monotonic()
            while (piece, begin) not in data:
                left = base_deadline - (time.monotonic() - ts)
                if left <= 0:
                    raise ProbeFailure("timeout", f"timing block {fi}:{bi} not served in {base_deadline:.0f}s")
                quickack()
                try:
                    mid, payload = await asyncio.wait_for(_read_msg(reader, max_len), left)
                except asyncio.TimeoutError:
                    continue
                except asyncio.IncompleteReadError:
                    raise ProbeFailure("protocol", "peer closed the connection during timing")
                if mid == PIECE and len(payload) >= 8 and struct.unpack(">II", payload[:8]) == (piece, begin):
                    data[(piece, begin)] = payload[8:]
                    res.bytes_received += len(payload) - 8
                elif mid == CHOKE:
                    raise ProbeFailure("choked", "peer choked during timing")
            res.timing_ms.append(round((time.monotonic() - ts) * 1000, 2))
        if res.timing_ms:
            # Transfer time of one block at the measured rate, but never assume a link slower than
            # the protocol minimum: a relay's slowness must not excuse itself as "slow uplink".
            tx_ms = BLOCK / max(rate, min_rate) * 1000
            excess = sorted(t - (res.rtt_ms or 0) - tx_ms for t in res.timing_ms)
            res.excess_ms = round(excess[len(excess) // 2], 2)

        # Verify each block: leaf hash, then fold the proof up to the trusted layer.
        for (piece, begin), (fi, bi, size) in {**want_data, **timing_data}.items():
            f = meta.v2_files[fi]
            block = data[(piece, begin)]
            if len(block) != size:
                raise ProbeFailure("hash_mismatch", f"{f.path} block {bi}: wrong length")
            leaf = hashlib.sha256(block).digest()
            target, layer = targets[(fi, bi)]
            if target == 0:
                if leaf != f.root:
                    raise ProbeFailure("hash_mismatch", f"{f.path} block {bi}")
                continue
            hl = proofs[(f.root, bi - bi % 2)]
            if len(hl) < 2 + (target - 1):
                raise ProbeFailure("bad_proof", f"{f.path} block {bi}: short proof")
            if hl[bi % 2] != leaf:
                raise ProbeFailure("hash_mismatch", f"{f.path} block {bi}")
            node = hashlib.sha256(hl[0] + hl[1]).digest()
            pos = bi // 2
            for uncle in hl[2:2 + target - 1]:
                node = hashlib.sha256(node + uncle if pos % 2 == 0 else uncle + node).digest()
                pos //= 2
            if layer is None:
                trusted = f.root
            else:
                trusted = layer[pos * 32:pos * 32 + 32]
            if node != trusted:
                raise ProbeFailure("bad_proof", f"{f.path} block {bi}: proof does not reach the trusted hash")
        if max_excess_ms is not None and res.excess_ms is not None and res.excess_ms > max_excess_ms:
            raise ProbeFailure("slow_random_access",
                               f"random reads take {res.excess_ms:.0f} ms beyond the network round trip (limit {max_excess_ms:.0f} ms)")
        res.ok = True
        res.reason = "ok"
    except ProbeFailure as f:
        res.reason = f.reason
        res.detail = f.detail
    except Exception as e:
        res.reason = "error"
        res.detail = f"{type(e).__name__}: {e}"
    finally:
        if writer is not None:
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), 2)
            except Exception:
                pass
    return res
