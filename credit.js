// Anonymous credit tokens in the browser: Chaum RSA blind signatures, byte-compatible with py/seedstake/blind.py.
//   m = FDH(serial, keyId, domain, chainId) mod n   (8 SHA-256 blocks over msg || counter)
//   blinded = m * r^e mod n  ->  issuer signs blind  ->  s = s' * r^-1 mod n  (a signature on m the issuer never saw)
import { sha256 } from "./vendor/noble-mlkem-0.2.1.js";

const E = 65537n;
const te = new TextEncoder();
const cat = (...a) => { const o = new Uint8Array(a.reduce((n, x) => n + x.length, 0)); let i = 0; for (const x of a) { o.set(x, i); i += x.length; } return o; };
const be32 = (v) => { const o = new Uint8Array(32); let x = BigInt(v); for (let i = 31; i >= 0; i--) { o[i] = Number(x & 255n); x >>= 8n; } return o; };
const toBig = (u) => u.reduce((a, b) => (a << 8n) | BigInt(b), 0n);
const hexToBytes = (h) => Uint8Array.from((h.replace(/^0x/, "").match(/../g) || []).map((x) => parseInt(x, 16)));
const bytesToHex = (u) => [...u].map((b) => b.toString(16).padStart(2, "0")).join("");

export function modpow(b, e, m) { let r = 1n; b %= m; while (e > 0n) { if (e & 1n) r = (r * b) % m; b = (b * b) % m; e >>= 1n; } return r; }
export function modinv(a, m) {
  let [r0, r1, s0, s1] = [a % m, m, 1n, 0n];
  while (r1 !== 0n) { const q = r0 / r1; [r0, r1] = [r1, r0 - q * r1]; [s0, s1] = [s1, s0 - q * s1]; }
  if (r0 !== 1n) throw new Error("not invertible");
  return ((s0 % m) + m) % m;
}
function randBelow(n) {
  const len = Math.ceil(n.toString(16).length / 2) + 16;
  return toBig(crypto.getRandomValues(new Uint8Array(len))) % n;
}

export function fdh(serial, keyId, domainHex, chainId, n) {
  const msg = cat(te.encode("seedstake.credit.v1"), serial, be32(keyId), hexToBytes(domainHex), be32(chainId));
  const h = cat(...Array.from({ length: 8 }, (_, i) => sha256(cat(msg, new Uint8Array([i])))));
  return toBig(h) % n;
}

export function blind(keyId, n, domainHex, chainId) {
  const serial = crypto.getRandomValues(new Uint8Array(32));
  const m = fdh(serial, keyId, domainHex, chainId, n);
  let r;
  for (;;) { r = randBelow(n - 2n) + 2n; try { modinv(r, n); break; } catch {} }
  return { serial, r, blinded: (m * modpow(r, E, n)) % n };
}

export function unblind(p, signed, keyId, n, domainHex, chainId) {
  const s = (signed * modinv(p.r, n)) % n;
  if (modpow(s, E, n) !== fdh(p.serial, keyId, domainHex, chainId, n)) throw new Error("the issuer returned an invalid signature");
  return { key_id: keyId, serial: "0x" + bytesToHex(p.serial), sig: "0x" + s.toString(16) };
}

// proof of work for the anonymous trial: sha256(challenge || nonce8) with `bits` leading zero bits
export async function solvePow(challengeHex, bits, onProgress) {
  const ch = hexToBytes(challengeHex);
  const buf = new Uint8Array(ch.length + 8);
  buf.set(ch);
  const full = bits >> 3, rem = bits & 7;
  for (let i = 0; ; i++) {
    let x = i;
    for (let k = 7; k >= 0; k--) { buf[ch.length + k] = x & 255; x = Math.floor(x / 256); }
    const h = sha256(buf);
    let ok = true;
    for (let j = 0; j < full; j++) if (h[j] !== 0) { ok = false; break; }
    if (ok && rem && h[full] >> (8 - rem) !== 0) ok = false;
    if (ok) return bytesToHex(buf.slice(ch.length));
    if ((i & 16383) === 0) { onProgress && onProgress(i); await new Promise((r) => setTimeout(r, 0)); }
  }
}
export { hexToBytes, bytesToHex };
