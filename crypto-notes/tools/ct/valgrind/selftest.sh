#!/bin/bash
# selftest.sh: every function of leaks.c has to get the report that its name begins with, and four of the controls have to be reported.
cd "$(dirname "$0")"; b=$(realpath -m "${OUT:-../build}")
command -v valgrind > /dev/null || { echo "SKIP no valgrind on PATH (build.sh)"; exit 0; }
make -s OUT="$b" || { echo FAIL; exit 1; }
wrong=$(python3 taint.py --build "$b" --classes fixed "$b/valgrind-leaks.so" | awk '
    function judge() { if (name && (want == "clean" ? verdict != "ok" : want == "unmarked" ? verdict != "FAIL" : !found)) print name; n++ }
    /^(ok|FAIL) / { judge(); verdict = $1; name = $4; sub(/:/, "", name); want = name; sub(/_.*/, "", want); found = 0 }
    /^     / && index($1, want) == 1 { found = 1 }
    END { judge(); if (n < 15) print "too few" }')
seen=$(python3 taint.py --build "$b" --classes fixed "$b/@/controls.so" | sed -n -E 's/^FAIL \S+ \S+ (\w+): .*/\1/p' | sort | xargs)
[ -z "$wrong" ] && [ "$seen" = "branch branch_rare lookup_large lookup_small" ] && echo PASS && exit
echo "not as expected: $wrong; controls reported: $seen"; echo FAIL; exit 1
