"""Create or verify the SHA-256 manifest for this deliverable directory."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "SHA256SUMS.txt"
EXCLUDED_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def files_to_hash() -> list[Path]:
    paths = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or path == MANIFEST:
            continue
        relative = path.relative_to(ROOT)
        if any(part in EXCLUDED_DIRS for part in relative.parts):
            continue
        if path.name.endswith((".pyc", ".pyo", ".tmp", ".lock")):
            continue
        paths.append(path)
    return sorted(paths, key=lambda item: item.relative_to(ROOT).as_posix().casefold())


def make_manifest() -> str:
    lines = [f"{sha256(path)}  {path.relative_to(ROOT).as_posix()}" for path in files_to_hash()]
    return "\n".join(lines) + "\n"


def check_manifest() -> int:
    if not MANIFEST.is_file():
        print("HASH MANIFEST MISSING", file=sys.stderr)
        return 2
    expected: dict[str, str] = {}
    for number, line in enumerate(MANIFEST.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            digest, relative = line.split("  ", 1)
        except ValueError:
            print(f"Malformed manifest entry on line {number}", file=sys.stderr)
            return 2
        if len(digest) != 64 or relative in expected:
            print(f"Invalid or duplicate manifest entry on line {number}", file=sys.stderr)
            return 2
        expected[relative] = digest

    actual_paths = {path.relative_to(ROOT).as_posix(): path for path in files_to_hash()}
    failures = []
    for relative in sorted(set(expected) | set(actual_paths)):
        if relative not in expected:
            failures.append(f"UNLISTED  {relative}")
        elif relative not in actual_paths:
            failures.append(f"MISSING   {relative}")
        else:
            current = sha256(actual_paths[relative])
            if current != expected[relative]:
                failures.append(f"MISMATCH  {relative}")
    if failures:
        print("SHA-256 MANIFEST CHECK FAILED")
        for failure in failures:
            print(f"- {failure}")
        return 1
    print(f"SHA-256 MANIFEST OK — {len(expected)} files checked")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="verify the existing manifest")
    args = parser.parse_args()
    if args.check:
        return check_manifest()
    content = make_manifest()
    MANIFEST.write_text(content, encoding="utf-8", newline="\n")
    print(f"Wrote {MANIFEST.name} for {len(files_to_hash())} deliverable files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
