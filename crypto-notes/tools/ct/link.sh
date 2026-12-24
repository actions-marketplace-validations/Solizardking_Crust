#!/bin/bash
# link.sh OUT NAME FILE|FLAG...: links an adapter with the code under test eight times, as OUT/0/NAME.so to OUT/7/NAME.so,
# each with other padding and another order of the files, so that no finding rests on one placement of the code.
# FILE is anything that $CC takes (.c .S .o .a, such as a Rust staticlib), or X.bin: raw machine code, which gets the symbol X, aligned to 64 bytes.
# run.py takes OUT/@/NAME.so for all eight links, and the other tools take it for the first.
set -e
here=$(cd "$(dirname "$0")" && pwd); out=$1; name=$2; shift 2; cc=${CC:-cc}
objects=(); rest=(); flags=(); o=$out/$name.o; rm -rf "$o"; mkdir -p "$o"
for x in "$@"; do case $x in *.c | *.S | *.s | *.bin | *.o) ;; -l* | -Wl,* | [!-]*) rest+=("$x") ;; *) rest+=("$x") flags+=("$x") ;; esac; done
if [ "${OS:-$(uname)}" = Darwin ]; then
    pad='.text\n.no_dead_strip pad\npad: .skip %d\n'; end=; link=(-Wl,-dead_strip,-undefined,dynamic_lookup,-u,_ct_open)
else
    pad='.section .text.pad,"axR",%%progbits\n.skip %d\n'; end='.section .note.GNU-stack,"",%progbits'; link=(-Wl,-z,now,--gc-sections,-Bsymbolic,-u,ct_open)
fi
for x in "$@"; do
    b=$o/${#objects[@]}.o
    case $x in
    *.bin) s=$([ -n "$end" ] || echo _)$(basename "$x" .bin)
        printf '%s\n' .text ".globl $s" '.p2align 6' "$s: .incbin \"$x\"" "$end" | $cc -c -x assembler -o "$b" - ;;
    *.c | *.S | *.s) $cc -O2 -g -fPIC -fvisibility=hidden -I"$here" "${flags[@]}" -c -o "$b" "$x" ;;
    *.o) b=$x ;;
    *) continue ;;
    esac
    objects+=("$b")
done
for i in 0 1 2 3 4 5 6 7; do
    mkdir -p "$out/$i"
    { printf "$pad" $((16 * i * i + 16)); echo "$end"; } | $cc -c -x assembler -o "$o/pad.o" -
    order=$(python3 -c 'import random, sys; a = sys.argv[2:]; random.Random(sys.argv[1]).shuffle(a); print(*a)' $i "${objects[@]}")
    $cc -shared -o "$out/$i/$name.so" "$o/pad.o" $order "${rest[@]}" "${link[@]}"
done
