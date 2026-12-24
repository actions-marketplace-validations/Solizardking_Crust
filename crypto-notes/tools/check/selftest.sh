#!/usr/bin/env bash
# Plants faults, and fails unless each is refused. Parts whose tools are absent print SKIP, and the last line is INCOMPLETE.
set -u
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d) && trap 'rm -rf "$work"' EXIT
mkdir -p "$work/notes" && cp -r "$here/selftest" "$work/notes/toy" && ln -s "$here/.." "$work/tools" && cd "$work/notes/toy" || exit
status=0 verdict=PASS
skip() { echo "SKIP $1"; verdict=INCOMPLETE; }

# expect WHAT PATTERN COMMAND...: the output, followed by the exit code, matches the pattern.
expect() {
    local what=$1 pattern=$2 out
    shift 2
    out=$("$@" 2>&1; echo "exit $?")
    if [[ $out =~ $pattern ]]; then echo "ok    $what"; else echo "FAIL  $what"; tail -n 20 <<< "$out"; status=1; fi
}
# level BODY [ARGUMENT...]: a check.sh whose level quick has this body.
level() {
    printf '#!/usr/bin/env bash\n# usage\n. ../../tools/check/lib.sh\nhalf() { false; true; }\nquick() {\n%s\n}\ncheck "$@"\n' "$1" > check.sh
    shift
    bash check.sh "$@"
}
n=$'\n'

expect "a stage passes" "^PASS tests [0-9]+ .0 processor-s, 0.0 GB.${n}PASS${n}exit 0$" level "stage tests sh true"
expect "time and memory are measured" "PASS tests [0-9]+ .[1-9] processor-s, 0.[2-9] GB" level "stage tests python3 python3 -c 'import time; b = b\"1\" * 300000000; [0 for _ in iter(lambda: time.process_time() < 2, False)]'"
expect "a stage fails" "FAIL${n}exit 1$" level "stage tests sh false; stage build sh true"
expect "an early command fails" "FAIL${n}exit 1$" level "stage tests sh half"
expect "a stage fails in a subshell" "FAIL${n}exit 1$" level "(stage tests sh false); stage build sh true"
expect "set -e is off" "left of.*FAIL${n}exit 1$" level "stage tests sh half || true"
expect "a substitution fails" "FAIL${n}exit 1$" level "stage tests sh eval 'x=\$(false; echo)'"
expect "a mistyped stage" "outside a stage.*FAIL${n}exit 1$" level "stage tests sh true; stgae build sh true"
expect "a level exits" "did not end.*FAIL${n}exit 1$" level "stage tests sh true; exit 0"
expect "no command" "no command.*FAIL${n}exit 1$" level "stage tests false"
expect "exit code 77" "SKIP tests.*INCOMPLETE" level "stage tests sh exit 77"
expect "a pipe fails" "FAIL${n}exit 1$" level "stage tests sh eval 'false | cat'"
expect "a tool is missing" "needs no-such-tool.*INCOMPLETE${n}exit 1$" level "stage tests no-such-tool true"
expect "a variable is not set" "needs .UNSET.*INCOMPLETE" level "stage kernels '\$UNSET' true"
expect "an earlier stage failed" "SKIP audit.*FAIL${n}exit 1$" level "stage build sh false; stage audit =build true"
expect "a command skips a part" "SKIP tests.*INCOMPLETE" level "stage tests sh echo skipped: arm"
expect "Go skips a test" "SKIP tests.*INCOMPLETE" level "stage tests sh echo '    --- SKIP: TestA'"
expect "cargo ignores tests" "GB, 2 tests ignored.*PASS" level "stage tests sh echo 'test result: ok. 1 passed; 0 failed; 2 ignored; 0 measured'"
expect "no stage runs" "^INCOMPLETE" level ":"
expect "stages are chosen" "SKIP build.*INCOMPLETE" eval 'ONLY=tests level "stage tests sh true; stage build sh true"'
expect "the choice stays here" "PASS.exit 0$" eval 'ONLY=tests level "stage tests sh sh -c \"test -z \\\$ONLY\""'
expect "an unknown stage" "wrong name.*FAIL${n}exit 1$" level "stage lint sh true"
expect "an unknown level" "^usage${n}exit 2$" level "stage tests sh true" full
expect "flags from outside" "PASS${n}exit 0$" eval 'RUSTFLAGS=-O level "stage tests sh test -z \${RUSTFLAGS:-}"'
expect "generated output differs" "FAIL${n}exit 1$" level "stage generated sh same read.c echo"

