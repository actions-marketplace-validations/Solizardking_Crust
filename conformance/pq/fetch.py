"""Download the full pinned vector set and check every hash.

    python3 -m conformance.pq fetch            # download + verify full set
    python3 -m conformance.pq fetch --check-subset
                                               # also rebuild each subset from
                                               # the full file and compare it
                                               # byte-for-byte to the vendored one

Downloads only from the URLs pinned in vectors/MANIFEST.json. A file whose
SHA-256 differs from the pin is rejected and not written to the cache.
"""
from __future__ import annotations

import io
import ssl
import urllib.request
import zipfile
from pathlib import Path

from . import vectors as V


def _download(url: str) -> bytes:
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": "crust-pq-conformance/1"})
    with urllib.request.urlopen(req, timeout=120, context=ctx) as resp:
        return resp.read()


def fetch_one(item: dict, *, force: bool = False, log=print) -> Path:
    dest = V.full_path(item)
    want = V.upstream_file_sha256(item)
    if dest.exists() and not force and V.sha256_file(dest) == want:
        log(f"  cached   {item['id']}  {want}")
        return dest
    up = item["upstream"]
    last_err = None
    for url in [up["url"], *up.get("mirrors", [])]:
        try:
            blob = _download(url)
        except Exception as exc:  # network errors: try the next pinned mirror
            last_err = f"{url}: {exc}"
            continue
        got = V.sha256_bytes(blob)
        if got != up["sha256"]:
            last_err = f"{url}: sha256 {got} != pinned {up['sha256']}"
            continue
        if "archive_member" in up:
            with zipfile.ZipFile(io.BytesIO(blob)) as zf:
                blob = zf.read(up["archive_member"])
            got = V.sha256_bytes(blob)
            if got != up["member_sha256"]:
                last_err = f"{url}!{up['archive_member']}: sha256 {got} != pinned"
                continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(blob)
        log(f"  fetched  {item['id']}  {want}  <- {url}")
        return dest
    raise V.VectorError(f"{item['id']}: no pinned source verified ({last_err})")


def check_subset(item: dict) -> bool:
    """Rebuild the subset from the full file and compare its content hash.

    The content (decompressed) hash is compared rather than the .gz bytes,
    because gzip output can differ between zlib builds.
    """
    rebuilt = V.build_subset(item["id"], V.read_full_bytes(item))
    return V.sha256_bytes(V.decompress_subset(item, rebuilt)) == item["subset"]["content_sha256"]


def main(args) -> int:
    manifest = V.load_manifest()
    ok = True
    for item in manifest["vectors"]:
        if args.only and item["id"] not in args.only:
            continue
        try:
            fetch_one(item, force=args.force)
            if args.check_subset:
                same = check_subset(item)
                print(f"  subset   {item['id']}  {'matches rule' if same else 'MISMATCH'}")
                ok &= same
        except V.VectorError as exc:
            print(f"  FAILED   {exc}")
            ok = False
    return 0 if ok else 1
