#!/usr/bin/env bash
# Replay the Crust-C baseline. Usage: fixtures/crust-c/baseline.sh NEW_OUT_DIR
# Needs gcc and the Lean version in lean-toolchain. Any skipped test fails.
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir "$1" "$1"/{reference,refuted,unproved}
out="$(cd "$1" && pwd)"
f=fixtures/crust-c/swap_quote
d=fixtures/crust-c/capped_debit
s=fixtures/crust-c/fee_split
lean="${CRUST_LEAN:-lean}"

"$lean" --version | grep -F "version $(sed 's/.*:v//' lean-toolchain)"
"$lean" -DwarningAsError=true native/CIntModel.lean > "$out/reference/model-axioms.txt"
if grep -Eq 'sorryAx|native_decide|ofReduceBool' "$out/reference/model-axioms.txt"; then exit 1; fi
CRUST_LEAN="$(command -v "$lean")"
export CRUST_LEAN
python3 -m unittest -v tests.test_crust_c 2>&1 | tee "$out/reference/tests.txt"
if grep -Eq 'skipped' "$out/reference/tests.txt"; then
  echo "Crust-C tests were skipped, so the proof lane did not run" >&2; exit 1
fi

# Two runs must agree on everything except the recorded environment.
python3 -m crust_c.differential --out "$out/reference/differential.json" > /dev/null
python3 -m crust_c.differential --out "$out/reference/differential-again.json" > /dev/null
cmp "$out/reference/differential.json" "$out/reference/differential-again.json"

expect() {                      # expect CODE command...
  local want=$1 rc=0; shift
  "$@" || rc=$?
  if [ "$rc" -ne "$want" ]; then echo "expected exit $want, got $rc: $*" >&2; exit 1; fi
}
python3 -m crustcli check-c "$f/swap_quote_fixed.c" --spec "$f/spec.json" --json > "$out/reference/check.json"
expect 0 python3 -m crustcli prove-c "$f/swap_quote_fixed.c" --spec "$f/spec.json" \
  --out "$out/reference/fixed.json" --obligations-out "$out/reference/fixed-obligations.json"
expect 0 python3 -m crustcli verify-c "$out/reference/fixed.json"
expect 3 python3 -m crustcli prove-c "$f/swap_quote_buggy.c" --spec "$f/spec.json" \
  --out "$out/refuted/wrapping.json" --obligations-out "$out/refuted/wrapping-obligations.json"

expect 0 python3 -m crustcli prove-c "$d/capped_debit.c" --spec "$d/spec.json" \
  --out "$out/reference/debit.json" --obligations-out "$out/reference/debit-obligations.json"
expect 0 python3 -m crustcli verify-c "$out/reference/debit.json"
for bug in unguarded refuses_exact; do
  expect 3 python3 -m crustcli prove-c "$d/capped_debit_$bug.c" --spec "$d/spec.json" \
    --out "$out/refuted/debit-$bug.json" --obligations-out "$out/refuted/debit-$bug-obligations.json"
done

expect 0 python3 -m crustcli prove-c "$s/fee_split.c" --spec "$s/spec.json" \
  --out "$out/reference/fee-split.json" --obligations-out "$out/reference/fee-split-obligations.json"
expect 0 python3 -m crustcli verify-c "$out/reference/fee-split.json"
expect 3 python3 -m crustcli prove-c "$s/fee_split_floors_both.c" --spec "$s/spec.json" \
  --out "$out/refuted/fee-split-floors-both.json" --obligations-out "$out/refuted/fee-split-floors-both-obligations.json"
expect 2 python3 -m crustcli verify-c --json "$out/refuted/fee-split-floors-both.json" > "$out/refuted/fee-split-check.json"

