#!/bin/bash
# check.sh: builds the library with and without the patch, runs the tests that the patch leaves out of the build, and compares the two builds.
# It needs elan with Lean 4.31.0 and 4.34.1. ARCHIVE names the two archives for get.sh. WORK keeps the unpatched build (default: .work, beside this script).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); work=${WORK:-$here/.work}; port=$here/library; export CI=1
bash $here/get.sh $port ${ARCHIVE:-}; UNPATCHED=1 bash $here/get.sh $work/upstream ${ARCHIVE:-}
build() { cd "$1"; [ -d .lake/packages/mathlib/.lake/build ] || lake exe cache get > /dev/null || echo "no cache of Mathlib: it is built"; lake --no-cache build > $work/build.log || { tail -30 $work/build.log; exit 1; }; }
(build $work/upstream; lake env lean --run $here/Same.lean write $work/upstream.txt)
build $port
# Two files expect a warning in the words of Lean 4.31.
for t in Do/Tests Tactic/Step/Tests/TupleDestruct Tactic/Step/Tests/Coin; do
  perl -0pe 's/(Variable name `(\w+)` is not explicitly referenced\.\n\n)(The binding .*)/$1Hint: $3 Alternatively, prefix the name with `_` to silence this warning:\n  [apply] _$2/g' \
    Aeneas/$t.lean > $work/Test.lean
  lake env lean $work/Test.lean > $work/test.log || { cat $work/test.log; exit 1; }
done
echo 'claim Aeneas Aeneas.Std.U8.and_maxVal' > $work/claims.txt
{ python3 $here/../lean/check.py --claims $work/claims.txt audit || true; } | grep -vE '^(statement|FAIL)' | diff <(grep -v '^#' $here/axioms.txt) -
lake env lean --run $here/Same.lean read $work/upstream.txt | LC_ALL=C sort > $work/verdicts.txt
grep -vE '^(same|equal|tactic) |^gone \S+ (Do\.\w*Tests|(_private\S+0\.)?Aeneas\.Tactic\.Step\.Tests\.(Coin|TupleDestruct))\.' $work/verdicts.txt |
  diff <(grep -v '^#' $here/differences.txt | sed 's/ -- .*//' | LC_ALL=C sort) -
cut -d' ' -f1,2 $work/verdicts.txt | uniq -c | sed 's/^ */COUNT /'
bash $here/selftest.sh; echo PASS
