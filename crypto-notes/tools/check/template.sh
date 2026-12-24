#!/usr/bin/env bash
# ./check.sh quick      pages, tests, generated files, vectors and stored records
# ./check.sh one        the smallest claim, from source
# ./check.sh full       sanitizers, Miri and fuzzing, then quick, then all proofs
# ./check.sh mutants    changes of the code against the tests
# ./check.sh timing     timing tests on this processor
# With --record after the level, the results are stored in results/. LEAN435 names an unpacked Lean 4.35 release.
cd "$(dirname "$0")" && . ../../tools/check/lib.sh

tests() { cd code && cargo test --locked --release; }
tables() {
    same bench/table.md python3 bench/table.py
}

quick() {
    stage text python3 text
    stage tests cargo tests
    stage generated python3 tables
    stage vectors cargo code/vectors.sh
    stage records python3 records mutants-code sanitize-code miri-code fuzz-code
}
one() {
    stage build lake env -C lean lake build Solution.Small
}
full() {
    stage sanitize/address cargo dynamic sanitize code code vectors -C code -- cargo test --locked --release --tests
    stage sanitize/miri cargo dynamic miri code code vectors -C code -- cargo miri test --locked --lib
    stage fuzz cargo-fuzz dynamic fuzz code code -C code -- cargo fuzz build
    quick
    stage build lake env -C lean lake build
    for name in audit basis lock replay controls; do stage $name =build proofs $name; done
    stage kernels '=build $LEAN435' proofs kernels
}
mutants() {
    stage mutants/code 'python3 cargo-mutants' mutate code
    stage records python3 records
}

check "$@"
