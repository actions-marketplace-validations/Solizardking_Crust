"""Canonical JSON and SHA-256 helpers. No third-party dependencies."""

import hashlib
import json


def canonical_bytes(obj) -> bytes:
    """Deterministic ASCII JSON: sorted keys, no insignificant whitespace."""
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("ascii")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def loads(text: str):
    return json.loads(text)
