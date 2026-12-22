// Browser side of Seedstake's sealing: ML-KEM-768 + HKDF-SHA256 + AES-256-GCM, byte-compatible with py/seedstake/pq.py.
// blob = KEM ciphertext (1088 B) || nonce (12 B) || AES-GCM(key, payload, aad = info), key = HKDF(ss, info = DOMAIN || info).
import { ml_kem768 } from "./vendor/noble-mlkem-0.2.1.js";

const DOMAIN = new TextEncoder().encode("seedstake/endpoint/v1");
const cat = (...a) => { const o = new Uint8Array(a.reduce((n, x) => n + x.length, 0)); let i = 0; for (const x of a) { o.set(x, i); i += x.length; } return o; };
export const hex = (u) => [...u].map((b) => b.toString(16).padStart(2, "0")).join("");
export const unhex = (h) => Uint8Array.from((h.replace(/^0x/, "").match(/../g) || []).map((x) => parseInt(x, 16)));

async function hkdfKey(secret, info) {
  const base = await crypto.subtle.importKey("raw", secret, "HKDF", false, ["deriveKey"]);
  return crypto.subtle.deriveKey({ name: "HKDF", hash: "SHA-256", salt: new Uint8Array(0), info: cat(DOMAIN, info) },
    base, { name: "AES-GCM", length: 256 }, false, ["encrypt"]);
}

export async function seal(ek, payload, info) {
  if (ek.length !== 1184) throw new Error("not an ML-KEM-768 encapsulation key");
  const { cipherText, sharedSecret } = ml_kem768.encapsulate(ek);
  const nonce = crypto.getRandomValues(new Uint8Array(12));
  const key = await hkdfKey(sharedSecret, info);
  const body = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv: nonce, additionalData: info }, key, payload));
  return cat(cipherText, nonce, body);
}

// the answer comes back under a one-time AES-256-GCM key chosen by the client
export async function openReply(replyKey, nonceHex, ctHex, aad) {
  const k = await crypto.subtle.importKey("raw", replyKey, "AES-GCM", false, ["decrypt"]);
  return new Uint8Array(await crypto.subtle.decrypt({ name: "AES-GCM", iv: unhex(nonceHex), additionalData: aad }, k, unhex(ctHex)));
}
