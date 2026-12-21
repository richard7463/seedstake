"""Minimal bencode (BEP 3). Dict keys are bytes; strings decode to bytes."""

from __future__ import annotations


class BencodeError(ValueError):
    pass


def decode(data: bytes):
    value, end = _decode(data, 0)
    if end != len(data):
        raise BencodeError("trailing data")
    return value


def decode_prefix(data: bytes):
    """Decode one value and return (value, end_offset)."""
    return _decode(data, 0)


def _decode(data: bytes, i: int):
    if i >= len(data):
        raise BencodeError("unexpected end")
    c = data[i:i + 1]
    if c == b"i":
        end = data.index(b"e", i)
        raw = data[i + 1:end]
        if raw in (b"", b"-") or (raw.startswith(b"0") and raw != b"0") or raw.startswith(b"-0"):
            raise BencodeError("bad integer")
        return int(raw), end + 1
    if c == b"l":
        i += 1
        out = []
        while data[i:i + 1] != b"e":
            v, i = _decode(data, i)
            out.append(v)
        return out, i + 1
    if c == b"d":
        i += 1
        out = {}
        while data[i:i + 1] != b"e":
            k, i = _decode(data, i)
            if not isinstance(k, bytes):
                raise BencodeError("dict key must be a string")
            v, i = _decode(data, i)
            out[k] = v
        return out, i + 1
    if c.isdigit():
        colon = data.index(b":", i)
        n = int(data[i:colon])
        start = colon + 1
        if start + n > len(data):
            raise BencodeError("string past end")
        return data[start:start + n], start + n
    raise BencodeError(f"bad token at {i}")


def encode(value) -> bytes:
    if isinstance(value, bool):
        raise BencodeError("bool not allowed")
    if isinstance(value, int):
        return b"i%de" % value
    if isinstance(value, str):
        value = value.encode()
    if isinstance(value, (bytes, bytearray)):
        return b"%d:%s" % (len(value), bytes(value))
    if isinstance(value, list):
        return b"l" + b"".join(encode(v) for v in value) + b"e"
    if isinstance(value, dict):
        items = []
        for k in sorted(k.encode() if isinstance(k, str) else k for k in value):
            orig = k if k in value else k.decode()
            items.append(encode(k) + encode(value[orig]))
        return b"d" + b"".join(items) + b"e"
    raise BencodeError(f"cannot encode {type(value)}")
