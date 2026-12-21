"""Post-quantum sealing of miner endpoints.

A sealed slot keeps only ``keccak256(abi.encode(endpoint, salt))`` on chain. Every epoch the miner encrypts
``(endpoint, salt)`` separately to each member of that epoch's committee:

    ML-KEM-768 (FIPS 203) encapsulation to the verifier's published key  -> 32-byte shared secret
    HKDF-SHA256(secret, info = chain | hub | bounty | slot | epoch | recipient) -> AES-256-GCM key
    blob = kem_ciphertext (1088 B) | nonce (12 B) | AES-GCM(payload, aad = info)

The context binding stops a blob from being replayed into another bounty, slot, epoch or recipient. The
verifier recomputes the commitment from what it decrypted, so a miner cannot show different committee
members different endpoints.

ML-KEM here is ``kyber-py``, a pure-Python implementation tested against the NIST vectors but not hardened
against side channels: good for a testnet, to be swapped for a constant-time library before mainnet.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from eth_abi import encode as abi_encode
from eth_utils import keccak, to_checksum_address
from kyber_py.ml_kem import ML_KEM_768

EK_LEN = 1184
CT_LEN = 1088
NONCE_LEN = 12
DOMAIN = b"seedstake/endpoint/v1"


@dataclass
class KemKeys:
    ek: bytes  # public encapsulation key, published on chain
    dk: bytes  # private decapsulation key, stays on the verifier's machine

    def save(self, path: str) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"alg": "ML-KEM-768", "ek": self.ek.hex(), "dk": self.dk.hex()}, f)

    @classmethod
    def load(cls, path: str) -> "KemKeys":
        with open(path) as f:
            j = json.load(f)
        return cls(bytes.fromhex(j["ek"]), bytes.fromhex(j["dk"]))

    @classmethod
    def load_or_create(cls, path: str) -> "KemKeys":
        if os.path.exists(path):
            return cls.load(path)
        ek, dk = ML_KEM_768.keygen()
        k = cls(ek, dk)
        k.save(path)
        return k


def endpoint_commit(endpoint: str, salt: bytes) -> bytes:
    """keccak256(abi.encode(string endpoint, bytes32 salt)), as stored by joinSealed."""
    return keccak(abi_encode(["string", "bytes32"], [endpoint, salt]))


def context(chain_id: int, hub: str, bounty: int, slot: int, epoch: int, recipient: str) -> bytes:
    return abi_encode(["uint256", "address", "uint256", "uint8", "uint64", "address"],
                      [chain_id, to_checksum_address(hub), bounty, slot, epoch, to_checksum_address(recipient)])


def _key(secret: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=DOMAIN + info).derive(secret)


def seal(ek: bytes, payload: bytes, info: bytes) -> bytes:
    if len(ek) != EK_LEN:
        raise ValueError("not an ML-KEM-768 encapsulation key")
    secret, ct = ML_KEM_768.encaps(ek)
    nonce = os.urandom(NONCE_LEN)
    return ct + nonce + AESGCM(_key(secret, info)).encrypt(nonce, payload, info)


def open_sealed(dk: bytes, blob: bytes, info: bytes) -> bytes:
    """Raises ValueError when the blob was not made for this key and context."""
    if len(blob) < CT_LEN + NONCE_LEN + 16:
        raise ValueError("blob too short")
    ct, nonce, body = blob[:CT_LEN], blob[CT_LEN:CT_LEN + NONCE_LEN], blob[CT_LEN + NONCE_LEN:]
    secret = ML_KEM_768.decaps(dk, ct)  # implicit rejection: a wrong key yields a random secret
    try:
        return AESGCM(_key(secret, info)).decrypt(nonce, body, info)
    except Exception as e:
        raise ValueError("cannot open: wrong key or context") from e


def payload(endpoint: str, salt: bytes) -> bytes:
    return json.dumps({"endpoint": endpoint, "salt": salt.hex()}, separators=(",", ":")).encode()


def parse_payload(data: bytes) -> tuple[str, bytes]:
    j = json.loads(data)
    return str(j["endpoint"]), bytes.fromhex(j["salt"])


def seal_for(recipients: list[tuple[str, bytes]], endpoint: str, salt: bytes, chain_id: int, hub: str,
             bounty: int, slot: int, epoch: int) -> tuple[list[str], list[bytes]]:
    """One blob per (address, encapsulation key)."""
    body = payload(endpoint, salt)
    to, blobs = [], []
    for addr, ek in recipients:
        to.append(to_checksum_address(addr))
        blobs.append(seal(ek, body, context(chain_id, hub, bounty, slot, epoch, addr)))
    return to, blobs


def open_endpoint(keys: KemKeys, blob: bytes, commit: bytes, chain_id: int, hub: str, bounty: int, slot: int,
                  epoch: int, me: str) -> str:
    """Decrypt a blob addressed to `me` and check it against the slot's on-chain commitment."""
    endpoint, salt = parse_payload(open_sealed(keys.dk, blob, context(chain_id, hub, bounty, slot, epoch, me)))
    if endpoint_commit(endpoint, salt) != commit:
        raise ValueError("endpoint does not match the on-chain commitment")
    return endpoint
