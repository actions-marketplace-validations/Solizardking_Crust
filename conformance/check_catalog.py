"""Validate catalog structure only; never fetch or execute entries."""
import argparse
import json
import re
from pathlib import Path

HEX = re.compile(r"[0-9a-f]{40}")
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
PATH = re.compile(r"[A-Za-z0-9_./-]+")

def check(data):
    if not isinstance(data, dict) or data.get("schema") != "crust/conformance-catalog/v1":
        raise ValueError("unexpected schema")
    entries = data.get("entries")
    if not isinstance(entries, list) or not 1 <= len(entries) <= 1000:
        raise ValueError("invalid entries")
    seen = set()
    for row in entries:
        if not isinstance(row, dict):
            raise ValueError("invalid entry")
        for key in ("id", "category", "repository", "revision", "path", "blob_sha", "scope"):
            if not isinstance(row.get(key), str) or not row[key].strip() or len(row[key]) > 1000:
                raise ValueError("missing or invalid field: " + key)
        if not SLUG.fullmatch(row["id"]) or row["id"] in seen:
            raise ValueError("invalid or duplicate ID")
        seen.add(row["id"])
        if not REPO.fullmatch(row["repository"]) or any(x in (".", "..") for x in row["repository"].split("/")):
            raise ValueError("invalid repository")
        if not HEX.fullmatch(row["revision"]) or not HEX.fullmatch(row["blob_sha"]):
            raise ValueError("expected full commit and blob IDs")
        if not PATH.fullmatch(row["path"]) or any(p in ("", ".", "..") for p in row["path"].split("/")):
            raise ValueError("invalid relative path")
    return {"schema": "crust/catalog-check/v1", "entries": len(entries),
            "status": "metadata-valid", "remote_blobs_verified": False,
            "proofs_checked": False, "code_executed": False}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("catalog", type=Path)
    args = parser.parse_args()
    raw = args.catalog.read_bytes()
    if len(raw) > 2_000_000:
        raise ValueError("catalog too large")
    print(json.dumps(check(json.loads(raw)), sort_keys=True))

if __name__ == "__main__":
    main()