record() { python3 ../../tools/check/record.py "$@"; }
level "stage tests sh echo COUNT 3 vectors" quick --record > /dev/null
expect "the check is recorded" "record: check.*PASS tests [^P]+GB..    3 vectors.*PASS" cat results/check-quick.txt
both="stage tests sh echo 3 vectors; stage build sh true"
expect "a stage in the background" "FAIL${n}exit 1$" level "stage build sh true; stage tests sh eval 'sleep 1; false' &"
expect "a part is recorded" "SKIP build.*INCOMPLETE" eval 'ONLY=tests level "$both" quick --record; cat results/check-quick.txt'
expect "parts add up" "tests [^P]+earlier run..    3 vectors.PASS build.*PASS" eval 'ONLY=build level "$both" quick --record; cat results/check-quick.txt'
rm results/check-quick.txt
for part in tests build; do ONLY=$part level "$both" quick --record > /dev/null; mv results/check-quick.txt "$work/$part"; done
expect "parts from two machines join" "tests.*machine 1..    3 vectors.PASS build.*machine 2.*PASS" eval 'record join results/check-quick.txt $work/{tests,build}; cat results/check-quick.txt'
expect "a failure wins" "^FAIL" eval 'sed -i "s/^SKIP tests/FAIL tests/" $work/build; record join $work/all $work/{tests,build}'
expect "parts from other files" "other files.exit 1$" eval 'sed -i "s/^files: ./files: x/" $work/build; record join $work/all $work/{tests,build}'
expect "records are not carried over" "SKIP records.*INCOMPLETE" eval 'level "$both; stage records sh true" quick --record; ONLY=build level "$both; stage records sh true" quick --record'
expect "but not after a change" "SKIP tests.*INCOMPLETE" eval 'ONLY=build level "$both; :" quick --record'
record write timing results/t.txt PASS read.c src <<< body
expect "a record holds" "t.txt holds.*exit 0$" record check t
expect "a record is missing" "u.txt is missing.*exit 1$" record check u
expect "a comment changes" "exit 0$" eval 'echo "// more" >> read.c; record check'
expect "code changes" "other files.*exit 1$" eval 'sed -i s/calloc.4/calloc\(5/ read.c; record check'
cp "$here/selftest/read.c" .
expect "a string changes" "other files.*exit 1$" eval 'sed -i "s|\"bug!\", 4|\"bug!//\", 4|" read.c; record check'
cp "$here/selftest/read.c" .
same() { printf "$2" > "a.$1"; printf "$3" > "b.$1"; [[ $(mv "a.$1" "x.$1"; record hash x.$1) == $(mv "b.$1" "x.$1"; record hash x.$1) ]]; echo $?; rm "x.$1"; }
expect "comments do not count" "^0.0.0.0.0" eval 'same c "a /* 1 */ + b;" "// x\na + b;\n"; same rs "/// a\nf" "/// b\n\nf"; same py "a\n# 1\nb" "a\n\nb # 2"; same lean "/-- a -/\nx" "x -- b"; same S " nop # a" " nop"'
expect "the encoding of Python counts" "^1" same py "#!a\n# coding: ascii\nb" "#!a\n# coding: latin-1\nb"
expect "what tools read counts" "^1.1.1.1.1.1.1.1.1" eval 'same c "// \\\\\na" "// \\\\\nb"; same rs "/// ~~~\n/// a" "/// ~~~\n/// b"; same rs "/* /* */ \" */ a //\"" "/* /* */ \" */ b //\""; same lean "/-- a -/ #guard_msgs" "/-- b -/ #guard_msgs"; same S "\n# define a" "\n# define b"; same S " mov x0, # 1" " mov x0, # 2"; same go "// a" "// b"; same rs "\"a\n\nb\"" "\"a\nb\""; same md a b'
expect "a link to a folder" "link to a folder.*exit 1$" eval 'ln -s ../fuzz src/link; record check'
rm src/link
expect "the files change during a run" "changed during.*FAIL.exit 1$" level "stage tests sh touch new" quick --record
rm new
expect "a file is added" "other files.*exit 1$" eval 'touch src/new.rs; record check'
rm src/new.rs
expect "a record of a failure" "verdict FAIL.*exit 1$" eval 'record write fuzz results/f.txt FAIL read.c <<< body; record check'

