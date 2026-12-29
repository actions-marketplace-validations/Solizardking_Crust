"""Read a Solana transaction far enough to check it: legacy, version 0 and version 1 (SIMD-0385)."""
from dataclasses import dataclass
import struct

SYSTEM_PROGRAM = bytes(32)


class Unreadable(Exception):
    """Not a transaction of a format this module knows."""


@dataclass(frozen=True)
class Parsed:
    version: str
    message: bytes                          #: the bytes that were signed
    signatures: tuple[bytes, ...]
    signers: tuple[bytes, ...]              #: public keys, in the order of the signatures
    blockhash: bytes
    nonce: bool                             #: uses a durable nonce instead of a recent blockhash


class _Reader:
    def __init__(self, raw):
        self.raw, self.at = raw, 0

    def take(self, n):
        if self.at + n > len(self.raw):
            raise Unreadable("the transaction ends too early")
        self.at += n
        return self.raw[self.at - n:self.at]

    def byte(self):
        return self.take(1)[0]

    def length(self):
        """Solana's compact u16."""
        value = 0
        for shift in (0, 7, 14):
            b = self.byte()
            value |= (b & 127) << shift
            if not b & 128:
                if value > 65535 or (shift and not b):
                    break
                return value
        raise Unreadable("a wrong length")


def _is_nonce(keys, program, data):
    return program < len(keys) and keys[program] == SYSTEM_PROGRAM and data[:4] == b"\x04\0\0\0"


def parse(raw: bytes) -> Parsed:
    if not raw:
        raise Unreadable("no bytes")
    return _parse_v1(raw) if raw[0] == 129 else _parse_older(raw)


def _parse_older(raw):
    r = _Reader(raw)
    signatures = tuple(r.take(64) for _ in range(r.length()))
    start, version, needed = r.at, "legacy", r.byte()
    if needed & 128:
        if needed != 128:
            raise Unreadable(f"version {needed & 127}")
        version, needed = "0", r.byte()
    r.take(2)
    keys = [r.take(32) for _ in range(r.length())]
    blockhash, nonce = r.take(32), False
    for n in range(r.length()):
        program = r.byte()
        r.take(r.length())
        data = r.take(r.length())
        nonce |= n == 0 and _is_nonce(keys, program, data)
    if version == "0":
        for _ in range(r.length()):
            r.take(32)
            r.take(r.length())
            r.take(r.length())
    return _finish(raw[start:], signatures, needed, keys, r, version, blockhash, nonce)


def _parse_v1(raw):
    r = _Reader(raw)
    r.byte()
    needed = r.byte()
    r.take(2)
    mask = struct.unpack("<I", r.take(4))[0]
    blockhash = r.take(32)
    instructions, addresses = r.byte(), r.byte()
    keys = [r.take(32) for _ in range(addresses)]
    r.take(4 * mask.bit_count())
    heads, nonce = [struct.unpack("<BBH", r.take(4)) for _ in range(instructions)], False
    for n, (program, accounts, size) in enumerate(heads):
        r.take(accounts)
        data = r.take(size)
        nonce |= n == 0 and _is_nonce(keys, program, data)
    message = raw[:r.at]
    signatures = tuple(r.take(64) for _ in range(needed))
    return _finish(message, signatures, needed, keys, r, "1", blockhash, nonce)


def _finish(message, signatures, needed, keys, r, version, blockhash, nonce):
    if r.at != len(r.raw):
        raise Unreadable("bytes after the end")
    if not needed or len(signatures) != needed or needed > len(keys):
        raise Unreadable("another number of signatures than signers")
    return Parsed(version, message, signatures, tuple(keys[:needed]), blockhash, nonce)
