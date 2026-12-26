#!/usr/bin/env bash
# R17-04 offline receipt reproducibility check.
# Run from the repository root with a Python that has the pinned Z3
# (native/requirements-install.lock) installed:
#   PYTHON=/path/to/venv/bin/python bash research/round-17/r17-04-receipt-reproducibility/reproduce.sh
set -euo pipefail

PYTHON="${PYTHON:-python3}"
DIR="research/round-17/r17-04-receipt-reproducibility"
SRC="$DIR/fictional_shelf_tally.crust"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

echo "== run 1 (clean) =="
"$PYTHON" ./crust program "$SRC" --out-dir "$WORK/run1"
echo "== run 2 (clean) =="
"$PYTHON" ./crust program "$SRC" --out-dir "$WORK/run2"

echo "== SHA-256 =="
sha256sum "$SRC" \
  "$WORK/run1/fictional_shelf_tally.so" "$WORK/run2/fictional_shelf_tally.so" \
  "$WORK/run1/fictional_shelf_tally.proof.json" "$WORK/run2/fictional_shelf_tally.proof.json" \
  "$WORK/run1/fictional_shelf_tally.idl.json" "$WORK/run2/fictional_shelf_tally.idl.json"

echo "== ELF byte comparison =="
cmp "$WORK/run1/fictional_shelf_tally.so" "$WORK/run2/fictional_shelf_tally.so" \
  && echo "ELF identical across runs"
cmp "$WORK/run1/fictional_shelf_tally.idl.json" "$WORK/run2/fictional_shelf_tally.idl.json" \
  && echo "IDL identical across runs"
echo "-- receipt diff (expected: only the wall-clock \"seconds\" field) --"
diff "$WORK/run1/fictional_shelf_tally.proof.json" "$WORK/run2/fictional_shelf_tally.proof.json" || true

echo "== positive control: saved receipt vs original source =="
"$PYTHON" ./crust program "$SRC" --receipt "$DIR/fictional_shelf_tally.proof.json"

echo "== negative control: edited source (comment appended) vs saved receipt =="
cp "$SRC" "$WORK/edited.crust"
printf '\n// edited comment for negative control\n' >> "$WORK/edited.crust"
if "$PYTHON" ./crust program "$WORK/edited.crust" --receipt "$DIR/fictional_shelf_tally.proof.json"; then
  echo "UNEXPECTED: edited source matched the saved receipt" >&2
  exit 1
else
  echo "edited source correctly rejected (non-zero exit)"
fi
