#!/bin/bash
# selftest.sh: every function of leaks.c has to get the report that its name begins with, and four of the controls have to be reported.
cd "$(dirname "$0")"; b=$(realpath -m "${OUT:-../build}"); bad=0
for f in avx512ifma avx512_vbmi2 vaes gfni sha_ni; do grep -qw $f /proc/cpuinfo 2> /dev/null || { echo "SKIP needs x86-64 Linux with $f"; exit 0; }; done
make -s OUT="$b" || { echo FAIL; exit 1; }
for place in "" 3,5,1,9fc0; do
    env -u STEPTAINT_PLACE ${place:+STEPTAINT_PLACE=$place} python3 steptaint.py --build "$b" --expect "$b/leaks.so" | grep -v '^ok'
    [ ${PIPESTATUS[0]} = 0 ] || bad=1
done
seen=$(python3 steptaint.py --build "$b" "$b/@/controls.so" | sed -n -E 's/^FAIL \S+ \S+ (\w+): .*/\1/p' | sort | xargs)
[ "$seen" = "branch branch_rare lookup_large lookup_small" ] || { echo "controls reported: $seen"; bad=1; }
printf 'branch_rare: branch\nrule refuted|taint lost|output without\n' > "$b/accept"
seen=$(python3 steptaint.py --build "$b" --accept "$b/accept" --only 'branch|output_constant' "$b/@/controls.so" "$b/leaks.so" | sed -n -E 's/^ok +\S+ \S+ (\w+): .*/\1/p' | xargs)
[ "$seen" = branch_rare ] || { echo "accepted: $seen"; bad=1; }
printf 'address\nbranch\nvariable time\ncmov load\n' > "$b/accept"
seen=$(python3 steptaint.py --build "$b" --accept "$b/accept" --one-path --only 'address_(constant|index|store)|branch_setcc|cmov_memory$|variable_mask_alone' "$b/leaks.so" | sed -n -E 's/^ok +\S+ \S+ (\w+): .*/\1/p' | xargs)
[ "$seen" = address_constant ] || { echo "on one path: $seen"; bad=1; }
python3 steptaint.py --build "$b" --cold --only first_use "$b/leaks.so" | grep '^ *stored' > /dev/null || { echo "cold: not seen"; bad=1; }
[ $bad = 0 ] && echo PASS || { echo FAIL; exit 1; }
