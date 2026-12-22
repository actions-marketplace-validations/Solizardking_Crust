"""Reference semantics for the Schedule B curve fee kernel.

Matches lean.trading Curve v2 Schedule B:

    total    = floor(G * 100 / 10000)  # pragma: allowlist secret
    creator  = floor(G * 50 / 10000)  # pragma: allowlist secret
    protocol = total - creator

ABI (little-endian, Anchor discriminators):
  account data : 32 bytes [kind, total, creator, protocol]
  instruction  : 16 bytes [tag, gross]

No Solana, no network, no keys: integers only.
"""
from __future__ import annotations

import hashlib
import struct

from compiler.anchor_idl import account_discriminator, instruction_discriminator

MASK64 = (1 << 64) - 1
FEE_DENOM = 10_000
TOTAL_BPS = 100
CREATOR_BPS = 50

QUOTE_FEES = int.from_bytes(instruction_discriminator("quote_fees"), "little")
FEE_QUOTE_HEADER = int.from_bytes(account_discriminator("FeeQuote"), "little")

ERR_SHAPE = 1
ERR_UNKNOWN = 6000
ERR_ARITHMETIC = 6001

ACCOUNT_LEN = 32
IX_LEN = 16


class Reject(Exception):
    def __init__(self, code: int):
        super().__init__(f"Custom({code})")
        self.code = code


def _u64(value: int) -> int:
    if not isinstance(value, int) or not (0 <= value <= MASK64):
        raise ValueError(f"u64 out of range: {value}")
    return value


def fees(gross: int) -> tuple[int, int, int]:
    g = _u64(gross)
    total = (g * TOTAL_BPS) // FEE_DENOM
    creator = (g * CREATOR_BPS) // FEE_DENOM
    protocol = total - creator
    return total, creator, protocol


def pack_account(total: int = 0, creator: int = 0, protocol: int = 0,
                 header: int = FEE_QUOTE_HEADER) -> bytes:
    return struct.pack("<4Q", header, total, creator, protocol)


def pack_ix(gross: int, tag: int = QUOTE_FEES) -> bytes:
    return struct.pack("<2Q", tag, gross)


def unpack_account(data: bytes) -> tuple[int, int, int, int]:
    if len(data) != ACCOUNT_LEN:
        raise ValueError("FeeQuote account must be 32 bytes")
    return struct.unpack("<4Q", data)


def process(account: bytes, instruction: bytes) -> bytes:
    if len(account) != ACCOUNT_LEN or len(instruction) != IX_LEN:
        raise Reject(ERR_SHAPE)
    tag, gross = struct.unpack("<2Q", instruction)
    if tag != QUOTE_FEES:
        raise Reject(ERR_UNKNOWN)
    try:
        total, creator, protocol = fees(gross)
    except ValueError as exc:
        raise Reject(ERR_ARITHMETIC) from exc
    return pack_account(total, creator, protocol)


def schedule_b_idl() -> dict:
    """Anchor 0.30 IDL for the Schedule B fixture program."""
    def disc(raw: bytes) -> list[int]:
        return list(raw)

    return {
        "address": "11111111111111111111111111111111",
        "metadata": {
            "name": "schedule_b",
            "version": "0.1.0",
            "spec": "0.1.0",
            "description": (
                "Curve v2 Schedule B fee kernel: 100 bps total, 50 bps creator, "
                "protocol is the remainder."
            ),
        },
        "instructions": [
            {
                "name": "quote_fees",
                "docs": ["Write Schedule B fees for gross amount G."],
                "discriminator": disc(instruction_discriminator("quote_fees")),
                "accounts": [{"name": "quote", "writable": True}],
                "args": [{"name": "gross", "type": "u64"}],
            }
        ],
        "accounts": [
            {
                "name": "FeeQuote",
                "discriminator": disc(account_discriminator("FeeQuote")),
            }
        ],
        "types": [
            {
                "name": "FeeQuote",
                "type": {
                    "kind": "struct",
                    "fields": [
                        {"name": "total", "type": "u64"},
                        {"name": "creator", "type": "u64"},
                        {"name": "protocol", "type": "u64"},
                    ],
                },
            }
        ],
        "errors": [
            {"code": 6000, "name": "UnknownInstruction", "msg": "unknown instruction"},
            {"code": 6001, "name": "Arithmetic", "msg": "checked arithmetic failed"},
        ],
    }


def name_tags() -> dict:
    return {
        "quote_fees": QUOTE_FEES,
        "fee_quote_header": FEE_QUOTE_HEADER,
        "quote_fees_preimage": hashlib.sha256(b"global:quote_fees").digest()[:8].hex(),
    }
