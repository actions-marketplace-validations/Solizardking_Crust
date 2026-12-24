#!/bin/bash
# Runs the planted faults under each Lean named (by default, both that the notes use). LEAN435 adds the other kernels.
set -e
here=$(realpath "$(dirname "$0")"); work=$(mktemp -d); trap 'rm -rf "$work"' EXIT; cd "$work"
for version in ${@:-4.33.1 4.34.1}; do
  echo leanprover/lean4:v$version > lean-toolchain
  python3 $here/check.py controls
  python3 $here/check.py replay --controls
  python3 $here/check.py mutate --selftest
  [ -z "$LEAN435" ] || for check in kernels compare; do python3 $here/check.py $check --controls; done
done
[ -n "$LEAN435" ] || { echo "SKIP kernels and compare: LEAN435 is not set"; echo INCOMPLETE; exit 1; }
echo PASS
