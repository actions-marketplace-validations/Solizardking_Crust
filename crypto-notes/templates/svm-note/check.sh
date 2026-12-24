#!/usr/bin/env bash
# Check this note: Crust source check, Lean proof of each spec, receipt re-verify, hygiene scan.
# Needs Python 3.10+, Lean 4.36.0 on PATH, and the crust command
# (curl -fsSL https://install.crust.trade | sh -s -- --lean), or CRUST=/path/to/Crust/crust.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../.." && pwd)"
crust="${CRUST:-crust}"
cd "$here"
for spec in spec/*.crust; do
  name="$(basename "$spec" .crust)"
  "$crust" check "$spec"
  "$crust" prove "$spec" --out "receipts/$name.receipt.json"
  "$crust" verify "receipts/$name.receipt.json"
done
cd "$root"
python3 scripts/check_svm_note.py "notes/$(basename "$here")"
