#!/bin/sh
# Each planted call has to get the report that its name begins with, and no other; the calls named ok get none.
cd "$(dirname "$0")"; b=$(realpath -m "${OUT:-../build}")
[ "$(uname)" = Linux ] || { echo "SKIP Linux only"; exit 0; }
make -s OUT="$b" || { echo FAIL; exit 1; }
printf 'data_two: .* one\ndata_global: data\nallocation|empty\n' > $b/accept
seen=$(python3 scan.py --build $b $b/scan_plants.so --accept $b/accept --only 'data|alloc|empty' | sed -n -E 's/^ok +\S+ \S+ (\w+): .*/\1/p' | xargs)
[ "$seen" = data_global ] || { echo "accepted: $seen"; echo FAIL; exit 1; }
if python3 scan.py --build $b $b/scan_plants.so --cold --only first_use > /dev/null || $b/scan $b/scan_plants.so:twice > /dev/null 2>&1; then echo "cold or twice"; echo FAIL; exit 1; fi
q=${QEMU:-$b/qemu/bin/qemu-aarch64}  # if it is there, for SVE on any core
{ python3 scan.py --build $b $b/scan_plants.so
  [ "$(uname -m)" = aarch64 ] && [ -x "$q" ] && RUN="$q -cpu max,sve-default-vector-length=32" python3 scan.py --build $b $b/scan_plants.so --only 'ok|vectors|changed'
} | awk '
    function close_() { if (name && got !~ "^(" want ")$") { print "wrong: " name " got " got; bad = 1 } }
    /^(ok|FAIL)/ { close_(); name = $4; sub(/:/, "", name); want = name; sub(/_.*/, "", want); sub(/allocation/, "allocationempty", want); sub(/local/, "heap|memory", want); sub(/unsteady/, "(stack)?unsteady", want); got = $1 == "ok" ? "ok" : ""; n++; next }
    /^ / { k = $1; sub(/[-:].*/, "", k); if (k != got) got = got k }
    END { close_(); print n " plants"; print (bad || n < 25) ? "FAIL" : "PASS"; exit bad || n < 25 }'
