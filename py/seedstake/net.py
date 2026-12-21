"""Outbound network routing.

With a SOCKS5 proxy configured (``--nym socks5h://127.0.0.1:1080`` or the ``SEEDSTAKE_SOCKS`` environment
variable), every chain RPC call, .torrent download and tracker announce goes through it. Pointed at a Nym
SOCKS5 client, that traffic crosses the Nym mixnet, so the RPC provider, the web server holding a .torrent
and the tracker see a Nym exit gateway instead of the miner's or verifier's address.

Routing fails closed: when a proxy is set and cannot be reached, the request fails; nothing falls back to a
direct connection. UDP trackers are skipped in this mode because the mixnet's SOCKS5 path carries TCP only.

Every outbound connection is written to an in-memory ledger (kind, destination host, route) so a run can
show exactly what went through the mixnet and what did not. ``write_ledger`` saves it.

``arm_tripwire`` goes one step further: it patches the socket layer so that, while a proxy is set, any TCP
connect, UDP send or DNS lookup that is not addressed to the proxy is refused with ``BypassBlocked`` and
recorded in the ledger as ``blocked``. Code that must go direct on purpose (the verifier's timed probe)
does so inside ``allow_direct(reason)``, which is recorded as a declared exception. A library that quietly
opens its own connection therefore cannot leak around the mixnet.
"""

from __future__ import annotations

import contextlib
import contextvars
import ipaddress
import json
import os
import socket
import threading
import time
from urllib.parse import urlparse

_proxy: str | None = None
_lock = threading.Lock()
LEDGER: list[dict] = []


def configure(url: str | None) -> None:
    """Set (or clear) the SOCKS5 proxy for all later connections."""
    global _proxy
    if url:
        u = urlparse(url)
        if u.scheme not in ("socks5", "socks5h") or not u.hostname or not u.port:
            raise ValueError(f"expected socks5h://host:port, got {url!r}")
        try:
            import socks  # noqa: F401  (PySocks: requests needs it for socks URLs)
        except ImportError as e:  # pragma: no cover
            raise SystemExit("routing through Nym needs PySocks: pip install PySocks") from e
        # socks5h: names are resolved by the proxy, so DNS lookups do not leak either
        url = url.replace("socks5://", "socks5h://", 1)
    _proxy = url or None


def proxy() -> str | None:
    return _proxy


def enabled() -> bool:
    return _proxy is not None


def record(kind: str, target: str, route: str | None = None) -> None:
    with _lock:
        LEDGER.append({"t": round(time.time(), 3), "kind": kind, "to": target, "route": route or ("nym" if _proxy else "direct")})


def summary() -> dict:
    with _lock:
        rows = list(LEDGER)
    out: dict = {"total": len(rows), "via_nym": 0, "direct": 0, "exception": 0, "blocked": 0, "by_kind": {}}
    keys = {"nym": "via_nym", "direct-exception": "exception", "blocked": "blocked"}
    for r in rows:
        k = out["by_kind"].setdefault(r["kind"], {"via_nym": 0, "direct": 0, "exception": 0, "blocked": 0})
        key = keys.get(r["route"], "direct")
        k[key] += 1
        out[key] += 1
    return out


def write_ledger(path: str) -> dict:
    s = summary()
    with _lock:
        rows = list(LEDGER)
    with open(path, "w") as f:
        json.dump({"proxy": _proxy, "summary": s, "connections": rows}, f, indent=1)
    return s


def reset_ledger() -> None:
    with _lock:
        LEDGER.clear()


# ---------------------------------------------------------------------- tripwire

class BypassBlocked(ConnectionRefusedError):
    """A connection or DNS lookup tried to go around the configured proxy."""


_direct_reason: contextvars.ContextVar[str | None] = contextvars.ContextVar("seedstake_direct", default=None)
_orig = {}


def _proxy_addr() -> tuple[str, int] | None:
    if not _proxy:
        return None
    u = urlparse(_proxy)
    return u.hostname, u.port


def _is_literal(host) -> bool:
    try:
        ipaddress.ip_address(str(host).split("%")[0])
        return True
    except ValueError:
        return False


def _allowed(host, port) -> bool:
    if _direct_reason.get():
        return True
    pa = _proxy_addr()
    if pa is None:
        return True  # no proxy configured: nothing to enforce
    ph, pp = pa
    if port == pp and str(host) in {ph, "127.0.0.1", "::1", "localhost"} and (ph in {"127.0.0.1", "::1", "localhost"} or str(host) == ph):
        return True
    return False