expect "an ignored file is added" "exit 0$" eval 'rm results/f.txt; echo new.rs > .gitignore; touch src/new.rs; record check'
rm src/new.rs .gitignore

text() { python3 ../../tools/check/text.py "$@"; }
printf '# toy: a toy\n\nBy Claude.\n\n[a](read.c) [b](SOUNDNESS.md#chain)\n' > README.md
echo '## Chain' > SOUNDNESS.md
expect "the pages are in form" "2 links.exit 0$" text
expect "a link to no file" "write.c does not exist.*exit 1$" eval 'echo "[c](write.c)" > more.md; text'
expect "a link to no heading" "not a heading.*exit 1$" eval 'echo "[c](README.md#none)" > more.md; text'
expect "a page is left out" "exit 0$" text '!more.md'
expect "a section is left out" "exit 0$" eval 'printf "## a\n[c](b)\n## c\n" > more.md; text "!more.md#a"'
expect "but not the next" "exit 1$" eval 'echo "[c](b)" >> more.md; text "!more.md#a"'
rm more.md
expect "vectors without a source" "vectors has no README.*exit 1$" eval 'mkdir vectors; touch vectors/a; text'
rm -r vectors
expect "no byline" "byline.*exit 1$" eval 'sed -i /By/d README.md; text'

