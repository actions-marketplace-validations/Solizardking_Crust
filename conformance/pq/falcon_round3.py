"""Falcon-512 round-3 reference verifier (standard library only).

Written from the round-3 specification: section 3.11 for the encodings,
algorithm 3 for HashToPoint, algorithm 16 for Verify, algorithm 18 for
Decompress. It exists to check the published round-3 KATs. It is slow, not
constant time, and not for production.

It is a different scheme from ``fn-dsa`` 0.4.0, which Crust, PQai and Bunker
Mode call ``fn-dsa-draft-0.4.0``. The two share key and signature lengths,
so a length check cannot tell them apart. They differ in the byte order of
every packed field, in what the public key stores (``h`` here, its NTT there),
and in how the message is hashed (``nonce || M`` here; a digest that also covers
the key and a context there). Neither verifier may accept the other's keys.
"""
from __future__ import annotations

import hashlib

SCHEME = "falcon-round3"
Q, N, LOGN = 12289, 512, 9
BOUND = 34_034_726          # floor(beta^2) for n = 512
PK_LEN = 897
NONCE_LEN = 40
PK_HEADER = LOGN            # 0000nnnn
SIG_HEADER = 0x20 | LOGN    # NIST API esig: 0010nnnn


class FormatError(ValueError):
    """The bytes are not a Falcon-512 round-3 encoding."""


def decode_public_key(pk: bytes) -> list[int]:
    """The 512 coefficients of h: header 0x09, then 14-bit big-endian fields < q."""
    if len(pk) != PK_LEN or pk[0] != PK_HEADER:
        raise FormatError("not a Falcon-512 round-3 public key (length or header)")
    body = int.from_bytes(pk[1:], "big")
    h = [(body >> (14 * (N - 1 - i))) & 0x3FFF for i in range(N)]
    if max(h) >= Q:
        raise FormatError("a public key coefficient is not below q")
    return h


def decompress(data: bytes) -> list[int]:
    """s2: per coefficient, sign, 7 low bits, then the high part in unary, MSB first."""
    bits = "".join(f"{b:08b}" for b in data)
    out, at = [], 0
    for _ in range(N):
        if at + 9 > len(bits):
            raise FormatError("signature ends early")
        negative, low = bits[at] == "1", int(bits[at + 1:at + 8], 2)
        stop = bits.find("1", at + 8)
        if stop < 0:
            raise FormatError("signature ends early")
        value = low + 128 * (stop - at - 8)
        if value > 2047 or (negative and value == 0):
            raise FormatError("not the unique encoding of a coefficient")
        out.append(-value if negative else value)
        at = stop + 1
    if "1" in bits[at:] or len(bits) - at >= 8:
        raise FormatError("trailing data after s2")
    return out


def hash_to_point(nonce: bytes, message: bytes) -> list[int]:
    """SHAKE256(nonce || M), 16-bit big-endian words, keep those below 5q."""
    size, xof = 2 * 1024, hashlib.shake_256(nonce + message)
    while True:
        stream = xof.digest(size)
        words = (int.from_bytes(stream[i:i + 2], "big") for i in range(0, size, 2))
        out = [w % Q for w in words if w < 5 * Q][:N]
        if len(out) == N:
            return out
        size *= 2


def _multiply(a: list[int], b: list[int]) -> list[int]:
    """a * b in Z[x]/(x^512 + 1), exactly, by packing coefficients into integers."""
    width = 40  # each |sum| < 512 * 12289 * 12289 < 2^37
    pack = lambda v: int.from_bytes(b"".join(x.to_bytes(width // 8, "little") for x in v), "little")
    product = pack(a) * pack(b)
    mask = (1 << width) - 1
    raw = product.to_bytes(2 * N * width // 8, "little")
    step = width // 8
    full = [int.from_bytes(raw[i * step:(i + 1) * step], "little") & mask for i in range(2 * N)]
    return [(full[i] - full[i + N]) % Q for i in range(N)]


def verify(pk: bytes, message: bytes, nonce: bytes, esig: bytes) -> bool:
    """Whether ``esig`` (NIST API form, header 0x29) signs ``message``.

    Raises :class:`FormatError` when the key or signature is not in this format,
    so a caller can tell "another scheme's bytes" from "a bad signature".
    """
    h = decode_public_key(pk)
    if len(nonce) != NONCE_LEN or not esig or esig[0] != SIG_HEADER:
        raise FormatError("not a Falcon-512 round-3 signature (nonce length or header)")
    s2 = decompress(esig[1:])
    c = hash_to_point(nonce, message)
    product = _multiply([x % Q for x in s2], h)
    s1 = [(ci - pi) % Q for ci, pi in zip(c, product)]
    s1 = [x - Q if x > Q // 2 else x for x in s1]
    return sum(x * x for x in s1) + sum(x * x for x in s2) <= BOUND
