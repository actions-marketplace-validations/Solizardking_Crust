#!/usr/bin/env bash
# Check this note: the cost models against their .out files, then for each spec
# crust check, crust prove (Lean 4.36.0) and crust verify, then the note's structure.
# Needs Python 3.10+, Lean 4.36.0 on PATH, and the crust command
# (curl -fsSL https://install.crust.trade | sh -s -- --lean), or CRUST=/path/to/crust.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../.." && pwd)"
crust="${CRUST:-crust}"
cd "$here"
python3 code/check.py
for spec in spec/*.crust; do
  name="$(basename "$spec" .crust)"
  "$crust" check "$spec"
  "$crust" prove "$spec" --out "receipts/$name.receipt.json"
  "$crust" verify "receipts/$name.receipt.json"
done
cd "$root"
python3 scripts/check_svm_note.py "notes/$(basename "$here")"
