# SPDX-License-Identifier: Apache-2.0
"""Offline typed decoder for the fixed synthetic Crust piggy-bank account.

Layout (confirmed against examples/programs/piggy_bank.crust, the Python
SDK account decoder in sdk/python/crust_sdk/app.py, and the discriminator
rule in compiler/program.py at the pinned revisions in README.md):

    offset  size  field
    0       8     discriminator = sha256(b"account:Piggy")[:8]
    8       8     cap    (u64, little-endian)
    16      8     saved  (u64, little-endian)
    total   24 bytes, no padding, no trailing bytes

Local synthetic data only. No network, keys, signing or real funds.
Python standard library only.
"""
from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass

DISCRIMINATOR: bytes = hashlib.sha256(b"account:Piggy").digest()[:8]
ACCOUNT_SIZE = 24
U64_MAX = (1 << 64) - 1
_LAYOUT = struct.Struct("<8sQQ")


class PiggyDecodeError(ValueError):
    """Base class for every refusal this decoder makes."""


class WrongLength(PiggyDecodeError):
    """Input is not exactly ACCOUNT_SIZE bytes (truncated or extended)."""


class WrongDiscriminator(PiggyDecodeError):
    """First 8 bytes are not the Piggy account discriminator."""


class InvariantViolation(PiggyDecodeError):
    """Decoded fields break the program rule `always saved <= cap`."""


@dataclass(frozen=True)
class PiggyAccount:
    cap: int
    saved: int

    @property
    def remaining(self) -> int:
        return self.cap - self.saved

    @property
    def is_full(self) -> bool:
        return self.saved == self.cap

    def to_dict(self) -> dict:
        return {"cap": self.cap, "saved": self.saved}


def decode(data: bytes, *, check_invariant: bool = True) -> PiggyAccount:
    """Decode exactly 24 account bytes into a typed PiggyAccount.

    Refuses (never guesses) on: non-bytes input, any length other than 24,
    a wrong discriminator, and -- unless check_invariant=False -- fields
    violating saved <= cap. The existing SDK decoder returns the fields
    without the invariant check; check_invariant=False matches that
    behaviour field-for-field.
    """
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise PiggyDecodeError(f"expected bytes, got {type(data).__name__}")
    raw = bytes(data)
    if len(raw) != ACCOUNT_SIZE:
        raise WrongLength(f"a Piggy account is {ACCOUNT_SIZE} bytes, not {len(raw)}")
    tag, cap, saved = _LAYOUT.unpack(raw)
    if tag != DISCRIMINATOR:
        raise WrongDiscriminator(
            f"discriminator {tag.hex()} is not Piggy ({DISCRIMINATOR.hex()})"
        )
    if check_invariant and saved > cap:
        raise InvariantViolation(f"saved ({saved}) exceeds cap ({cap})")
    return PiggyAccount(cap=cap, saved=saved)


def decode_hex(text: str, *, check_invariant: bool = True) -> PiggyAccount:
    """Decode a hex string (optional 0x prefix, no whitespace tolerated)."""
    if not isinstance(text, str):
        raise PiggyDecodeError(f"expected hex str, got {type(text).__name__}")
    body = text[2:] if text.startswith(("0x", "0X")) else text
    if len(body) != ACCOUNT_SIZE * 2:
        raise WrongLength(
            f"a Piggy account is {ACCOUNT_SIZE * 2} hex chars, not {len(body)}"
        )
    try:
        raw = bytes.fromhex(body)
    except ValueError as err:
        raise PiggyDecodeError(f"invalid hex: {err}") from err
    if raw.hex() != body.lower():
        raise PiggyDecodeError("hex contains whitespace or separators")
    return decode(raw, check_invariant=check_invariant)


def encode(cap: int, saved: int) -> bytes:
    """Encode fields back to the 24 account bytes (fixture generation).

    Refuses bools, non-ints, out-of-u64-range values, and saved > cap, so
    every byte string this produces is a valid known-good fixture.
    """
    for name, value in (("cap", cap), ("saved", saved)):
        if type(value) is not int or not 0 <= value <= U64_MAX:
            raise PiggyDecodeError(f"{name} must be a u64, got {value!r}")
    if saved > cap:
        raise InvariantViolation(f"saved ({saved}) exceeds cap ({cap})")
    return _LAYOUT.pack(DISCRIMINATOR, cap, saved)
