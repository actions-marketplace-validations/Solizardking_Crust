#!/usr/bin/env bash
# Check this note: Crust source check, Lean proof of each spec, receipt re-verify, hygiene scan.
# Needs Python 3.11+, Lean 4.36.0, and the crust command, or CRUST=/path/to/Crust/crust.
# With PQ_VERIFIER_ID and FNDSA_VERIFIER_SO set it also builds the program and runs its tests.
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
if [[ -n "${FNDSA_VERIFIER_SO:-}" ]]; then scripts/build.sh
else echo "program tests not run: set PQ_VERIFIER_ID and FNDSA_VERIFIER_SO"; fi
cd "$root"
python3 scripts/check_svm_note.py "notes/$(basename "$here")"
