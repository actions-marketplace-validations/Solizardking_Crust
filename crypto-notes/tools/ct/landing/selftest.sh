#!/bin/sh
# Each planted call must get the report that its name begins with; where the processor enforces pads, it must agree with the steps.
# signed_other must stop where pointers are authenticated. RUN names an emulator in place of the processor.
cd "$(dirname "$0")"
[ "$(uname)" = Linux ] || { echo "SKIP: Linux only"; exit 0; }
make -s || exit 2
judge() { awk -v free=$1 '
    function close_() { if (name && got != want) { print "wrong: " name " got " got; bad = 1 } }
    /authenticated/ { signs = 1 }
    /^SKIP/ { print; n = 99; exit }
    /^(ok|FAIL)/ { close_(); name = want = $4; sub(/_.*/, "", want); if (want == "signed") want = /authenticated/ ? "status" : "unpaired"; if (want == free) want = "ok"; got = $1 == "ok" ? "ok" : ""; n++; next }
    /^ / && !/empty/ { got = got $1; sub(/:/, "", got) }
    /^[0-9]/ { close_(); print n " plants" (signs ? ", pointers authenticated" : "") }
    END { if (n < 10) print "wrong: too few"; exit bad || n < 10 }'; }
bad=0
python3 landing.py step ../build/land_plants.so | judge none || bad=1
python3 landing.py real ../build/land_plants.so --run "$RUN" | judge unpaired | sed 's/^SKIP/not on the processor:/' | tee ../build/log; ! grep -q wrong ../build/log || bad=1
for how in "step --run=" "real --run=$RUN"; do
    python3 landing.py ${how%% *} "${how#* }" --program -- ../build/land_program | grep -v accepted | xargs |
        grep -Eq '^SKIP|^FAIL [^:]*: [a-z0-9, ]* nopad: nopad_entry .from last_case.[0-9]+. 1 op' || { echo "wrong: program, $how"; bad=1; }
done
[ "$(python3 landing.py read ../build/land_plants.o --marks '' | cut -d' ' -f3- | head -n -1)" = "no pad in nopad_entry" ] || { echo "wrong: read"; bad=1; }
python3 landing.py read ../build/land_plants.o --only ok_ --marks 'IBT BTI' | grep -q "marked ''" || { echo "wrong: marks"; bad=1; }
for name in 4 3; do  # the linker ignores a note whose name has another size than 4
    printf '.text\n.globl f\nf: .long 0\n.section .note.gnu.property,"a",%%note\n.p2align 3\n.long %s, 16, 5\n.asciz "GNU"\n.long %s, 4, 3, 0\n' \
        $name $([ "$(uname -m)" = x86_64 ] && echo 0xc0000002 || echo 0xc0000000) | as -o ../build/land_note.o
    [ $(python3 landing.py read ../build/land_note.o --marks 'IBT SHSTK BTI PAC' | grep -c marked) = $((4 - name)) ] || { echo "wrong: note $name"; bad=1; }
done
[ $bad = 0 ] && echo PASS || echo FAIL; exit $bad
