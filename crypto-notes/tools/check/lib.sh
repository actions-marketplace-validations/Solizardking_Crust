# shellcheck shell=bash
# The common part of every check.sh. A note defines a function for each level and ends with: check "$@"
#
#   stage NAME[/PART] 'NEEDS' COMMAND...
#
# NEEDS are words: a program, $VARIABLE (set), +flag (of the processor), @x86_64 or @aarch64, =STAGE (has passed).
# The command runs in the note's folder under set -e, which Bash ignores to the left of && and ||.
# It skips by exit code 77, or in part by a line that starts with "skip" in either case, or with the "--- SKIP" of go test -v.
# A record keeps the lines of its output that start with COUNT, or else the last line.
# ONLY is a pattern for the stages to run; JOBS is the number of cores to use.
set -uo pipefail
shopt -s inherit_errexit
TOOLS=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
export TOOLS JOBS=${JOBS:-$(nproc)} LC_ALL=C PYTHONDONTWRITEBYTECODE=1
# Settings that would change what is checked.
unset CC CXX AR AS LD CPATH LIBRARY_PATH LD_PRELOAD LD_LIBRARY_PATH ELAN_TOOLCHAIN LEAN_CC PYTEST_ADDOPTS PYTHONOPTIMIZE PYTHONPATH LEAN_PATH LEAN_SYSROOT MIRI BEFORE $(compgen -e |
    grep -E 'FLAGS|SAN_OPTIONS$|_INCLUDE_PATH$|_CC$|^(CC_|CCC_|RUSTC|RUSTDOC|RUSTUP_TOOLCHAIN|RUST_TEST_|CARGO_(BUILD|TARGET|PROFILE|ALIAS)|LAKE_|CGO_|GO(AMD64|ARM64|ARCH|OS|EXPERIMENT|DEBUG|TOOLCHAIN)|PROPTEST_)')
export -n ONLY # a test may read a variable of this name
[[ ! -x venv/bin/python3 ]] || PATH=$PWD/venv/bin:$PATH

stages=" text tests generated vectors sanitize fuzz taint build audit basis lock replay kernels controls records mutants timing "
logs=$(mktemp -d) earlier=/dev/null skips='^skip|^ *--- skip'
covers=(.) # the files that a record of check.sh names; a note may set others
: > "$logs/lines"

say() { tee -a "$logs/lines" <<< "$*"; }
said() { grep -q "^$1 " "$logs/lines"; }
outside() { say "FAIL check.sh 0 ($1)"; }

missing() {
    local need name
    for need in $1; do
        case $need in
        '$'*) name=${need#$} && [[ -n ${!name:-} ]] ;;
        +*) grep -qw -m1 "${need#+}" /proc/cpuinfo ;;
        @*) [[ $(uname -m) == "${need#@}" ]] ;;
        =*) said "PASS ${need#=}" ;;
        *) command -v "$need" > /dev/null ;;
        esac 2> /dev/null || { echo "$need"; return; }
    done
}

