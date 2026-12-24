#!/bin/bash
# Builds the files in selftest/ in two forms, under Lean 4.31.0 and 4.34.1. Same.lean must report each planted change, and nothing else.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); work=$(mktemp -d); trap 'rm -rf "$work"' EXIT; cd "$work"
for x in A:B:4.31.0:write B:A:4.34.1:read; do IFS=: read -r keep drop version mode <<< $x
  mkdir $keep; for f in Outside:Mathlib Plants:Aeneas; do grep -v -- "-- $drop$" $here/selftest/${f%:*}.lean > $keep/${f#*:}.lean; done
  echo leanprover/lean4:v$version > $keep/lean-toolchain
  (cd "$keep"; export LEAN_PATH=.; lean -o Mathlib.olean Mathlib.lean; lean -o Aeneas.olean Aeneas.lean; lean --run $here/Same.lean $mode ../first > out)
done
planted=$(grep -ohiE '(def|inductive|structure|instance|opaque|axiom|theorem) bad\w+' $here/selftest/*.lean | cut -d' ' -f2 | sort -u)
found=$(grep -vE '^(same|equal|tactic) ' B/out | cut -d' ' -f3 | sed -E 's/^_private\.\w+\.0\.//; s/^instInhabited//; s/\..*//' | sort -u)
diff <(echo "$planted") <(echo "$found"); echo "selftest: $(wc -l <<< "$planted") planted changes found"