# slips FILE TEXT: what scripts.py says of a folder with this file alone.
slips() { mkdir "$work/one" && (cd "$work/one" && printf '%s\n' "$2" > "$1" && python3 "$here/scripts.py"); local code=$?; rm -r "$work/one"; return $code; }
refused() { expect "scripts: $3" "^$2:1: $1: .*exit 1$" slips "$2" "$3"; }
allowed() { expect "scripts: ${2%%$n*}" "^COUNT 1 .*exit 0$" slips "$1" "$2"; }
refused quote a.sh 'rm -r $d'
refused quote a.sh 'x=$(cd $1 && pwd)'
refused quote a.sh 'if true; then A=1 mv a ${b}.c; fi'
refused quote a.sh "trap 'rm -r \$d' EXIT"
refused quote a.sh 'trap "rm -r $d" EXIT'
refused empty a.sh 'rm -r "$1/d"'
refused empty a.sh 'd=$1; rm "$d"/*'
refused cd a.sh 'cd "$1"; make'
refused cd a.sh '(cd build; make)'
refused cd a.sh 'd=$(mktemp -d)'
refused tmp a.sh 'date > /tmp''/out'
refused pipe a.sh 'set -e; make | tee log'
refused status a.sh 'make; echo $(date) $?'
refused quote a.sh 'function f { /bin/rm $d; }'
refused quote a.sh "echo \$'it\\'s'; env rm \$d; cat<<'E-1'"
refused quote a.sh 'nice -n 5 rm $d'
refused empty a.sh 'rm -f -r "$1/d"'
refused cd a.sh 'set -- -e; cd "$1"; : check/lib.sh'
refused cd a.sh 'set -e; local d=$(mktemp -d)'
refused pipe a.sh 'set -e; (make | tee log)'
refused pipe a.sh $'build() { make | tee log; }\nset -e\nbuild'
refused shell a.py 'run(f"rm -r {d}", shell=True)'
refused shell a.py 'run(["sh", "-c", "cd %s; make" % d])'
refused shell a.cpp 'int a = system(("rm " + d).c_str());'
refused status a.py 'subprocess.run(["make"])'
refused status a.py 'os.system("make")'
refused tmp a.py 'open("/tmp''/out", "w")'
refused cd a.sh 'set -e; set +e; cd "$1"'
refused cd a.sh 'set +o errexit; cd "$1"'
refused cd a.sh '(set -e; true); cd build; make'
refused empty a.sh 'rm -r "$1/d"; set -eu'
refused empty a.sh 'rm -r "$d"/*; d=$(mktemp -d) || exit'
refused pipe a.sh 'set -e; make | tee "log-$(date +%F)"'
refused quote a.sh 'RM="rm -r"; $RM $d'
refused shell a.sh 'sh -c "cd $d && make"'
refused shell a.sh 'c="rm -r $d"; eval "$c"'
refused shell a.py 'c = f"rm -r {d}"; run(c, shell=True)'
refused make Makefile 'clean: ; rm -rf $(OUT)/o'
refused make Makefile 'clean: ; $(RM) $(OUT)/*'
allowed Makefile $'A = -O2 \\\n\t-Wall\nSHELL := bash -e\na:\n\t./a; ./b'
refused quote Makefile 'a: ; for f in a b; do rm $$f || exit; done'
refused cd Makefile 'a: ; cd $(OUT); make'
refused status Makefile 'a: ; for c in a b; do $$c; done'
refused status Makefile 'a: ; ./test; echo done'
refused status Makefile 'a: ; -./test'
refused pipe a.mk 'a: ; ./test | tee log'
allowed Makefile "ifneq (\$(words \$(OUT)),1)$n\$(error OUT)${n}endif${n}a:$n"$'\trm -rf $(OUT) && cd $(OUT) && for c in a b; do $$c || exit; done; ./a || { ./b; exit 1; }\n\tset -e; ./a; ./b'
allowed a.sh 'set +e; make; set -e; cd "$1"; sh -c "cd \"\$1\"" x "$d"'
allowed a.sh 'cd "$(dirname "$0")/.."; cd "$1" || exit; d=$(mktemp -d) && rm -r "$d"/* "${1:?}/a" a$$ # rm $d'
allowed a.sh 'set -euo pipefail; cd "$1"; rm -r "$1/d"; make | tee log; echo "rm $d" ${TMPDIR:-/tmp/a}'
allowed a.sh "cat << E${n}rm \$d${n}E"
allowed a.sh 'make; echo $? $(date); a=$(make) b=$?; a=$(make; echo $?)'
allowed a.sh "x=\$(echo # it's${n})"
allowed a.sh 'rm $files # safe: a list of names'
allowed a.py 'subprocess.run(f"rm {shlex.quote(d)} a{n:d}", shell=True, check=True)'
allowed a.c 'int a = system("rm a"); // system(b)'
expect "scripts: a reason is needed" "exit 1$" slips a.sh 'rm $files # safe:'
expect "scripts: the stage text runs them" "quote.*FAIL.exit 1$" eval 'echo "rm \$a" > a.sh; printf "# toy: a\n\nBy Claude.\n" > README.md; level "stage text python3 text"'
rm a.sh
expect "scripts: these tools" "exit 0$" env -C "$here/.." python3 check/scripts.py

