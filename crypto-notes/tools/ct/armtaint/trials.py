#!/usr/bin/env python3
"""trials.py > trials.c: an adapter that tries the rules on registers.  Words are decoded, and each form that has a rule runs
four times on random values of which some bytes are secret.  armtaint.py reports "rule" if a byte left untainted follows a secret."""
import os, random, re, subprocess, tempfile
import rules

r, forms = random.Random(1), {}
KINDS = rules.ALU, rules.LANES, rules.PERMUTE, rules.TABLE, rules.COPY, rules.INSERT
register = lambda w: r.choice((4, 5, 6, 7, 31)[:5 - (w >> 16 & 1)])  # 31 is the zero register, where registers are general
# data processing on immediates, registers and vectors, and SVE: all values of the upper 22 bits
words = [w << 10 | register(w) << 5 | register(w) for w in range(1 << 22) if w >> 15 & 15 in (8, 9, 5, 13, 7, 15, 2)]
with tempfile.TemporaryDirectory() as d:
    subprocess.run([os.environ.get("CC", "cc"), "-c", "-x", "assembler", "-o", d + "/w.o", "-"], input="".join(f".inst {w}\n" for w in words), text=True, check=True)
    for pc, _, op, ops in rules.listing(d + "/w.o"):
        text = " ".join(ops)
        names = re.findall(r"\b[xwvqdshbz](\d+)", text)
        if all(n in "4567" for n in names) and not re.search(r"sp\b|\bp[1-9]", text) and op[:3] not in ("adr", "pac", "aut") and rules.guarded(op, ops)[0] in KINDS:
            form = op, re.sub(r"#\S+", "#", re.sub(r"\b([xwvqdshbz])\d+", r"\1", text)), len(set(names)) < len(names)
            forms.setdefault(form, []).append(words[pc // 4] | 31 << 10 if op in ("smulh", "umulh") and ops[0][0] == "x" else words[pc // 4])  # their unused field
tried = [w for v in forms.values() for w in r.choices(v, k=4)]
# next is Marsaglia's xorshift, with his seed
print(r'''/* %d forms */
#include <string.h>
#include "../ct.h"
enum { N = 304 * %d };
int trials(const struct ct_op *, uint8_t *, const uint8_t *);
__asm__(".arch armv8.6-a+sve2\n.macro T w\n ldp x4, x5, [x2]\n ldp x6, x7, [x2, #16]\n ldr x8, [x2, #32]\n add x2, x2, #48\n ld1 {v4.16b-v7.16b}, [x2]\n"
        ".irp i,4,5,6,7\n ldr z\\i, [x2, #\\i - 4, mul vl]\n .endr\n add x2, x2, #256\n"
        "msr nzcv, x8\n msr fpsr, xzr\n .inst \\w\n mrs x8, nzcv\n mrs x8, fpsr\n .irp i,4,5,6,7\n mov x8, x\\i\n .endr\n"
        "mov v0.16b, v4.16b\n mov v0.16b, v5.16b\n mov v0.16b, v6.16b\n mov v0.16b, v7.16b\n.endm\n"
        ".text\ntrials: ptrue p0.b\n ldp q0, q1, [x2, #48]\n stp q0, q1, [x1]\n"
%s        "mov x0, #0\n ret");
static uint64_t next(uint64_t *s) { return *s ^= *s << 13, *s ^= *s >> 7, *s ^= *s << 17; }
static void prepare(const struct ct_op *op, uint8_t *work, uint8_t *secret, const uint8_t *in) {
    uint64_t a = 1, b = 88172645463325252;
    (void)op, memcpy(&a, in, 7);
    for (int i = 0, share = 0; i < N; i++) {
        if (i %% 8 == 0) share = next(&b) %% 4; /* of eight bytes none, one in eight or all */
        work[i] = next(&a) >> 32, secret[i] = share == 3 || (share && next(&b) %% 8 == 0);
    }
}
static const struct ct_op op = {.set = "-", .name = "trials", .inputs = "Seed:7", .out_len = 32, .work_len = N, .prepare = prepare, .run = trials};
static const struct ct_lib lib = {CT_ABI, "trials", 1, &op};
const struct ct_lib *ct_open(const char *arg) { return (void)arg, &lib; }''' % (len(forms), len(tried), "".join(f'        "T {w:#x}\\n"\n' for w in tried)))
