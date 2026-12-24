#!/usr/bin/env bash
# build.sh valgrind-3.27.1.tar.bz2 PREFIX [OPTION..] builds a Valgrind whose Memcheck suits the tracking of secrets (put PREFIX/bin on PATH; options go to configure).
# The files *.edit close gaps in what it follows.  operations.sh adds reports and needs a program that runs on a stack of
# its own, as taint.c does; PLAIN=1 leaves it out, for any other program, and PLAIN=divisions keeps the reports of divisions.
set -euo pipefail
here=$(dirname "$(realpath "$0")")
source=$(realpath "$1")
echo "5d589152eb8071c02feab8ce6ab719e431a1fbc3e2b1700f5432632a8b9264dc  $source" | sha256sum --check --quiet
mkdir -p "$2"
prefix=$(realpath "$2")
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
tar -xjf "$source" -C "$work" --strip-components=1
cd "$work"
[ "${PLAIN:-}" = 1 ] || . "$here/operations.sh"
shopt -s nullglob
for edit in "$here"/*.edit; do . "$edit"; done
{ ./configure --prefix="$prefix" --enable-only64bit "${@:3}" && make -j "$(nproc)" && make install; } > log 2>&1 || { tail -n 20 log; exit 1; }
