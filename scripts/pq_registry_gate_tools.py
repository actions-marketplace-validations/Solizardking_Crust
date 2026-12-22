#!/usr/bin/env python3
"""Install the pinned tools for examples/pq-registry-gate/check.sh into ~/.cache/solana.

Linux x86-64. Each archive is checked against its SHA-256 before it is unpacked.
"""
import hashlib
import shutil
import subprocess
from pathlib import Path

CACHE = Path.home() / ".cache/solana"
TOOLS = (
    ("agave/releases/download/v4.4.2/solana-release-x86_64-unknown-linux-gnu.tar.bz2", "165d29fa81f8a0bce57c647124e38b3e0f1a03fedbb29c2d197df1a780467b1b", CACHE / "agave-4.4.2"),
    ("platform-tools/releases/download/v1.57/platform-tools-linux-x86_64.tar.bz2", "b0f7af104adf726fff2a6a09ea2eb2f2d2965c92295f4d7388c08d140e0c2b00", CACHE / "v1.57/platform-tools"),
)

for path, want, dest in TOOLS:
    if dest.exists():
        print(f"{dest} is already there")
        continue
    dest.parent.mkdir(parents=True, exist_ok=True)
    archive = dest.with_name(dest.name + ".tar.bz2")
    subprocess.run(["curl", "-sSfL", "--retry", "3", "-o", str(archive), f"https://github.com/anza-xyz/{path}"], check=True)
    digest = hashlib.sha256()
    with archive.open("rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    if digest.hexdigest() != want:
        raise SystemExit(f"{path} has SHA-256 {digest.hexdigest()}, expected {want}")
    part = dest.with_name(dest.name + ".part")
    shutil.rmtree(part, ignore_errors=True)
    part.mkdir()
    subprocess.run(["tar", "-xjf", str(archive), "-C", str(part)], check=True)
    part.rename(dest)
    archive.unlink()
    print(f"checked and unpacked {dest}")