dynamic() { python3 ../../tools/check/dynamic.py "$@"; }
expect "sanitize: C passes" "sanitizer: 1.*PASS" dynamic sanitize c read.c -- sh -c 'cc $SANITIZE read.c -o read && ./read'
expect "sanitize: C reads too far" "heap-buffer-overflow.*exit 1$" dynamic sanitize c read.c -- sh -c 'cc $SANITIZE read.c -o read && ./read 1'
expect "sanitize: a failure is ignored" "exit 1$" dynamic sanitize c read.c -- sh -c 'cc $SANITIZE read.c -o read && ./read 1; true'
expect "sanitize: undefined behaviour is ignored" "reports: 1.*exit 1$" dynamic sanitize c read.c -- sh -c 'echo "int main(int n) { return n << 40; }" | cc $SANITIZE -w -xc - && ./a.out 2> /dev/null; true'
expect "sanitize: a leak" "LeakSanitizer.*exit 1$" dynamic sanitize c read.c -- sh -c 'sed s/free// read.c | cc $SANITIZE -xc - && ./a.out'
expect "sanitize: a file is not named" "exit 1$" dynamic sanitize c src -- sh -c 'cc $SANITIZE read.c -o read && ./read'
expect "sanitize: the flags are left out" "sanitizer: 0.*exit 1$" dynamic sanitize c read.c -- sh -c 'cc read.c -o read && ./read 1'
if command -v cargo > /dev/null; then
    expect "sanitize: Rust passes" "1 passed.*PASS" dynamic sanitize rust src Cargo.toml -- cargo test --release --tests inside
    expect "sanitize: Rust reads too far" "heap-buffer-overflow.*exit 1$" dynamic sanitize rust src Cargo.toml -- cargo test --release --tests beyond
    expect "sanitize: no test runs" "exit 1$" dynamic sanitize rust src Cargo.toml -- cargo test --release --tests none
else skip "Rust under the sanitizer"; fi
if ! dynamic miri rust src Cargo.toml -- true 2>&1 | grep -q ^SKIP; then
    expect "miri passes" "tests passed: 1.*PASS" dynamic miri rust src Cargo.toml -- cargo miri test --lib inside
    expect "miri: reads too far" "Undefined Behavior.*exit 1$" dynamic miri rust src Cargo.toml -- cargo miri test --lib beyond
    expect "miri: no test runs" "tests passed: 0.*exit 1$" dynamic miri rust src Cargo.toml -- cargo miri test --lib none
    expect "miri: plain cargo" "exit 1$" dynamic miri rust src Cargo.toml -- cargo test --lib inside
else skip Miri; fi
if clang -fsanitize=fuzzer -xc - -o /dev/null <<< "int LLVMFuzzerTestOneInput() { return 0; }" 2> /dev/null; then
    expect "fuzz: C passes" "read.5.0.[0-9]+.*PASS" dynamic fuzz c read.c --seconds 5 -- sh -c '$FUZZ_CC -DFUZZ=0 read.c -o $OUT/read'
    expect "fuzz: C finds the input" "heap-buffer-overflow.*exit 1$" dynamic fuzz c read.c -- sh -c '$FUZZ_CC -DFUZZ=1 read.c -o $OUT/read'
    expect "fuzz: an empty target" "exit 1$" dynamic fuzz c read.c --seconds 1 -- sh -c 'echo "int LLVMFuzzerTestOneInput() { return 0; }" | $FUZZ_CC -xc - -o $OUT/a'
    expect "fuzz: no sanitizer" "exit 1$" dynamic fuzz c read.c --seconds 1 -- sh -c 'clang -fsanitize=fuzzer -DFUZZ=0 read.c -o $OUT/a'
    expect "fuzz: seeds for no target" "no target for.*exit 1$" dynamic fuzz c read.c -- sh -c 'mkdir $SEEDS/b'
    expect "fuzz: no target" "exit 1$" dynamic fuzz c read.c -- true
else skip "fuzzing of C"; fi
if command -v cargo-fuzz > /dev/null; then
    expect "fuzz: Rust passes" "last.5.0.[0-9]+.*PASS" dynamic fuzz rust src Cargo.toml fuzz --seconds 5 -- cargo fuzz build
    expect "fuzz: Rust finds the input" "heap-buffer-overflow.*exit 1$" eval 'PLANT=1 dynamic fuzz rust src Cargo.toml fuzz -- cargo fuzz build'
else skip "fuzzing of Rust"; fi
((status == 0)) || verdict=FAIL
echo $verdict
[[ $verdict == PASS ]]
