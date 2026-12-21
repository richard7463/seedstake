"""BitTorrent v1 metainfo: parse, hash, and create (for tests and tooling)."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field

from . import bencode


BLOCK = 16 * 1024
ZERO32 = b"\x00" * 32


@dataclass
class V2File:
    path: str
    length: int
    root: bytes  # BEP 52 "pieces root": SHA-256 merkle root over 16 KiB blocks
    offset: int  # start of the file in the (piece-aligned) piece stream

    @property
    def num_blocks(self) -> int:
        return (self.length + BLOCK - 1) // BLOCK


@dataclass
class Metainfo:
    infohash: bytes  # 20-byte SHA-1 of the bencoded info dict
    name: str
    piece_length: int
    pieces: list[bytes]  # SHA-1 per piece
    total_length: int
    files: list[tuple[str, int]] = field(default_factory=list)
    announce: list[str] = field(default_factory=list)
    webseeds: list[str] = field(default_factory=list)
    v2_files: list[V2File] = field(default_factory=list)
    infohash_v2: bytes = b""  # SHA-256 of the info dict (v2 and hybrid torrents)
    piece_layers: dict[bytes, bytes] = field(default_factory=dict)

    @property
    def is_v2(self) -> bool:
        return bool(self.v2_files)

    @property
    def num_pieces(self) -> int:
        return len(self.pieces)

    def piece_size(self, index: int) -> int:
        if index < 0 or index >= self.num_pieces:
            raise IndexError(index)
        if index == self.num_pieces - 1:
            rem = self.total_length - self.piece_length * (self.num_pieces - 1)
            return rem
        return self.piece_length

    @property
    def infohash_hex(self) -> str:
        return self.infohash.hex()

    @property
    def infohash_bytes32(self) -> bytes:
        """Infohash left-aligned in 32 bytes, as stored on chain."""
        return self.infohash + b"\x00" * 12


def parse(data: bytes) -> Metainfo:
    meta = bencode.decode(data)
    info = meta[b"info"]
    if b"meta version" in info and info[b"meta version"] == 2 and b"pieces" not in info:
        raise ValueError("v2-only torrents are not supported in the v1 MVP")
    infohash = hashlib.sha1(bencode.encode(info)).digest()
    plen = info[b"piece length"]
    raw = info[b"pieces"]
    if len(raw) % 20:
        raise ValueError("pieces field length is not a multiple of 20")
    pieces = [raw[i:i + 20] for i in range(0, len(raw), 20)]
    name = info[b"name"].decode("utf-8", "replace")
    files: list[tuple[str, int]] = []
    if b"files" in info:
        # Padding files (BEP 47) are part of the piece stream, so they are kept.
        for f in info[b"files"]:
            files.append(("/".join(p.decode("utf-8", "replace") for p in f[b"path"]), f[b"length"]))
        total = sum(n for _, n in files)
    else:
        total = info[b"length"]
        files.append((name, total))
    expected = (total + plen - 1) // plen
    if expected != len(pieces):
        raise ValueError(f"piece count mismatch: {len(pieces)} hashes for {expected} pieces")
    announce = []
    if b"announce" in meta:
        announce.append(meta[b"announce"].decode())
    for tier in meta.get(b"announce-list", []):
        for url in tier:
            u = url.decode()
            if u not in announce:
                announce.append(u)
    v2_files: list[V2File] = []
    if info.get(b"meta version") == 2 and b"file tree" in info:
        offsets = _v1_offsets(info)
        for path, length, root in _walk_tree(info[b"file tree"], []):
            name_path = "/".join(path)
            v1_key = name_path if b"files" in info else None
            off = offsets.get(v1_key, 0) if v1_key is not None else 0
            v2_files.append(V2File(path=name_path, length=length, root=root, offset=off))
    piece_layers = meta.get(b"piece layers", {}) if v2_files else {}
    ws = meta.get(b"url-list", [])
    if isinstance(ws, bytes):
        ws = [ws]
    return Metainfo(
        infohash=infohash,
        name=name,
        piece_length=plen,
        pieces=pieces,
        total_length=total,
        files=files,
        announce=announce,
        webseeds=[w.decode() for w in ws],
        v2_files=v2_files,
        infohash_v2=hashlib.sha256(bencode.encode(info)).digest() if v2_files else b"",
        piece_layers=piece_layers,
    )


def _walk_tree(node: dict, prefix: list[str]):
    for k, v in node.items():
        if k == b"":
            if v.get(b"length", 0) > 0:
                yield prefix, v[b"length"], v[b"pieces root"]
            continue
        yield from _walk_tree(v, prefix + [k.decode("utf-8", "replace")])


def _v1_offsets(info: dict) -> dict[str, int]:
    """Offsets of each file in the v1 piece stream (pad files included, as hybrids require)."""
    out: dict[str, int] = {}
    pos = 0
    for f in info.get(b"files", []):
        out["/".join(p.decode("utf-8", "replace") for p in f[b"path"])] = pos
        pos += f[b"length"]
    return out


def sha256(b: bytes) -> bytes:
    return hashlib.sha256(b).digest()


def merkle_parent(left: bytes, right: bytes) -> bytes:
    return sha256(left + right)


def block_hashes(data: bytes) -> list[bytes]:
    """BEP 52 leaf layer for a file: SHA-256 of each 16 KiB block (last one as-is)."""
    return [sha256(data[i:i + BLOCK]) for i in range(0, len(data), BLOCK)]


def merkle_tree(leaves: list[bytes], min_leaves: int = 1) -> list[list[bytes]]:
    """All layers bottom-up, leaves padded with zero hashes to a power of two (>= min_leaves)."""
    n = 1
    while n < max(len(leaves), min_leaves):
        n *= 2
    layer = leaves + [ZERO32] * (n - len(leaves))
    layers = [layer]
    pad = ZERO32
    while len(layer) > 1:
        layer = [merkle_parent(layer[i], layer[i + 1]) for i in range(0, len(layer), 2)]
        layers.append(layer)
        pad = merkle_parent(pad, pad)
    return layers


def load(path: str) -> Metainfo:
    with open(path, "rb") as f:
        return parse(f.read())


def create(path: str, piece_length: int = 256 * 1024, announce: list[str] | None = None) -> bytes:
    """Create a single-file or multi-file v1 torrent for `path`. Returns .torrent bytes."""
    path = os.path.abspath(path)
    if os.path.isdir(path):
        entries = []
        for root, _, names in os.walk(path):
            for n in sorted(names):
                full = os.path.join(root, n)
                rel = os.path.relpath(full, path).split(os.sep)
                entries.append((rel, full))
        entries.sort()
        streams = [full for _, full in entries]
        info = {
            "name": os.path.basename(path),
            "files": [{"length": os.path.getsize(full), "path": rel} for rel, full in entries],
        }
    else:
        streams = [path]
        info = {"name": os.path.basename(path), "length": os.path.getsize(path)}
    hashes = []
    buf = b""
    for p in streams:
        with open(p, "rb") as f:
            while True:
                chunk = f.read(piece_length - len(buf))
                if not chunk:
                    break
                buf += chunk
                if len(buf) == piece_length:
                    hashes.append(hashlib.sha1(buf).digest())
                    buf = b""
    if buf:
        hashes.append(hashlib.sha1(buf).digest())
    info["piece length"] = piece_length
    info["pieces"] = b"".join(hashes)
    meta = {"info": info, "created by": "seedstake"}
    if announce:
        meta["announce"] = announce[0]
        meta["announce-list"] = [[a] for a in announce]
    return bencode.encode(meta)


def create_hybrid(path: str, piece_length: int = 1024 * 1024, announce: list[str] | None = None) -> bytes:
    """Create a hybrid v1+v2 torrent with libtorrent (BEP 52). Files are piece-aligned."""
    import libtorrent as lt  # optional dependency
    import warnings

    path = os.path.abspath(path)
    fs = lt.file_storage()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        lt.add_files(fs, path)
        ct = lt.create_torrent(fs, piece_length)
    for i, a in enumerate(announce or []):
        ct.add_tracker(a, i)
    lt.set_piece_hashes(ct, os.path.dirname(path))
    return lt.bencode(ct.generate())


# ---------------------------------------------------------------------------
# On-chain storage proofs: content commitment and block proofs (v2 torrents)
# ---------------------------------------------------------------------------

def _pow2(n: int) -> int:
    p = 1
    while p < n:
        p *= 2
    return p


def _zero_subtree(height: int) -> bytes:
    h = ZERO32
    for _ in range(height):
        h = merkle_parent(h, h)
    return h


def content_entries(meta: Metainfo) -> list[tuple[bytes, int, int]]:
    """(file root, file length, first global block) for every file, in torrent order."""
    out, start = [], 0
    for f in meta.v2_files:
        out.append((f.root, f.length, start))
        start += f.num_blocks
    return out


def content_leaf(root: bytes, length: int, start: int) -> bytes:
    # Matches sha256(abi.encodePacked(bytes32 root, uint64 length, uint64 start)).
    return sha256(root + length.to_bytes(8, "big") + start.to_bytes(8, "big"))


def content_commitment(meta: Metainfo) -> tuple[bytes, int, int]:
    """(contentRoot, contentDepth, totalBlocks) recorded on chain for a v2 bounty."""
    if not meta.is_v2:
        raise ValueError("content commitments need a v2 or hybrid torrent")
    entries = content_entries(meta)
    leaves = [content_leaf(*e) for e in entries]
    layers = merkle_tree(leaves)
    depth = len(layers) - 1
    total = sum(f.num_blocks for f in meta.v2_files)
    return layers[-1][0], depth, total


def content_path(meta: Metainfo, file_index: int) -> list[bytes]:
    layers = merkle_tree([content_leaf(*e) for e in content_entries(meta)])
    path, i = [], file_index
    for layer in layers[:-1]:
        path.append(layer[i ^ 1])
        i //= 2
    return path


def locate_block(meta: Metainfo, global_block: int) -> tuple[int, int]:
    for fi, (_root, _length, start) in enumerate(content_entries(meta)):
        if start <= global_block < start + meta.v2_files[fi].num_blocks:
            return fi, global_block - start
    raise IndexError(global_block)


def block_proof(meta: Metainfo, file_index: int, block_index: int, read) -> tuple[bytes, list[bytes]]:
    """Data of one 16 KiB block and its merkle path to the file root.

    `read(path, offset, length)` reads bytes from the miner's local copy. Only the piece that
    holds the block is read; the layers above come from the torrent's piece layers.
    """
    f = meta.v2_files[file_index]
    n = f.num_blocks
    per_piece = meta.piece_length // BLOCK
    if f.length <= meta.piece_length:
        blob = read(f.path, 0, f.length)
        leaves = block_hashes(blob)
        layers = merkle_tree(leaves)
        data = blob[block_index * BLOCK:(block_index + 1) * BLOCK]
        path, i = [], block_index
        for layer in layers[:-1]:
            path.append(layer[i ^ 1])
            i //= 2
        return data, path
    piece = block_index // per_piece
    p_off = piece * meta.piece_length
    blob = read(f.path, p_off, min(meta.piece_length, f.length - p_off))
    leaves = block_hashes(blob)
    sub = merkle_tree(leaves, min_leaves=per_piece)  # one piece: exactly per_piece leaves
    data = blob[(block_index - piece * per_piece) * BLOCK:][:BLOCK]
    path, i = [], block_index - piece * per_piece
    for layer in sub[:-1]:
        path.append(layer[i ^ 1])
        i //= 2
    raw = meta.piece_layers[f.root]
    plist = [raw[k:k + 32] for k in range(0, len(raw), 32)]
    if sub[-1][0] != plist[piece]:
        raise ValueError(f"local data for {f.path} piece {piece} does not match the torrent")
    height = per_piece.bit_length() - 1
    layer = plist + [_zero_subtree(height)] * (_pow2(n) // per_piece - len(plist))
    i = piece
    while len(layer) > 1:
        path.append(layer[i ^ 1])
        layer = [merkle_parent(layer[k], layer[k + 1]) for k in range(0, len(layer), 2)]
        i //= 2
    if layer[0] != f.root:
        raise ValueError("piece layers do not reach the file root")
    return data, path


def file_commitment(root: bytes, length: int) -> tuple[bytes, int, int]:
    """(contentRoot, contentDepth, totalBlocks) for a per-file bounty. The contract recomputes this."""
    return content_leaf(root, length, 0), 0, (length + BLOCK - 1) // BLOCK


def find_file(meta: Metainfo, root: bytes) -> int | None:
    for i, f in enumerate(meta.v2_files):
        if f.root == root:
            return i
    return None
