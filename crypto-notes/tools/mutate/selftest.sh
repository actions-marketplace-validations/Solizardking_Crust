#!/usr/bin/env bash
# Compares the mutants of small programs and their outcomes with selftest/expected.txt, and plants faults
# in the record and in the list of survivors. With an argument, it writes expected.txt again.
set -u
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d) && trap 'rm -rf "$work"' EXIT
mkdir -p "$work/notes" && cp -r "$here/selftest" "$work/notes/toy" && cd "$work/notes/toy" || exit
export MUTANTS=$work/out
mutate() { python3 "$here/mutate.py" "$@"; }
status=0 verdict=PASS
expect() {
    local what=$1 pattern=$2 out
    shift 2
    out=$("$@" 2>&1; echo "exit $?")
    if [[ $out =~ $pattern ]]; then echo "ok    $what"; else echo "FAIL  $what"; tail -n 20 <<< "$out"; status=1; fi
}

for set in c python cpp assembly $(command -v cargo-mutants > /dev/null && echo rust); do
    mutate list $set
    [[ $set == assembly ]] || { mutate run $set > /dev/null && mutate record $set > /dev/null; sed '1,/^$/d' results/mutants-$set.txt; }
done > found.txt
if (($#)); then cp found.txt "$here/selftest/expected.txt"; fi
if ! command -v cargo-mutants > /dev/null; then echo "SKIP Rust"; verdict=INCOMPLETE; sed -i '/src\/lib.rs/,$d' expected.txt; fi
expect "mutants and outcomes" "^exit 0$" diff found.txt "$( (($#)) && echo found.txt || echo expected.txt)"

sed -i '/^\[python\]/,$d' mutants.toml
survivors() { echo "# $1: a reason"; sed -n 's/^survived\t//p' results/mutants-c.txt; }
expect "a survivor has no class" "no class.*exit 1$" mutate check
survivors untested > mutants-survivors.txt
expect "all have a class" "6 survivors: 6 untested.exit 0$" mutate check
expect "one is left out" "no class.*exit 1$" eval 'sed -i /0x7ff/d mutants-survivors.txt; mutate check'
expect "an ellipsis stands for it" "exit 0$" eval 'echo "box.c sum: 0xfff -> 0x7ff…" >> mutants-survivors.txt; mutate check'
expect "two classes" "two classes.*exit 1$" eval 'printf "# display: x\nbox.c …\n" >> mutants-survivors.txt; mutate check'
survivors untested > mutants-survivors.txt
expect "a killed mutant is listed" "not a survivor.*exit 1$" eval 'mutate list c 0xffe | cut -f3 >> mutants-survivors.txt; mutate check'
expect "an unknown class" "is not one of.*exit 1$" eval 'survivors harmless > mutants-survivors.txt; mutate check'
survivors untested > mutants-survivors.txt
expect "a comment changes" "exit 0$" eval 'sed -i "1i // more" box.c; mutate check'
expect "the settings change" "other files or settings.*exit 1$" eval 'sed -i "s/^mutate = /skip = \"guard\"\n&/" mutants.toml; mutate check'
sed -i /^skip/d mutants.toml
expect "the tests change" "other files or settings.*exit 1$" eval 'sed -i "s/sum(in, 9)/-1/" test.c; mutate check'
expect "old outcomes are not recorded" "have not run.*exit 1$" mutate record c
expect "a part is missing" "have not run.*exit 1$" eval 'mutate run c 0/2; mutate record c'
expect "the parts join" "survived.box.c sum: .n > 8. -> .0." eval 'mutate run c 1/2; mutate record c; cat results/mutants-c.txt'
sed -i 's/^test = .*/test = { unit = ".\/box", more = "sh more.sh" }\nown = { more = ["more.sh"] }/; s/.test.c.\]$/"test.c", "more.sh"]/' mutants.toml
echo true > more.sh
expect "a stage is added" "c: 9 mutants, 20 done" mutate run c
expect "its own file changes" "c: 9 mutants, 20 done" eval 'echo : > more.sh; mutate run c'
expect "a common file changes" "c: 29 mutants, 0 done" eval 'sed -i "s/9\] = /10] = /" test.c; mutate run c'
expect "the tests fail as they are" "fails without a change.exit 1$" eval 'sed -i s/2040/2041/ test.c; mutate run c'
expect "a file is not named" "fails without a change.exit 1$" eval 'sed -i "s/2041/2040/" test.c; sed -i "s/, .test.c.,/,/; /^hand/d" mutants.toml; mutate run c'
cat > mutants.toml << 'END'
[odd]
mutate = ["box.py"]
files = ["box.py"]
skip = "^(?!check)"
test = { unit = "test -e pipe || mkfifo pipe; python3 box.py; exit $?" }
memory = 0.2
[odd.hand]
loop = ["box.py", "result = 0", "while True: pass"]
memory = ["box.py", "result = 0", "result = []\n    while len(result) < 500: result.append(bytearray(10**6))\n    while True: pass"]
syntax = ["box.py", "result = 0", "result = "]
spoil = ["box.py", "result = 0", "result = __import__('os').remove('box.py') or 0"]
slow = ["box.py", "result = 0", "result = __import__('time').sleep(0 if __import__('os').path.exists('slept') else 25) or open('slept', 'w').write('')"]
once = ["box.py", "result = 0", "result = __import__('os').system('test -e seen || ! touch seen')"]
END
JOBS=3 expect "a test leaves a pipe" "exit 0$" mutate run odd
expect "a loop ends" "timeout.box.py by hand: loop" cat "$MUTANTS"/odd/*.tsv
expect "a slow change is no timeout" "survived.box.py by hand: slow" cat "$MUTANTS"/odd/*.tsv
expect "memory is limited" "killed unit.box.py by hand: memory" cat "$MUTANTS"/odd/*.tsv
expect "a single failure does not count" "survived.box.py by hand: once" cat "$MUTANTS"/odd/*.tsv
expect "bad syntax" "invalid.box.py by hand: syntax" cat "$MUTANTS"/odd/*.tsv
one() { printf '[one]\nmutate = ["box.c"]\nfiles = ["box.c", "test.c"]\nskip = "^(?!check)"\n%s\n' "$1" > mutants.toml; rm -rf "$MUTANTS"; mutate run one && mutate record one; }
expect "same fails" "same fails.*exit 1$" one $'same = "cat typo"\ntest.a = "true"'
expect "the file is not built" "changed the program.exit 1$" one $'same = "cat test.c"\ntest.a = "true"'
expect "no mutants" "no mutants in box.c.exit 1$" one $'items = "typo"\ntest.a = "true"'
expect "none is drawn" "no mutants in box.c.exit 1$" one $'share = 0.0\ntest.a = "true"'
expect "none builds" "reached the tests.exit 1$" one $'build = "grep -q \\"n > 8\\" box.c"\ntest.a = "true"'
expect "own names no stage" "own names stages.*exit 1$" one $'own.b = ["test.c"]\ntest.a = "true"'
expect "a stale object" "survived" one $'build = "if test -e incremental; then false; else grep -q \\"n > 8\\" box.c || test -e once || ! mkdir incremental once || false; fi"\ntest.a = "true"'
expect "same prints much" "survived" one $'same = "cat box.c; seq 20000"\ntest.a = "true"'
expect "a mutant spoils its copy" "no longer passes.*exit 1$" one 'test.a = "test ! -e spoiled && { grep -q \"n > 8\" box.c || ! touch spoiled; }"'
expect "and its outcomes do not count" "have not run.*exit 1$" mutate record one
((status == 0)) || verdict=FAIL
echo $verdict
[[ $verdict == PASS ]]
