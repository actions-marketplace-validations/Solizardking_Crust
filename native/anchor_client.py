"""Encode instructions the way an unchanged Anchor client does.

Tags come from ``sha256("global:<snake_name>")[:8]``. Argument values are
Borsh-encoded in IDL order. The encoder never reads a candidate program's
IDL, matching the independent Draft Compare rule: the client stays fixed
while the program image is replaced.
"""
from __future__ import annotations

import struct

from compiler.anchor_idl import AnchorIdlError, instruction_discriminator


def _instruction(abi: dict, name: str) -> dict:
    wanted = {name, name[:1].lower() + name[1:] if name else name}
    for ix in abi.get("instructions") or []:
        if ix.get("name") in wanted or ix.get("rustName") == name:
            return ix
        rust = ix.get("rustName")
        if rust and rust == name:
            return ix
    # camelCase vs snake_case
    from compiler.anchor_idl import anchor_snake
    snake = anchor_snake(name)
    for ix in abi.get("instructions") or []:
        if ix.get("rustName") == snake or ix.get("name") == snake:
            return ix
    raise AnchorIdlError(f"ABI has no instruction {name!r}")


def encode_borsh(type_name: str, value) -> bytes:
    if type_name in ("u8", "i8"):
        return struct.pack("<B" if type_name == "u8" else "<b", int(value))
    if type_name in ("u16", "i16"):
        return struct.pack("<H" if type_name == "u16" else "<h", int(value))
    if type_name in ("u32", "i32"):
        return struct.pack("<I" if type_name == "u32" else "<i", int(value))
    if type_name in ("u64", "i64"):
        n = int(value)
        if type_name == "u64" and not (0 <= n <= (1 << 64) - 1):
            raise AnchorIdlError(f"u64 value out of range: {value}")
        return struct.pack("<Q" if type_name == "u64" else "<q", n)
    if type_name == "bool":
        return b"\x01" if value else b"\x00"
    if type_name in ("pubkey", "publicKey"):
        raw = bytes(value)
        if len(raw) != 32:
            raise AnchorIdlError("pubkey must be 32 bytes")
        return raw
    raise AnchorIdlError(f"client encoder does not yet pack type {type_name}")


def encode_instruction(abi: dict, name: str, args: dict | None = None) -> bytes:
    """Return discriminator || borsh(args) for an unchanged Anchor client."""
    ix = _instruction(abi, name)
    args = args or {}
    rust = ix.get("rustName") or ix["name"]
    data = instruction_discriminator(rust)
    declared = bytes(ix["discriminator"]["bytes"])
    if data != declared:
        raise AnchorIdlError(
            f"ABI discriminator for {name} does not match sha256(global:{rust})")
    for field in ix.get("args") or []:
        if field["name"] not in args:
            raise AnchorIdlError(f"missing argument {field['name']} for {name}")
        if field.get("variable"):
            raise AnchorIdlError(
                f"variable-length argument {field['name']} is not supported by this encoder")
        data += encode_borsh(field["type"], args[field["name"]])
    return data


def decode_u64_words(data: bytes) -> tuple[int, ...]:
    if len(data) % 8:
        raise AnchorIdlError("data length is not a multiple of 8")
    return struct.unpack("<" + "Q" * (len(data) // 8), data)
