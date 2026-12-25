#!/usr/bin/env bash
# CC-05: replay the review of PR #429. usage: replay.sh NEW_WORK_DIR
# Needs git, gcc, python3, unshare and Lean 4.36.0 (CRUST_LEAN=/path/to/lean).
# Only the clone uses the network. Every check runs in a namespace without network interfaces.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
base=373455dd750d6745915f0598d7526682196a07d6
head=ddb337b64935135c2d745f0d2cd21b38a88149d8
: "${CRUST_LEAN:?set CRUST_LEAN to the Lean 4.36.0 binary}"
export CRUST_LEAN PYTHONDONTWRITEBYTECODE=1
mkdir "$1"; cd "$1"; w=$PWD; mkdir out
git clone -q https://github.com/Solizardking/Crust.git src
git -C src fetch -q origin pull/429/head
for c in "base $base" "pr1 $head" "pr2 $head"; do
  read -r name rev <<< "$c"
  git clone -q --no-checkout src "$name"
  git -C "$name" fetch -q ../src "$rev"
  git -C "$name" checkout -q --detach "$rev"
done

pids=()
job() { # job CHECKOUT HASHSEED LOG command...
  local dir=$1 seed=$2 log=$3; shift 3
  (cd "$w/$dir" && PYTHONHASHSEED=$seed exec unshare -rn "$@") > "$w/out/$log.txt" 2>&1 & pids+=($!)
}
finish() { local p; for p in "${pids[@]}"; do wait "$p"; done; pids=(); }

# 1. Passing receipts: old code against new code, and new code twice from separate clones.
for s in 1:1500 2:400 42:400 430:1500 20261225:1500; do
  n=${s#*:}; s=${s%:*}; i=0
  for d in base pr1 pr2; do
    i=$((i+1)); job $d $i pass-$d-$s python3 -m crust_c.differential --seed "$s" --functions "$n" --out "$w/out/pass-$d-$s.json"
  done
done
finish
for s in 1 2 42 430 20261225; do
  cmp out/pass-base-$s.json out/pass-pr1-$s.json; cmp out/pass-pr1-$s.json out/pass-pr2-$s.json
done
echo "passing receipts: 5 seeds byte-identical"

# 2. Planted faults, and 3. the Crust-C tests including the Lean ones.
job base 1 planted-base python3 "$here/planted.py" "$w/out/planted-base.json"
job pr1 2 planted-pr1 python3 "$here/planted.py" "$w/out/planted-pr1.json"
job pr2 3 planted-pr2 python3 "$here/planted.py" "$w/out/planted-pr2.json"
for d in base pr1 pr2; do job $d 0 tests-$d python3 -m unittest -v tests.test_crust_c; done
finish
cmp out/planted-pr1.json out/planted-pr2.json
python3 - <<'PY'
import json
old, new = (json.load(open(f"out/planted-{n}.json")) for n in ("base", "pr1"))
for name, row in new.items():
    for failure in row["receipt"]["result"]["failures"]:
        failure.pop("smallest", None)
    assert row["receipt"] == old[name]["receipt"], name
    assert row["smallest"] and all(s["recheck"]["defined_and_real"] for s in row["smallest"]), name
print("planted faults:", len(new), "caught, original failures unchanged,",
      sum(len(r["smallest"]) for r in new.values()), "small cases confirmed separately")
PY
for d in base pr1 pr2; do
  if grep -q skipped out/tests-$d.txt; then echo "tests were skipped in $d" >&2; exit 1; fi
  test -z "$(git -C $d status --porcelain)"
  echo "$d: $(grep -E '^Ran ' out/tests-$d.txt), none skipped"
done
sha256sum out/pass-pr1-*.json out/planted-pr1.json
