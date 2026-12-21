"""Byte-for-byte sBPF ELF packaging for download size only.

Gzip changes transport bytes. It does not change the restored ELF, runtime
CU, or compiler lowering. Restore requires the independently known raw
SHA-256 digest.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import re
import struct
import zlib
from pathlib import Path

PACK_SCHEMA = "crust/rootbit-pack/v1"
MAX_ELF = 16 * 1024 * 1024
MAX_GZIP = MAX_ELF + 32_768
HEX_SHA256 = re.compile(r"[0-9a-f]{64}", re.ASCII)
ELF_HEADER = struct.Struct("<16sHHIQQQIHHHHHH")


class RootbitPackError(ValueError):
    """The artifact cannot be packed or restored."""


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def dumps(obj: dict) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def elf_metadata(data: bytes) -> dict:
    if len(data) < ELF_HEADER.size or len(data) > MAX_ELF:
        raise RootbitPackError("ELF size is outside the supported range")
    (ident, kind, machine, version, entry, phoff, shoff, flags,
     ehsize, phentsize, phnum, shentsize, shnum, shstrndx) = ELF_HEADER.unpack_from(data)
    if (ident[:7] != b"\x7fELF\x02\x01\x01" or kind not in (2, 3)
            or machine not in (247, 0x107) or version != 1 or ehsize != ELF_HEADER.size):
        raise RootbitPackError("expected a little-endian 64-bit executable sBPF ELF")
    if ((phnum and (phentsize != 56 or phoff < ehsize or phoff + 56 * phnum > len(data)))
            or (shnum and (shentsize != 64 or shoff < ehsize or shoff + 64 * shnum > len(data)))
            or (shnum and shstrndx >= shnum)):
        raise RootbitPackError("ELF header table exceeds image bounds or is unsupported")
    return {
        "bytes": len(data),
        "sha256": digest(data),
        "elf_flags": flags,
        "elf_entry": entry,
        "machine": machine,
    }


def gzip_image(data: bytes) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, filename="", mode="wb", mtime=0, compresslevel=9) as fh:
        fh.write(data)
    return buf.getvalue()


def pack_artifact(data: bytes) -> tuple[bytes, dict]:
    metadata = elf_metadata(data)
    packed = gzip_image(data)
    restored = unpack_verified(packed, metadata["sha256"])
    if restored != data:
        raise RootbitPackError("gzip round trip failed")
    receipt = {
        "schema": PACK_SCHEMA,
        "kind": "download-compression",
        "raw_elf": metadata,
        "transport_gzip": {
            "bytes": len(packed),
            "sha256": digest(packed),
            "mtime": 0,
            "level": 9,
            "filename": None,
            "zlib_runtime": zlib.ZLIB_RUNTIME_VERSION,
        },
        "transport_bytes_saved": len(data) - len(packed),
        "restore_matches_raw_bytes": True,
        "deployable_elf_bytes_changed": False,
        "runtime_cu_measured": False,
        "runtime_cu_changed": False,
        "smaller_transport": "gzip" if len(packed) < len(data) else "raw",
        "notes": [
            "Gzip shrinks download/transport size only.",
            "Restore the raw ELF before execution; runtime CU is unchanged.",
            "Compiler lowering, not packaging, is what can change runtime CU.",
        ],
    }
    return packed, receipt


def unpack_verified(packed: bytes, expected_sha256: str) -> bytes:
    if not HEX_SHA256.fullmatch(expected_sha256):
        raise RootbitPackError("expected a lowercase 64-hex SHA-256 digest")
    if len(packed) > MAX_GZIP:
        raise RootbitPackError("gzip input is oversized")
    decoder = zlib.decompressobj(wbits=31)
    try:
        data = decoder.decompress(packed, MAX_ELF + 1)
    except zlib.error as exc:
        raise RootbitPackError(f"gzip restore failed: {exc}") from exc
    if len(data) > MAX_ELF or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
        raise RootbitPackError("expected one complete bounded gzip member")
    if digest(data) != expected_sha256:
        raise RootbitPackError("unpacked ELF digest does not match expected digest")
    elf_metadata(data)
    return data


def read_bounded(path: Path, limit: int) -> bytes:
    with path.open("rb") as fh:
        data = fh.read(limit + 1)
    if len(data) > limit:
        raise RootbitPackError(f"{path.name} exceeds {limit:,} bytes")
    return data
