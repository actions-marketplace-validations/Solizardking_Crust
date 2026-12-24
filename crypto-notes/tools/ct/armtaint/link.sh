#!/bin/bash
# link.sh OUT NAME FILE|FLAG...: as ../link.sh, and then the same objects with main.c as the static program OUT/NAME.
set -e; shopt -s nullglob; here=$(cd "$(dirname "$0")" && pwd); bash "$here/../link.sh" "$@"; out=$1; name=$2; shift 2
more=(); for x in "$@"; do case $x in *.[oa] | -[lL]*) more+=("$x") ;; esac; done
${CC:-cc} -O2 -g -static -Wl,--gc-sections -o "$out/$name" "$here/main.c" "$out/$name.o"/[0-9]*.o "${more[@]}" 2> "$out/$name.log" || { cat "$out/$name.log" >&2; exit 1; }
