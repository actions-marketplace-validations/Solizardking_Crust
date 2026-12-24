#!/usr/bin/env bash
# ./check.sh quick   the crust-svm-research/v1 checks that can run here; missing tools are not_run
# ./check.sh full    the same, but exit 3 unless every check ran (Lean, ML-DSA provider, z3)
# Add --online to also compare deployed programs with their pinned hashes.
# CRUST names the crust command; else crust on PATH, else $CRUST_ROOT/crust, else the enclosing Crust checkout.
set -euo pipefail
cd "$(dirname "$0")"
level="${1:-quick}"; shift || true
case "$level" in quick|full) ;; *) echo "usage: ./check.sh quick|full [--online]" >&2; exit 64 ;; esac
if [[ -n "${CRUST:-}" ]]; then cmd=($CRUST)
elif command -v crust >/dev/null 2>&1; then cmd=(crust)
elif [[ -n "${CRUST_ROOT:-}" ]]; then cmd=(python3 "$CRUST_ROOT/crust")
else
    root=$PWD  # a note inside a Crust checkout finds its ./crust
    while [[ $root != / && ! -f $root/crustcli/note.py ]]; do root=$(dirname "$root"); done
    [[ -f $root/crustcli/note.py ]] || { echo "check.sh: set CRUST or CRUST_ROOT, or put crust on PATH" >&2; exit 3; }
    cmd=(python3 "$root/crust")
fi
exec "${cmd[@]}" note check . --mode "$level" "$@"
