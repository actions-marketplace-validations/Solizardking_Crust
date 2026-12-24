#!/bin/sh
# The functions of plants.S named bad_ and the import that no call names must be refused, and nothing else.
cd "$(dirname "$0")"
[ "$(uname)" = Linux ] || { echo "SKIP: Linux only"; exit 0; }
got=$(python3 float.py plants.S --data 'ok_data|bad_reached|bad_below' | sed -n 's/^FAIL *\([a-z0-9_]*\):.*/\1/p' | sed s/^imported/bad_imported/ | LC_ALL=C sort)
want=$(${CC:-cc} -E -C plants.S | grep -o '\bbad_[a-z0-9_]\+' | LC_ALL=C sort -u)
echo "$(echo "$got" | wc -l) plants"
[ "$got" = "$want" ] && echo PASS || { echo "got" $got; echo FAIL; exit 1; }
