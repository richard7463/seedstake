"""Peer discovery through trackers: HTTP (BEP 3, compact) and UDP (BEP 15)."""

from __future__ import annotations

import asyncio
import random
import socket
import struct
import urllib.parse
import urllib.request

from . import net

from . import bencode
from .peerwire import random_peer_id


class _Body:
    """Minimal file-like wrapper so the bencode reading below stays as it was."""

    def __init__(self, data: bytes):
        self._d = data

    def read(self, n: int = -1) -> bytes:
        return self._d if n < 0 else self._d[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _compact(peers: bytes) -> list[tuple[str, int]]:
    out = []
    for i in range(0, len(peers) - len(peers) % 6, 6):
        ip = socket.inet_ntoa(peers[i:i + 4])
        (port,) = struct.unpack(">H", peers[i + 4:i + 6])
        out.append((ip, port))
    return out


def announce_http(url: str, infohash: bytes, left: int = 0, timeout: float = 15) -> list[tuple[str, int]]:
    q = urllib.parse.urlencode({
        "info_hash": infohash, "peer_id": random_peer_id(), "port": 6881, "uploaded": 0,
        "downloaded": 0, "left": left, "compact": 1, "numwant": 200, "event": "started",
    })
    sep = "&" if "?" in url else "?"
    data = net.http_get(url + sep + q, timeout=timeout, max_bytes=4 * 1024 * 1024)
    with _Body(data) as r:
        resp = bencode.decode(r.read())
    if b"failure reason" in resp:
        raise RuntimeError(resp[b"failure reason"].decode("utf-8", "replace"))
    peers = resp.get(b"peers", b"")
    if isinstance(peers, bytes):
        return _compact(peers)
    return [(p[b"ip"].decode(), p[b"port"]) for p in peers]


class _UDP(asyncio.DatagramProtocol):
    def __init__(self):
        self.q: asyncio.Queue = asyncio.Queue()

    def datagram_received(self, data, addr):
        self.q.put_nowait(data)


async def announce_udp(url: str, infohash: bytes, timeout: float = 8) -> list[tuple[str, int]]:
    u = urllib.parse.urlparse(url)
    loop = asyncio.get_running_loop()
    transport, proto = await loop.create_datagram_endpoint(_UDP, remote_addr=(u.hostname, u.port or 80))
    try:
        tid = random.getrandbits(32)
        transport.sendto(struct.pack(">QII", 0x41727101980, 0, tid))
        data = await asyncio.wait_for(proto.q.get(), timeout)
        action, rtid, conn_id = struct.unpack(">IIQ", data[:16])
        if action != 0 or rtid != tid:
            raise RuntimeError("bad UDP connect response")
        tid = random.getrandbits(32)
        transport.sendto(struct.pack(">QII20s20sQQQIIIiH", conn_id, 1, tid, infohash, random_peer_id(),
                                     0, 0, 0, 2, 0, random.getrandbits(32), 200, 6881))
        data = await asyncio.wait_for(proto.q.get(), timeout)
        action, rtid = struct.unpack(">II", data[:8])
        if action == 3:
            raise RuntimeError(data[8:].decode("utf-8", "replace"))
        if action != 1 or rtid != tid:
            raise RuntimeError("bad UDP announce response")
        return _compact(data[20:])
    finally:
        transport.close()


async def discover(trackers: list[str], infohash: bytes) -> tuple[list[tuple[str, int]], list[str]]:
    """Ask every tracker; return unique peers and a list of tracker errors."""
    peers: set[tuple[str, int]] = set()
    errors: list[str] = []

    async def one(url):
        try:
            if url.startswith("udp://"):
                if net.enabled():  # the mixnet's SOCKS5 path is TCP only; never fall back to direct UDP
                    errors.append(f"{url}: skipped (UDP tracker, routing through Nym)")
                    return []
                net.record("tracker-udp", url)
                return await announce_udp(url, infohash)
            if url.startswith(("http://", "https://")):
                return await asyncio.to_thread(announce_http, url, infohash)
        except Exception as e:
            errors.append(f"{url}: {e}")
        return []

    for res in await asyncio.gather(*(one(t) for t in trackers)):
        peers.update(res)
    return sorted(peers), errors
