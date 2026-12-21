// Torrent parsing and Seedstake commitments in the browser (and Node 22+).
// Mirrors py/seedstake/torrent.py; tests/web_crosscheck checks both give identical results.

const BLOCK = 16384;
const ZERO32 = new Uint8Array(32);
const td = new TextDecoder();

// ---------------------------------------------------------------- bencode

function decodeAt(buf, i) {
  const c = buf[i];
  if (c === 0x69) { // i
    let j = i + 1;
    while (buf[j] !== 0x65) j++;
    return { v: BigInt(td.decode(buf.subarray(i + 1, j))), end: j + 1, start: i };
  }
  if (c === 0x6c) { // l
    const out = [];
    let j = i + 1;
    while (buf[j] !== 0x65) { const r = decodeAt(buf, j); out.push(r.v); j = r.end; }
    return { v: out, end: j + 1, start: i };
  }
  if (c === 0x64) { // d — keep key order and the raw span of each value
    const out = new Map();
    const spans = new Map();
    let j = i + 1;
    while (buf[j] !== 0x65) {
      const k = decodeAt(buf, j);
      const key = td.decode(k.v);
      const val = decodeAt(buf, k.end);
      out.set(key, val.v);
      spans.set(key, [val.start, val.end]);
      j = val.end;
    }
    out.spans = spans;
    return { v: out, end: j + 1, start: i };
  }
  if (c >= 0x30 && c <= 0x39) {
    let j = i;
    while (buf[j] !== 0x3a) j++;
    const n = Number(td.decode(buf.subarray(i, j)));
    if (j + 1 + n > buf.length) throw new Error("bencode: string past end");
    return { v: buf.subarray(j + 1, j + 1 + n), end: j + 1 + n, start: i };
  }
  throw new Error(`bencode: bad token at ${i}`);
}

export function bdecode(buf) {
  const r = decodeAt(buf, 0);
  if (r.end !== buf.length) throw new Error("bencode: trailing data");
  return r.v;
}

// ---------------------------------------------------------------- hashing

const subtle = globalThis.crypto.subtle;
export async function sha1(b) { return new Uint8Array(await subtle.digest("SHA-1", b)); }
export async function sha256(b) { return new Uint8Array(await subtle.digest("SHA-256", b)); }

export function hex(b) { return Array.from(b, (x) => x.toString(16).padStart(2, "0")).join(""); }
export function concat(...parts) {
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let o = 0;
  for (const p of parts) { out.set(p, o); o += p.length; }
  return out;
}
function u64be(n) {
  const b = new Uint8Array(8);
  new DataView(b.buffer).setBigUint64(0, BigInt(n));
  return b;
}

// ---------------------------------------------------------------- torrent

export async function parseTorrent(bytes) {
  const meta = bdecode(bytes);
  const info = meta.get("info");
  if (!info) throw new Error("not a torrent: no info dictionary");
  const [s, e] = meta.spans.get("info");
  const rawInfo = bytes.subarray(s, e);
  const isV2 = info.get("meta version") === 2n && info.has("file tree");
  const hasV1 = info.has("pieces");
  const name = td.decode(info.get("name"));
  const pieceLength = Number(info.get("piece length"));
  const out = {
    name, pieceLength, isV2, hasV1,
    infohash: hasV1 ? await sha1(rawInfo) : (await sha256(rawInfo)).subarray(0, 20),
    infohashV2: isV2 ? await sha256(rawInfo) : null,
    files: [],
    totalLength: 0,
  };
  if (info.has("files")) {
    for (const f of info.get("files")) {
      const p = f.get("path").map((x) => td.decode(x)).join("/");
      out.files.push({ path: p, length: Number(f.get("length")) });
      out.totalLength += Number(f.get("length"));
    }
  } else if (info.has("length")) {
    out.files.push({ path: name, length: Number(info.get("length")) });
    out.totalLength = Number(info.get("length"));
  }
  out.v2Files = [];
  if (isV2) {
    const walk = (node, prefix) => {
      for (const [k, v] of node) {
        if (k === "") {
          const len = Number(v.get("length"));
          if (len > 0) out.v2Files.push({ path: prefix.join("/"), length: len, root: v.get("pieces root") });
        } else walk(v, [...prefix, k]);
      }
    };
    walk(info.get("file tree"), []);
    if (!out.totalLength) out.totalLength = out.v2Files.reduce((n, f) => n + f.length, 0);
  }
  return out;
}

// ---------------------------------------------------------------- commitments

const nblocks = (len) => Math.ceil(len / BLOCK);

async function merkleRoot(leaves) {
  let n = 1;
  while (n < leaves.length) n *= 2;
  let layer = leaves.concat(Array(n - leaves.length).fill(ZERO32));
  const depth = Math.log2(n);
  while (layer.length > 1) {
    const up = [];
    for (let i = 0; i < layer.length; i += 2) up.push(await sha256(concat(layer[i], layer[i + 1])));
    layer = up;
  }
  return { root: layer[0], depth };
}

export async function contentLeaf(root, length, start) {
  return sha256(concat(root, u64be(length), u64be(start)));
}

/** Whole-torrent bounty: (contentRoot, contentDepth, totalBlocks), as recorded on chain. */
export async function contentCommitment(t) {
  if (!t.isV2) throw new Error("content commitments need a v2 or hybrid torrent");
  const leaves = [];
  let start = 0;
  for (const f of t.v2Files) {
    leaves.push(await contentLeaf(f.root, f.length, start));
    start += nblocks(f.length);
  }
  const { root, depth } = await merkleRoot(leaves);
  return { contentRoot: root, contentDepth: depth, totalBlocks: start };
}

/** Per-file bounty: the contract recomputes this from the root and length. */
export async function fileCommitment(root, length) {
  return { contentRoot: await contentLeaf(root, length, 0), contentDepth: 0, totalBlocks: nblocks(length) };
}

/** Arguments for SeedstakeHub.createBounty, as a tuple in struct order. */
export async function bountyArgs(t, { filePath, metaURI, replicas, epochs, epochLength, budget }) {
  const zero = "0x" + "00".repeat(32);
  if (filePath) {
    const f = t.v2Files.find((x) => x.path === filePath);
    if (!f) throw new Error(`${filePath} is not a file of this v2 torrent`);
    const c = await fileCommitment(f.root, f.length);
    return ["0x" + hex(f.root), metaURI, BigInt(f.length), replicas, epochs, epochLength, budget,
      "0x" + hex(c.contentRoot), c.contentDepth, BigInt(c.totalBlocks), true];
  }
  const ih32 = "0x" + hex(t.infohash) + "00".repeat(12);
  if (t.isV2) {
    const c = await contentCommitment(t);
    return [ih32, metaURI, BigInt(t.totalLength), replicas, epochs, epochLength, budget,
      "0x" + hex(c.contentRoot), c.contentDepth, BigInt(c.totalBlocks), false];
  }
  return [ih32, metaURI, BigInt(t.totalLength), replicas, epochs, epochLength, budget, zero, 0, 0n, false];
}
