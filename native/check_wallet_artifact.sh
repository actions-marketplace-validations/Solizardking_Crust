#!/usr/bin/env bash
set -euo pipefail
if [ "$#" -ne 1 ]; then echo "usage: $0 FINANCE_ELF" >&2; exit 2; fi
elf=$(realpath "$1")
here=$(cd "$(dirname "$0")" && pwd)
lean=${CRUST_LEAN:-lean}
"$lean" --version | grep -F 'version 4.36.0,' >/dev/null
python3 - "$elf" <<'PY'
import hashlib
import sys
from pathlib import Path
digest = hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest()
if digest != "ebf25f9bc57e8c9a041debb11b0ed428e2e4cecd97845fa6d37bd2cd8bde36b7":
    raise SystemExit("not the pinned finance ELF")
PY
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
(
 cd "$tmp"
 cp "$here/WalletArithmetic.lean" "$here/WalletArtifact.lean" .
 export LEAN_PATH="$tmp"
 "$lean" -o WalletArithmetic.olean WalletArithmetic.lean | tee arithmetic.log
 "$lean" --run WalletArtifact.lean "$elf" | tee artifact.log
 grep -Fx "'Crust.WalletArtifact.exact_slice' depends on axioms: [propext]" artifact.log >/dev/null
 grep -Fx "'Crust.WalletArtifact.cap_refines' depends on axioms: [propext]" artifact.log >/dev/null
 if grep -Eq 'sorryAx|declaration uses .sorry.' arithmetic.log artifact.log; then exit 1; fi
)
