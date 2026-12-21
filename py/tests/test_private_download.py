"""Private download: a downloader fetches a model with every connection through the SOCKS5 proxy (Nym in
production; pproxy stands in here), fails closed when the proxy is down, and refuses to start without one."""

import os
import socket
import subprocess
import sys
import tempfile
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from seedstake import net  # noqa: E402
from seedstake.__main__ import main  # noqa: E402
from seedstake.chain import resolve_uri  # noqa: E402
from seedstake.seeder import Seeder  # noqa: E402
from test_probe_v2 import repo  # noqa: E402,F401


def _port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="module")
def seeding(repo):  # noqa: F811
    d, _, tpath, _ = repo
    s = Seeder(listen=f"127.0.0.1:{_port()}", public=False)
    s.add(tpath, d)
    assert s.wait_seeding(60)
    yield s
    s.close()


@pytest.fixture()
def logged_proxy(tmp_path):
    port = _port()
    log = tmp_path / "proxy.log"
    exe = os.path.join(os.path.dirname(sys.executable), "pproxy")
    exe = exe if os.path.exists(exe) else "pproxy"
    with open(log, "w") as f:
        proc = subprocess.Popen([exe, "-l", f"socks5://127.0.0.1:{port}", "-v"], stdout=f, stderr=subprocess.STDOUT)
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            break
        except OSError:
            time.sleep(0.05)
    yield f"socks5h://127.0.0.1:{port}", log
    proc.terminate()


def _same(out, files):
    root = os.path.join(out, "Demo-7B")
    return all(open(os.path.join(root, n), "rb").read() == b for n, b in files.items())


def test_download_goes_through_the_proxy(repo, seeding, logged_proxy):  # noqa: F811
    _, _, tpath, files = repo
    proxy, log = logged_proxy
    out = tempfile.mkdtemp(prefix="ss-get-")
    net.reset_ledger()
    main(["--nym", proxy, "get", tpath, "--dir", out, "--peer", f"127.0.0.1:{seeding.port}", "--timeout", "90"])
    assert _same(out, files)
    # the proxy carried the peer connection: the seeder was reached through it, not directly
    assert f"127.0.0.1:{seeding.port}" in log.read_text()
    s = net.summary()
    assert s["by_kind"]["peer"]["via_nym"] == 1 and s["direct"] == 0
    assert not net.tripwire_armed()
    net.configure(None)


def test_download_fails_closed_without_a_working_proxy(repo, seeding):  # noqa: F811
    _, _, tpath, _ = repo
    out = tempfile.mkdtemp(prefix="ss-get-")
    with pytest.raises(SystemExit, match="did not finish"):
        main(["--nym", f"socks5h://127.0.0.1:{_port()}", "get", tpath, "--dir", out,
              "--peer", f"127.0.0.1:{seeding.port}", "--timeout", "8"])
    # nothing arrived: the client did not fall back to connecting to the seeder directly
    root = os.path.join(out, "Demo-7B")
    got = sum(os.path.getsize(os.path.join(root, n)) for n in os.listdir(root)) if os.path.isdir(root) else 0
    assert got == 0 or not any(open(os.path.join(root, n), "rb").read(1) for n in os.listdir(root))
    net.configure(None)


def test_refuses_to_download_in_the_open_unless_asked(repo):  # noqa: F811
    _, _, tpath, _ = repo
    net.configure(None)
    with pytest.raises(SystemExit, match="needs --nym"):
        main(["get", tpath, "--dir", tempfile.mkdtemp()])


def test_greenfield_uris_resolve_to_a_storage_provider():
    assert resolve_uri("gnfd://seedstake/qwen.torrent").endswith("/seedstake/qwen.torrent")
    assert resolve_uri("gnfd://seedstake/qwen.torrent").startswith("https://")
    assert resolve_uri("https://example.org/x.torrent") == "https://example.org/x.torrent"


def test_sealed_seeder_actually_seeds(repo):  # noqa: F811
    """Regression: a sealed seeder (no trackers, not auto-managed) must not sit paused forever."""
    d, _, tpath, _ = repo
    s = Seeder(listen=f"127.0.0.1:{_port()}", public=False, announce=False)
    try:
        s.add(tpath, d)
        assert s.wait_seeding(60)
        assert s.handles[0].trackers() == []
    finally:
        s.close()
