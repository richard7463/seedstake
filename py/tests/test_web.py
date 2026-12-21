"""The browser code (web/torrent.js) must compute exactly what the Python code computes:
infohash, v2 file roots, whole-torrent and per-file commitments."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from seedstake import torrent

WEB = Path(__file__).resolve().parents[2] / "web"
NODE = shutil.which("node")


@pytest.mark.skipif(not NODE, reason="node not installed")
def test_js_matches_python():
    d = tempfile.mkdtemp()
    paths = []
    repo = os.path.join(d, "Repo")
    os.makedirs(os.path.join(repo, "sub"))
    open(os.path.join(repo, "a.safetensors"), "wb").write(os.urandom(700_000))
    open(os.path.join(repo, "sub", "tok.json"), "wb").write(os.urandom(40_000))
    open(os.path.join(repo, "c.txt"), "wb").write(b"x")
    for name, data in (("hybrid.torrent", torrent.create_hybrid(repo, 64 * 1024)),
                       ("v1.torrent", torrent.create(repo, 64 * 1024)),
                       ("single.torrent", torrent.create_hybrid(os.path.join(repo, "a.safetensors"), 64 * 1024))):
        p = os.path.join(d, name)
        open(p, "wb").write(data)
        paths.append(p)
    js = json.loads(subprocess.check_output([NODE, str(WEB / "tests" / "crosscheck.mjs"), *paths]))
    for p, r in zip(paths, js):
        m = torrent.load(p)
        assert r["infohash"] == m.infohash_hex
        assert r["isV2"] == m.is_v2
        assert r["totalLength"] == m.total_length
        if m.is_v2:
            root, depth, total = torrent.content_commitment(m)
            assert r["content"] == [root.hex(), depth, total]
            for jf, f in zip(r["files"], m.v2_files):
                assert (jf["path"], jf["length"], jf["root"]) == (f.path, f.length, f.root.hex())
                fr, fd, ft = torrent.file_commitment(f.root, f.length)
                assert jf["commitment"] == [fr.hex(), fd, ft]
    shutil.rmtree(d)
