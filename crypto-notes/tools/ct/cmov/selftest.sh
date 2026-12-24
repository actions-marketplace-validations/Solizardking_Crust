#!/bin/sh
# The functions of plants.S named bad_ must be refused, and nothing else.
cd "$(dirname "$0")"
[ "$(uname -sm)" = "Linux x86_64" ] || { echo "SKIP needs x86-64 Linux"; exit 0; }
got=$(python3 cmov.py plants.S --data 'ok_data|bad_reached' | sed -n 's/^FAIL *\([a-z0-9_]*\):.*/\1/p' | LC_ALL=C sort)
want=$(grep -o '\bbad_[a-z0-9_]\+' plants.S | LC_ALL=C sort -u)
echo "$(echo "$got" | wc -l) plants"
[ "$got" = "$want" ] && echo PASS || { echo "got" $got; echo FAIL; exit 1; }
