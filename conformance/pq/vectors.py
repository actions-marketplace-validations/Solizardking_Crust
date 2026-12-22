"""Pinned public test vectors: manifest, hash checks and the subset rule.

Every vector file the suite reads is named in ``vectors/MANIFEST.json`` with
the official URL it came from and the SHA-256 of both the upstream file and
the vendored subset. Nothing here generates vectors; the subset is a
deterministic selection of upstream test cases, byte-for-byte as published
(only whole test cases are dropped).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
VECTOR_DIR = HERE / "vectors"
MANIFEST_PATH = VECTOR_DIR / "MANIFEST.json"
SUBSET_DIR = VECTOR_DIR / "subset"
DEFAULT_CACHE = VECTOR_DIR / ".cache"

# Message (or mu) bytes above which a test case is only taken when nothing
# shorter covers the same selection key. Keeps the vendored subset small.
MESSAGE_CAP = 1024


class VectorError(Exception):
    """A vector file is missing or does not match its pinned hash."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest(path: Path = MANIFEST_PATH) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def cache_dir() -> Path:
    return Path(os.environ.get("CRUST_PQ_VECTOR_CACHE", DEFAULT_CACHE))


def entry(manifest: dict, vector_id: str) -> dict:
    for item in manifest["vectors"]:
        if item["id"] == vector_id:
            return item
    raise KeyError(vector_id)


# ------------------------------------------------------------------ reading

def read_subset_bytes(item: dict) -> bytes:
    """Return the vendored subset (decompressed), after checking its hash."""
    path = VECTOR_DIR / item["subset"]["file"]
    if not path.exists():
        raise VectorError(f"vendored subset missing: {path}")
    raw = path.read_bytes()
    got = sha256_bytes(raw)
    if got != item["subset"]["sha256"]:
        raise VectorError(f"{path.name}: sha256 {got} != pinned {item['subset']['sha256']}")
    return decompress_subset(item, raw)


def decompress_subset(item: dict, raw: bytes) -> bytes:
    return gzip.decompress(raw) if item["subset"]["file"].endswith(".gz") else raw


def full_path(item: dict) -> Path:
    return cache_dir() / item["id"] / item["upstream"]["file_name"]


def read_full_bytes(item: dict) -> bytes:
    """Return the full upstream file from the local cache, hash-checked."""
    path = full_path(item)
    if not path.exists():
        raise VectorError(
            f"full vector file not cached: {path} (run python3 -m conformance.pq fetch)")
    raw = path.read_bytes()
    got = sha256_bytes(raw)
    want = upstream_file_sha256(item)
    if got != want:
        raise VectorError(f"{path}: sha256 {got} != pinned {want}")
    return raw


def upstream_file_sha256(item: dict) -> str:
    """Hash of the vector file itself (the archive member for zipped KATs)."""
    up = item["upstream"]
    return up.get("member_sha256", up["sha256"])


def load(item: dict, full: bool = False):
    """Parsed vectors for one manifest entry: ACVP JSON dict or KAT list."""
    raw = read_full_bytes(item) if full else read_subset_bytes(item)
    if item["format"] == "acvp-internal-projection-json":
        return json.loads(raw)
    if item["format"] == "nist-pqc-kat-rsp":
        return parse_kat_rsp(raw.decode("ascii"))
    raise VectorError(f"unknown format {item['format']}")


# ------------------------------------------------------------------ KAT .rsp

def parse_kat_rsp(text: str) -> list[dict]:
    """Parse a NIST PQC ``.rsp`` file into a list of ``{field: value}``."""
    out, cur = [], None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if key == "count":
            cur = {"count": int(value)}
            out.append(cur)
        elif cur is not None:
            cur[key] = int(value) if key in ("mlen", "smlen") else value
    return out


def split_falcon_sm(sm: bytes, mlen: int) -> dict:
    """Split a Falcon round-3 signed message (NIST API) into its parts.

    Layout (Falcon round-3 reference ``crypto_sign``):
    ``sig_len (2 bytes, big-endian) || nonce (40) || message || esig`` where
    ``esig`` starts with header byte ``0x20 + logn`` and holds the compressed
    ``s2``.
    """
    sig_len = int.from_bytes(sm[:2], "big")
    nonce = sm[2:42]
    msg = sm[42:42 + mlen]
    esig = sm[42 + mlen:]
    if len(esig) != sig_len:
        raise VectorError(f"sm length mismatch: esig {len(esig)} != declared {sig_len}")
    return {"nonce": nonce, "msg": msg, "esig": esig}