# Saved version 1 receipts must keep their status.
r=fixtures/crust-c/receipts/v1
expect 0 python3 -m crustcli verify-c --json "$r/capped-debit-proved.json" > "$out/reference/saved-receipt-check.json"
expect 2 python3 -m crustcli verify-c --json "$r/quote-refuted.json" > "$out/refuted/saved-receipt-check.json"
expect 0 python3 -m crustcli verify-c --json "$r/fee-split-proved.json" > "$out/reference/saved-fee-split-check.json"
expect 2 python3 -m crustcli verify-c --json "$r/fee-split-refuted.json" > "$out/refuted/saved-fee-split-check.json"
expect 3 env CRUST_LEAN=/nonexistent/lean python3 -m crustcli verify-c --json "$r/capped-debit-proved.json" \
  > "$out/unproved/saved-receipt-check.json"

# No Lean means no verdict: a refusal with a reason and no receipt.
rc=0
CRUST_LEAN=/nonexistent/lean python3 -m crustcli prove-c "$f/swap_quote_fixed.c" --spec "$f/spec.json" \
  --out "$out/unproved/receipt.json" 2> "$out/unproved/no-lean.txt" || rc=$?
if [ "$rc" -eq 0 ] || [ -e "$out/unproved/receipt.json" ]; then
  echo "prove-c claimed a result without Lean" >&2; exit 1
fi
grep -q 'Lean' "$out/unproved/no-lean.txt"

python3 - "$out" <<'PY'
import json, sys
from pathlib import Path
from crust_c.verify import check_receipt
out = Path(sys.argv[1])
load = lambda p: json.loads((out / p).read_text())
fixed, wrapped = load("reference/fixed.json"), load("refuted/wrapping.json")
assert fixed["verdict"] == "verified" and fixed["summary"]["proved"] == 3, fixed["summary"]
assert wrapped["verdict"] == "refuted" and not wrapped["summary"]["verified"]
w = wrapped["witnesses"][0]
assert (w["c_output"], w["spec_output"]) == (680608899, 9088422971), w
debit = load("reference/debit.json")
assert debit["verdict"] == "verified" and debit["summary"]["proved"] == 3, debit["summary"]
for bug, c, want in (("unguarded", 2**64 - 1, 1000), ("refuses_exact", 1000, 0)):
    r = load(f"refuted/debit-{bug}.json")
    w = r["obligations"][0]["witness"]
    assert r["verdict"] == "refuted" and (w["c_output"], w["spec_output"]) == (c, want), w
split, lossy = load("reference/fee-split.json"), load("refuted/fee-split-floors-both.json")
assert split["verdict"] == "verified" and split["summary"]["proved"] == 4, split["summary"]
assert lossy["verdict"] == "refuted" and lossy["summary"]["refuted"] == 2, lossy["summary"]
w = lossy["obligations"][0]["witness"]            # share * 2^64 + remainder: (0, 0), not (0, 1)
assert (w["inputs"], w["c_output"], w["spec_output"]) == ({"amount": 1, "bps": 5000}, 0, 1), w
for name, status in (("refuted/fee-split-check", "refuted"), ("refuted/saved-fee-split-check", "refuted"),
                     ("reference/saved-fee-split-check", "proved")):
    c = load(f"{name}.json")
    assert (c["status"], c["rejected"]) == (status, False), c
# An edited receipt must be rejected, not reported as refuted.
split["obligations"][2]["claim"] = split["obligations"][0]["claim"]
lossy["obligations"][0]["verdict"] = "proved"
for edited in (split, lossy):
    c = check_receipt(edited)
    assert (c["status"], c["rejected"]) == ("unknown", True), c
for folder, status, label in (("reference", "proved", "C model checked"),
                              ("refuted", "refuted", "Refuted in the C model"), ("unproved", "unknown", "Unknown/not run")):
    c = load(f"{folder}/saved-receipt-check.json")
    assert (c["status"], c["labels"]["c_model"], c["rejected"]) == (status, label, False), c
assert load("reference/differential.json")["result"]["passed"]
print("Crust-C baseline: 10 obligations proved, 4 wrong kernels refuted, no-Lean run unproved")
PY