stage() {
    trap - ERR
    local name=$1 verdict=PASS why start=$SECONDS log=$logs/${1//\//-}.log code=0 self=$BASHPID
    (set -e; false; true)
    if (($? == 0 || $# < 3)) || [[ $stages != *" ${name%%/*} "* ]]; then
        verdict=FAIL why=" (a wrong name, no command, or a call to the left of && or ||)"
        : > "$log"
    elif [[ ! $name =~ ${ONLY:-.}|^(text|generated|records) ]] && grep -q "^PASS $name " "$earlier"; then
        verdict=
        say "$(awk -v n="$name" '/^[^ ]|^$/ { on = $2 == n } on' "$earlier" | sed '1{/earlier run/!s/$/ (earlier run)/}')"
    elif [[ ! $name =~ ${ONLY:-.} ]]; then
        verdict=SKIP why=" (not chosen)"
    elif why=$(missing "$2") && [[ -n $why ]]; then
        verdict=SKIP why=" (needs $why)"
    else
        python3 "$TOOLS/check/usage.py" $self "$log.done" > "$log.usage" &
        (set -e; "${@:3}") > "$log" 2>&1 < /dev/null
        code=$?
        touch "$log.done" && wait $!
        why=" ($(< "$log.usage")$(awk '/^test result: .* ignored;/ { n += $8 } END { if (n) printf ", %d tests ignored", n }' "$log"))"
        if ((code != 0 && code != 77)) || { ((code == 77)) && grep -q '^FAIL' "$log"; }; then
            verdict=FAIL
        elif ((code == 77)) || grep -qiE "$skips" "$log"; then
            verdict=SKIP why=" ($({ grep -iE "$skips" "$log" || tail -n1 "$log"; } | head -n1 | sed 's/^SKIP //'))"
        fi
    fi
    [[ -z $verdict ]] || say "$verdict $name $((SECONDS - start))$why"
    case $verdict in
    PASS) { grep '^COUNT ' "$log" || tail -n 1 "$log"; } | sed 's/^COUNT //; s/^/    /' | cut -c1-200 >> "$logs/lines" ;;
    FAIL) tail -n 20 "$log" | cut -c1-200 | sed 's/^/    /' ;;
    esac
    trap 'outside "a command outside a stage failed: $BASH_COMMAND"' ERR
}

# same FILE COMMAND...: the command succeeds and prints the file.
same() {
    local file=$1 out
    shift
    out=$(mktemp -p "$logs") || return
    "$@" > "$out" && diff "$file" "$out"
}

proofs() { python3 "$TOOLS/lean/check.py" -C lean "$@"; }
text() {
    local code=0
    python3 "$TOOLS/check/text.py" "$@" || code=1
    python3 "$TOOLS/check/scripts.py" "$@" && return $code
}
dynamic() { python3 "$TOOLS/check/dynamic.py" "$@"; }

# mutate SET: runs the mutants of a set of mutants.toml, from the start unless MUTANTS names a folder.
mutate() {
    export MUTANTS=${MUTANTS:-$logs/mutants}
    python3 "$TOOLS/mutate/mutate.py" run "$1"
    python3 "$TOOLS/mutate/mutate.py" "$([[ -n $RECORD ]] && echo record || echo report)" "$1"
}

# records NAME...: results/NAME.txt exist, and all stored records hold for the present files.
records() {
    python3 "$TOOLS/check/record.py" check "$@"
    [[ ! -e mutants.toml ]] || python3 "$TOOLS/mutate/mutate.py" check
}

verdict() {
    local verdict=PASS
    { said PASS && ! said SKIP; } || verdict=INCOMPLETE
    ! said FAIL || verdict=FAIL
    if [[ -n $RECORD ]]; then
        BEFORE=$before python3 "$TOOLS/check/record.py" write check "$record" $verdict "${covers[@]}" < "$logs/lines" || verdict=FAIL
    fi
    if [[ $verdict == FAIL ]]; then echo "logs: $logs"; else rm -rf "$logs"; fi
    echo $verdict
    [[ $verdict == PASS ]] && exit 0 || exit 1
}

check() {
    local level=${1:-quick}
    if [[ ! $level =~ ^(quick|one|full|mutants|timing)$ || ! ${2:---record} == --record || $# -gt 2 ]] ||
        ! declare -F "$level" > /dev/null; then
        sed -n '2,/^[^#]/s/^# \{0,1\}//p' check.sh >&2
        exit 2
    fi
    export RECORD=${2:+1}
    record=results/check-$level.txt before=${RECORD:+$(python3 "$TOOLS/check/record.py" hash "${covers[@]}")}
    # Runs of chosen stages on the same files and machine add up to one record. The hash does not cover what text,
    # generated and records read, so these have to be chosen again.
    if [[ -n $RECORD && -n ${ONLY:-} ]] && python3 "$TOOLS/check/record.py" here "$record" "$before ${covers[*]}"; then earlier=$record; fi
    trap 'outside "the level did not end"; verdict' EXIT
    trap 'outside "a command outside a stage failed: $BASH_COMMAND"' ERR
    set -E
    "$level"
    wait
    trap - ERR EXIT
    verdict
}