def _guard_connect(orig):
    def connect(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and isinstance(address, tuple):
            host, port = address[0], address[1]
            if not _allowed(host, port):
                record("bypass", f"{host}:{port}", "blocked")
                raise BypassBlocked(f"direct connection to {host}:{port} blocked: routing is through {_proxy}")
        return orig(self, address)
    return connect


def _guard_sendto(orig):
    def sendto(self, data, *args):
        address = args[-1]
        if self.family in (socket.AF_INET, socket.AF_INET6) and isinstance(address, tuple) and not _allowed(address[0], address[1]):
            record("bypass", f"udp {address[0]}:{address[1]}", "blocked")
            raise BypassBlocked(f"UDP to {address[0]}:{address[1]} blocked: routing is through {_proxy}")
        return orig(self, data, *args)
    return sendto


def _guard_getaddrinfo(orig):
    def getaddrinfo(host, *args, **kwargs):
        name = host.decode() if isinstance(host, bytes) else host
        pa = _proxy_addr()
        if (pa and name not in (None, "", pa[0], "localhost") and not _is_literal(name) and not _direct_reason.get()):
            record("dns", str(name), "blocked")
            raise BypassBlocked(f"DNS lookup for {name} blocked: names are resolved by the proxy (socks5h)")
        return orig(host, *args, **kwargs)
    return getaddrinfo


def arm_tripwire() -> None:
    """Refuse every connection, UDP send and DNS lookup that is not addressed to the proxy (idempotent)."""
    if _orig:
        return
    _orig["connect"] = socket.socket.connect
    _orig["connect_ex"] = socket.socket.connect_ex
    _orig["sendto"] = socket.socket.sendto
    _orig["getaddrinfo"] = socket.getaddrinfo
    socket.socket.connect = _guard_connect(_orig["connect"])
    guarded = _guard_connect(_orig["connect_ex"])
    socket.socket.connect_ex = guarded
    socket.socket.sendto = _guard_sendto(_orig["sendto"])
    socket.getaddrinfo = _guard_getaddrinfo(_orig["getaddrinfo"])


def disarm_tripwire() -> None:
    if not _orig:
        return
    socket.socket.connect = _orig.pop("connect")
    socket.socket.connect_ex = _orig.pop("connect_ex")
    socket.socket.sendto = _orig.pop("sendto")
    socket.getaddrinfo = _orig.pop("getaddrinfo")


def tripwire_armed() -> bool:
    return bool(_orig)


@contextlib.contextmanager
def allow_direct(reason: str):
    """A declared clearnet exception (e.g. the verifier's timed probe). Recorded in the ledger."""
    tok = _direct_reason.set(reason)
    try:
        yield
    finally:
        _direct_reason.reset(tok)


# ---------------------------------------------------------------------- HTTP

def session():
    """A requests session that uses the proxy when one is set and ignores proxy environment variables."""
    import requests

    s = requests.Session()
    s.trust_env = False
    if _proxy:
        s.proxies.update({"http": _proxy, "https": _proxy})

    def hook(r, *args, **kwargs):
        record("rpc" if r.request.method == "POST" else "http", urlparse(r.url).netloc)

    s.hooks["response"].append(hook)
    return s


def http_get(url: str, timeout: float = 30, max_bytes: int = 64 * 1024 * 1024) -> bytes:
    s = session()
    with s.get(url, timeout=timeout, stream=True) as r:
        r.raise_for_status()
        data = r.raw.read(max_bytes + 1, decode_content=True)
    if len(data) > max_bytes:
        raise ValueError(f"{url}: response larger than {max_bytes} bytes")
    return data


# ---------------------------------------------------------------------- TCP

def _socks_socket(host: str, port: int, timeout: float) -> socket.socket:
    import socks

    u = urlparse(_proxy)
    s = socks.socksocket()
    s.set_proxy(socks.SOCKS5, u.hostname, u.port, rdns=True)
    s.settimeout(timeout)
    s.connect((host, port))
    s.settimeout(None)
    s.setblocking(False)
    return s


async def open_tcp(host: str, port: int, timeout: float, via_proxy: bool | None = None, kind: str = "peer"):
    """asyncio streams to host:port, through the proxy when via_proxy (default: whenever a proxy is set)."""
    import asyncio

    use = enabled() if via_proxy is None else (via_proxy and enabled())
    if use:
        loop = asyncio.get_running_loop()
        sock = await asyncio.wait_for(loop.run_in_executor(None, _socks_socket, host, port, timeout), timeout + 1)
        record(kind, f"{host}:{port}", "nym")
        return await asyncio.open_connection(sock=sock)
    # a deliberate clearnet exception (the timed probe): allowed past the tripwire and recorded as such
    with allow_direct(kind):
        r = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
    record(kind, f"{host}:{port}", "direct" if not enabled() else "direct-exception")
    return r


configure(os.environ.get("SEEDSTAKE_SOCKS"))