# ------------------------------------------------------------------ subset rule

def _msg_len(test: dict) -> int:
    return len(test.get("message", test.get("mu", ""))) // 2


def _first_n(tests: list, n: int) -> list:
    short = [t for t in tests if _msg_len(t) <= MESSAGE_CAP]
    picked = short[:n]
    if len(picked) < n:
        rest = sorted((t for t in tests if t not in picked), key=_msg_len)
        picked += rest[: n - len(picked)]
    return sorted(picked, key=lambda t: int(t["tcId"]))


def _first_per_key(tests: list, key) -> list:
    picked = {}
    for t in tests:  # upstream tcId order
        k = key(t)
        cur = picked.get(k)
        if cur is None:
            picked[k] = t
        elif _msg_len(cur) > MESSAGE_CAP and _msg_len(t) < _msg_len(cur):
            picked[k] = t
    return sorted(picked.values(), key=lambda t: int(t["tcId"]))


def _verdict_reason(t):
    return (str(t.get("testPassed")), t.get("reason", ""))


def _verdict(t):
    return str(t.get("testPassed"))


SUBSET_RULES = {
    # vector id: (per-group selector, drop preHash groups, human description)
    "ML-DSA-keyGen-FIPS204": (
        lambda g: _first_n(g["tests"], 4), False,
        "every test group; first 4 test cases per group in tcId order"),
    "ML-DSA-sigGen-FIPS204": (
        lambda g: _first_n(g["tests"], 2), False,
        "every test group; first 2 test cases per group in tcId order whose "
        f"message/mu is <= {MESSAGE_CAP} bytes (shortest others fill in if fewer)"),
    "ML-DSA-sigVer-FIPS204": (
        lambda g: _first_per_key(g["tests"], _verdict_reason), False,
        "every test group; for each distinct (testPassed, reason) the first test "
        f"case in tcId order, swapped for a later one only if the first has a "
        f"message over {MESSAGE_CAP} bytes and the later one is shorter"),
    "SLH-DSA-keyGen-FIPS205": (
        lambda g: _first_n(g["tests"], 4), False,
        "every test group; first 4 test cases per group in tcId order"),
    "SLH-DSA-sigGen-FIPS205": (
        lambda g: _first_n(g["tests"], 1), True,
        "every non-preHash test group; first test case per group in tcId order "
        f"whose message is <= {MESSAGE_CAP} bytes"),
    "SLH-DSA-sigVer-FIPS205": (
        lambda g: _first_per_key(g["tests"], _verdict), True,
        "every non-preHash test group; first passing and first failing test "
        f"case in tcId order (same {MESSAGE_CAP}-byte message preference)"),
}

FALCON_KAT_SUBSET_COUNT = 10


def build_subset(vector_id: str, raw: bytes) -> bytes:
    """Apply the documented selection rule to a full upstream file."""
    if vector_id in SUBSET_RULES:
        select, drop_prehash, _ = SUBSET_RULES[vector_id]
        doc = json.loads(raw)
        groups = []
        for g in doc["testGroups"]:
            if drop_prehash and g.get("preHash") == "preHash":
                continue
            g = dict(g)
            g["tests"] = select(g)
            groups.append(g)
        doc["testGroups"] = groups
        body = json.dumps(doc, separators=(",", ":")).encode()
        return gzip.compress(body, compresslevel=9, mtime=0)
    if vector_id.startswith("falcon"):
        # Keep the header comment and the first N records verbatim.
        text = raw.decode("ascii")
        blocks = text.replace("\r\n", "\n").split("\n\n")
        head = [b for b in blocks if b.strip().startswith("#")]
        records = [b for b in blocks if b.strip().startswith("count")]
        keep = head + records[:FALCON_KAT_SUBSET_COUNT]
        return ("\n\n".join(b.strip("\n") for b in keep) + "\n").encode("ascii")
    raise KeyError(vector_id)


def subset_rule_text(vector_id: str) -> str:
    if vector_id in SUBSET_RULES:
        return SUBSET_RULES[vector_id][2]
    return f"header plus the first {FALCON_KAT_SUBSET_COUNT} KAT records (count = 0..{FALCON_KAT_SUBSET_COUNT - 1}), verbatim"
