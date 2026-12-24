#!/bin/sh
# Each function of leaks.c has to get the report that its name begins with, first; those named ok get none.  The trials have to find no wrong rule and no wrong address.
# RUN: an emulator.  Without it, the leaks and trials are also compared with the kernel's single steps (KERNEL=0: the leaks only).  What the processor lacks is left out and counted.
cd "$(dirname "$0")"; b=$(realpath -m "${OUT:-../build}"); t=$(mktemp -d) || exit 2; trap 'rm -rf "$t"' EXIT
[ "$(uname -sm)" = "Linux aarch64" ] || [ "$RUN" ] || { echo "SKIP AArch64 Linux, or CC and RUN"; exit 0; }
make -s OUT="$b" tests && make -s -C ../armstep OUT="$b" || { echo FAIL; exit 2; }
$RUN "$b/armstep_tries" ${EVERY:-1} || { echo FAIL; exit 1; }
python3 rules.py "$b/armtaint_leaks" $t/rules || { echo FAIL; exit 2; }
for wrong in 'stack=8 before the first address' 'stack=8x not a number'; do  # the program only lists its operations
    $RUN "$b/armtaint" rules=$t/rules ${wrong%% *} -- "$b/armtaint_leaks" "" 2>&1 | grep -q "${wrong#* }" || { echo "not refused: $wrong"; echo FAIL; exit 1; }
done
[ "$RUN" ] || python3 armtaint.py --build "$b" "$b/armtaint_leaks" --kernel --only ok_links || { echo FAIL; exit 1; }  # first, since a wrong link makes calls loop
printf 'address\nbranch\n' > $t/accept
seen=$(python3 armtaint.py --build "$b" "$b/armtaint_leaks" --accept $t/accept --one-path --only 'address_(constant|index|store)|branch_cbz' | sed -n -E 's/^ok +\S+ \S+ (\w+): .*/\1/p' | xargs)
[ "$seen" = address_constant ] || { echo "on one path: $seen"; echo FAIL; exit 1; }
echo ': address:' > $t/accept
python3 armtaint.py --build "$b" "$b/armtaint_leaks" --accept $t/accept --only atomic_branch | grep '^ *branch' > /dev/null || { echo "after an accepted address"; echo FAIL; exit 1; }
echo . > $t/accept
seen=$(python3 armtaint.py --build "$b" "$b/armtaint_leaks" --accept $t/accept --only 'branch_cbz|unknown_form|empty' | sed -n -E 's/^ok +\S+ \S+ (\w+): .*/\1/p' | xargs)
[ "$seen" = branch_cbz ] || { echo "accepted: $seen"; echo FAIL; exit 1; }
seen=$(python3 armtaint.py --build "$b" "$b/armtaint_leaks" --dit --callers --only ok_two_callers | grep -c 'DIT off: .*memcpy.* from leaks.c:')
[ "$seen" = 2 ] || { echo "callers: $seen"; echo FAIL; exit 1; }
[ "$RUN" ] || kernel=--kernel
python3 armtaint.py --build "$b" "$b/armtaint_leaks" $kernel > $t/leaks.out
[ "$KERNEL" != 0 ] || kernel=
python3 armtaint.py --build "$b" "$b/armtaint_trials" $kernel > $t/trials.out
grep -h kernel $t/leaks.out $t/trials.out
awk -v forms="$(head -n 1 "$b/armtaint_trials.c" | tr -dc 0-9)" '
    function check() { if (absent) lacks++; else if (name && got != want) { print "wrong: " name " got " got; bad = 1 } }
    FNR == 1 { file++ }
    file == 1 && /^(ok|FAIL)/ { check(); name = $4; sub(/:/, "", name); want = name; sub(/_.*/, "", want); got = $1 == "ok" ? "ok" : / not run: / ? "stops" : ""; absent = 0; n++; next }
    file == 1 && /^ +absent/ { absent = 1 }
    file == 1 && /^ / && (!got || $1 == "rule:") { got = $1; sub(/:/, "", got) }
    / as the kernel/ && $(NF - 6) < 0.99 * $(NF - 4) { print "too few steps compared"; bad = 1 }
    /^[0-9]+ operations, / { ended[file] = $1 }
    file == 2 && / instructions,/ { ran = 1 }
    file == 2 && /^ +absent/ { lacks++ }
    file == 2 && /^ / && !/^ +(shift count|variable time|absent)/ { print; bad = 1 }
    END { check(); print n " functions, " forms " forms"; bad = bad || !ran || n < 130 || ended[1] != n || !ended[2]; print bad ? "FAIL" : lacks ? "SKIP " lacks " tests need SVE2, SHA-3 or I8MM; the others pass" : "PASS"; exit bad }' $t/leaks.out $t/trials.out
