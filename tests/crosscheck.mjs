// Print what web/torrent.js computes for each .torrent given on the command line, as JSON.
// py/tests/test_web.py compares it with the Python implementation.
import { readFileSync } from "node:fs";
import { parseTorrent, contentCommitment, fileCommitment, hex } from "../torrent.js";

const out = [];
for (const path of process.argv.slice(2)) {
  const t = await parseTorrent(new Uint8Array(readFileSync(path)));
  const r = { name: t.name, infohash: hex(t.infohash), isV2: t.isV2, totalLength: t.totalLength, files: [] };
  if (t.isV2) {
    const c = await contentCommitment(t);
    r.content = [hex(c.contentRoot), c.contentDepth, c.totalBlocks];
    for (const f of t.v2Files) {
      const fc = await fileCommitment(f.root, f.length);
      r.files.push({ path: f.path, length: f.length, root: hex(f.root), commitment: [hex(fc.contentRoot), fc.contentDepth, fc.totalBlocks] });
    }
  }
  out.push(r);
}
console.log(JSON.stringify(out));
