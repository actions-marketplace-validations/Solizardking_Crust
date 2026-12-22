"""Canonical Solana program addresses, derived at compile time.

Same rule as ``Pubkey::find_program_address``: the first bump, counting down
from 255, whose SHA-256 digest is not an ed25519 point.
"""
import hashlib

P = 2**255 - 19
D = -121665 * pow(121666, P - 2, P) % P


def on_curve(raw: bytes) -> bool:
    """Whether 32 bytes decompress to an ed25519 point."""
    y = int.from_bytes(raw, "little") & ((1 << 255) - 1)
    u, v = (y * y - 1) % P, (D * y * y + 1) % P
    x2 = u * pow(v, P - 2, P) % P
    return x2 == 0 or pow(x2, (P - 1) // 2, P) == 1


def find_program_address(seeds, program_id: bytes) -> tuple[bytes, int]:
    if len(program_id) != 32 or len(seeds) > 15 or any(len(s) > 32 for s in seeds):
        raise ValueError("expected a 32-byte program id and at most 15 seeds of 32 bytes")
    for bump in range(255, -1, -1):
        digest = hashlib.sha256(b"".join(seeds) + bytes([bump]) + program_id
                                + b"ProgramDerivedAddress").digest()
        if not on_curve(digest):
            return digest, bump
    raise ValueError("no program address for these seeds")
