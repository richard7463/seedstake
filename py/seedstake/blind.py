"""Anonymous credit tokens: Chaum RSA blind signatures with a full-domain hash.

A user deposits USDT, then has the issuer sign token serials it cannot see:

    serial  = 32 random bytes, chosen by the user
    m       = FDH(serial, key id, domain, chain id)           # full-domain hash, reduced mod n
    blinded = m * r^e mod n          (r random)               # sent to the issuer
    s'      = blinded^d mod n                                 # issuer signs blind
    s       = s' * r^-1 mod n = m^d mod n                     # user unblinds: a valid signature on m

Spending a token means handing (serial, s) to an inference node, which checks s^e == m (mod n). The node later
redeems it on chain, where the vault runs the same check with the modexp precompile and marks the serial spent.
Because r is uniform, the blinded value is independent of m: the issuer cannot link a token it sees at
redemption to the signing request that produced it, even with unlimited computing power. A quantum computer
breaking RSA could forge new tokens (hence short-lived keys), but could not undo that unlinkability.

The FDH is eight SHA-256 blocks over (msg || counter) = 256 bytes, taken mod n. The vault computes it the same way.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass

E = 65537


def fdh(serial: bytes, key_id: int, domain: bytes, chain_id: int, n: int) -> int:
    """domain: the vault's 32-byte domain (set at deployment), so tokens cannot be replayed on another vault."""
    msg = b"seedstake.credit.v1" + serial + key_id.to_bytes(32, "big") + domain + chain_id.to_bytes(32, "big")
    h = b"".join(hashlib.sha256(msg + bytes([i])).digest() for i in range(8))
    return int.from_bytes(h, "big") % n


@dataclass
class IssuerKey:
    key_id: int
    n: int
    d: int

    @classmethod
    def generate(cls, key_id: int, bits: int = 2048) -> "IssuerKey":
        from cryptography.hazmat.primitives.asymmetric import rsa
        k = rsa.generate_private_key(public_exponent=E, key_size=bits)
        nums = k.private_numbers()
        return cls(key_id, nums.public_numbers.n, nums.d)

    @property
    def modulus(self) -> bytes:
        return self.n.to_bytes((self.n.bit_length() + 7) // 8, "big")

    def sign_blinded(self, blinded: int) -> int:
        if not 0 < blinded < self.n:
            raise ValueError("blinded value out of range")
        return pow(blinded, self.d, self.n)

    def to_json(self) -> dict:
        return {"key_id": self.key_id, "n": hex(self.n), "d": hex(self.d)}

    @classmethod
    def from_json(cls, j: dict) -> "IssuerKey":
        return cls(j["key_id"], int(j["n"], 16), int(j["d"], 16))


@dataclass
class Pending:
    serial: bytes
    r: int
    blinded: int


@dataclass
class Token:
    key_id: int
    serial: bytes
    sig: int

    def to_json(self) -> dict:
        return {"key_id": self.key_id, "serial": "0x" + self.serial.hex(), "sig": hex(self.sig)}

    @classmethod
    def from_json(cls, j: dict) -> "Token":
        return cls(j["key_id"], bytes.fromhex(j["serial"][2:]), int(j["sig"], 16))


def blind(key_id: int, n: int, domain: bytes, chain_id: int) -> Pending:
    serial = secrets.token_bytes(32)
    m = fdh(serial, key_id, domain, chain_id, n)
    while True:
        r = secrets.randbelow(n - 2) + 2
        try:
            pow(r, -1, n)
            break
        except ValueError:
            continue
    return Pending(serial, r, (m * pow(r, E, n)) % n)


def unblind(p: Pending, signed: int, key_id: int, n: int, domain: bytes, chain_id: int) -> Token:
    s = (signed * pow(p.r, -1, n)) % n
    if not verify(Token(key_id, p.serial, s), n, domain, chain_id):
        raise ValueError("issuer returned an invalid signature")
    return Token(key_id, p.serial, s)


def verify(t: Token, n: int, domain: bytes, chain_id: int) -> bool:
    return pow(t.sig, E, n) == fdh(t.serial, t.key_id, domain, chain_id, n)
