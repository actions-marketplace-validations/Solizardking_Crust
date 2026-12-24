#!/bin/bash
# forms.c has to give its result under the tool, with every step as the kernel's and its accesses as the pages show them.  Each change below has to be noticed.
cd "$(dirname "$0")"; b=$(realpath -m "${OUT:-../build}")
[ "$(uname -sm)" = "Linux x86_64" ] && grep -q avx512bw /proc/cpuinfo || { echo "SKIP x86-64 Linux with AVX-512 only"; exit 0; }
try() { # FOLDER OUT
    make -s -C $1 OUT="$2" && "$2/x86step-table" "$2/x86step-forms" $t/table || return 2
    local at=$(nm "$2/x86step-forms" | sed -nE 's/^0*(\w+) T ct_(begin|end)$/\2=0x\1/p; s/^0*(\w+) B buffer$/watch=0x\1/p')
    seen=$(timeout 300 "$2/x86step-count" table=$t/table kernel=1 tries=1 $at -- "$2/x86step-forms" 2>&1) || return $(($? == 124 ? 3 : 1))
    set -- $seen $("$2/x86step-forms"); [ $(($1 - $3)) -lt 20 ] && [ $7 -ge 60 ] && [ ${10} = ${11} ]
}
t=$(mktemp -d) || exit 1; trap 'rm -rf "$t"' EXIT; missed=0
try . "$b" || { echo "$seen"; echo FAIL; exit 1; }; echo "$seen" | head -n 1
refused() { "$b/x86step-count" table=$t/table "${@:3}" -- "$2" 2>&1 | grep -q "$1" || { echo "not refused: $1"; missed=1; }; }
never=begin=0x$(nm "$b/x86step-forms" | sed -n 's/ T abort$//p'); { cat "$b/x86step-forms"; echo; } > $t/other
refused 'before the first address' "$b/x86step-forms" $never end=1; refused 'another program' $t/other $never end=1
for x in 0x 12a 0x1g 18446744073709551616; do refused 'not a number' "$b/x86step-forms" begin=$x end=1; done
at=$(nm "$b/x86step-forms" | sed -nE 's/^0*(\w+) T ct_(begin|end)$/\2=0x\1/p')
for x in 'b code has changed' 's store to code' 'r code has changed'; do "$b/x86step-count" table=$t/table $at -- "$b/x86step-forms" $x 2>&1 | grep -q "${x#* }" || { echo "not refused: ${x#* }"; missed=1; }; done
"$b/x86step-count" table=$t/table $at -- "$b/x86step-forms" p > /dev/null 2>&1; [ $? = 139 ] || { echo "code not protected"; missed=1; }
while IFS='|' read -r file old new; do
    rm -rf "$t/ct"; mkdir -p $t/ct; cp -r . $t/ct/x86step; cp -r ../armstep $t/ct; x=$(< $file); [[ $x = *"$old"* ]] || { echo "not in $file: $old"; missed=1; }
    echo "${x/"$old"/"$new"}" > $t/ct/x86step/$file; rm -f "$t"/out/x86step-*; try $t/ct/x86step $t/out; [ $? = 1 ] || { echo "missed: $old"; missed=1; }
done << 'END'
step.h|c, z, c |c, z, z 
step.h|p, s ^ o,|p, s,
step.h|p = C.flags >> 10|p = C.flags >> 12
step.h| add $0x7f, %al| add $0, %al
step.h|offset += pc - (u64)slot|offset += 8 + pc - (u64)slot
step.h|C.x[RSP] += 8|C.x[RSP] += 16
step.h|a[a[0].kind != READS].at|a[0].at + 8
step.h|C.x[w->access[i].index] * w->access[i].scale|C.x[w->access[i].index]
step.h| + w->access[i].offset|
step.h|a[i].n = w->access[i].size|a[i].n = (w->access[i].size + 1) / 2
step.h|(w->repeated ? C.x[RCX] : 1)|1
step.h|w->mask ? mask_register(w->mask) : ~0ull|~0ull
step.h|a[i].at = base + |a[i].at = 
step.h|w->access[i].offset;|w->access[0].offset;
src/main.rs|CondWrite => 2|CondWrite => 1
src/main.rs|u.memory_size().size() }|u.memory_size().size().max(8) }
src/main.rs|as u8 - 1|as u8 - 1 ^ 2
END
[ $missed = 0 ] && echo PASS || echo FAIL; exit $missed
