# SPDX-License-Identifier: Apache-2.0
"""Verify SHA256SUMS after stripping commit-scan allowlist markers."""
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import allowlist

failed = 0
for raw in (HERE / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
    line = allowlist.strip_allowlist(raw).strip()
    if not line:
        continue
    digest, name = line.split(None, 1)
    path = HERE / name[2:] if name.startswith("./") else HERE / name
    actual = sha256(path.read_bytes()).hexdigest()
    if actual != digest:
        print("FAIL", name)
        failed += 1
    else:
        print("OK", name)
raise SystemExit(1 if failed else 0)
