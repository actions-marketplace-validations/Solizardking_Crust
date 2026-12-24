#!/bin/bash
# get.sh [FOLDER [ARCHIVE LATER]]: lays Aeneas's Lean library in FOLDER (default: library, beside this script): backends/lean of the commit below,
# tested by a stored sum and ported to Lean 4.34.1 by port.sh, which takes some lines from a later commit.
# ARCHIVE and LATER are GitHub's archives of the two commits; without them, the commits are fetched.
# A folder whose files have changed is laid again, and keeps its .lake. With UNPATCHED set, port.sh is left out.
set -euo pipefail
commit=86158eb2e18944c5225959712efb96bce188f40d; sum=24317903f239d8546bca1b7ee2863be556c3fc185c9b1a7d778749bc740a3cb5
later=73b7cf9f7442c5aba550c224bd7fd212d39ba32f
here=$(cd "$(dirname "$0")" && pwd); to=$(realpath -ms "${1:-$here/library}"); port=$here/port.sh
[ -z "${UNPATCHED:-}" ] || port=/dev/null
[ $# != 2 ] || { echo "get.sh takes both archives or none"; exit 1; }
files() { find . -path ./.lake -prune -o -type f ! -path ./laid -print0 | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -c1-64; }
stamp() { echo "aeneas $commit $later $(sha256sum < "$port" | cut -c1-64) $(files)"; }
if [ -e "$to" ]; then
  grep -qs "$commit" "$to/laid" || { echo "$to exists and was not laid by get.sh"; exit 1; }
  [ "$(cat "$to/laid")" != "$(cd "$to"; stamp)" ] || exit 0
fi
mkdir -p "$(dirname "$to")"; work=$(mktemp -d "$to.XXXXXX"); trap 'rm -rf "$work"' EXIT
fetch() { # COMMIT [ARCHIVE]
  mkdir "$work/$1"
  if [ $# -gt 1 ]; then tar -xzf "$2" -C "$work/$1" --strip-components=1 --wildcards --no-wildcards-match-slash '*/backends/lean'
  else git -C "$work/$1" init -q; git -C "$work/$1" fetch -q https://github.com/AeneasVerif/aeneas $1; git -C "$work/$1" checkout -q FETCH_HEAD; fi
}
fetch $commit "${@:2:1}"; [ -n "${UNPATCHED:-}" ] || fetch $later "${@:3:1}"
new=$work/$commit/backends/lean; cd "$new"
[ -z "$(find . ! -type d ! -type f)" ] && [ "$(files)" = $sum ] || { echo "not the library of $commit"; exit 1; }
bash "$port" . "$work/$later/backends/lean"; stamp > laid
cd - > /dev/null; [ ! -e "$to/.lake" ] || mv "$to/.lake" "$new/"; rm -rf "$to"; mv "$new" "$to"; chmod 755 "$to"
