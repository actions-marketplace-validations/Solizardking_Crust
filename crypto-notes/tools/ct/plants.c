/* plants.c: each function tests one part of the method.  Those named leak_ have to differ, the others to pass, and a number is a time in cycles (selftest.sh). */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <string.h>
#include "ct.h"

typedef uint64_t u64;
static u64 word(const uint8_t *w, int i) { u64 x; memcpy(&x, w + 8 * i, 8); return x; }
static void chain(u64 n) { /* 20 n cycles */
    u64 x = 1, y = 1;
#ifdef __x86_64__
    while (n--) __asm__ volatile(".rept 20\n\txor %1,%0\n\t.endr" : "+r"(x) : "r"(y));
#else
    while (n--) __asm__ volatile(".rept 20\n\teor %0,%0,%1\n\t.endr" : "+r"(x) : "r"(y));
#endif
}
static u64 hide(u64 x) { __asm__("" : "+r"(x)); return x; }
static u64 before = 1;
static int odd_link;
#define F(name, statement) static int name(const struct ct_op *op, uint8_t *out, const uint8_t *w) { statement; memcpy(out, w, op->out_len); return 0; }
F(cycles_4000, chain(200))
F(leak_second, chain(1 + !word(w, 1)))
F(leak_relation, chain(1 + (word(w, 0) == word(w, 1))))
F(leak_case, chain(1 + (w[8] == 2)))
F(leak_same, (chain(1 + (hide(word(w, 0) == before) & hide((before >> 28) - 3 < 12))), before = word(w, 0))) /* only after the same input */
F(leak_next, (chain(1 + (!before & !!word(w, 0))), before = word(w, 0)))  /* only in the call after */
F(leak_sign, chain(1 + (!word(w, 0) ^ odd_link)))                         /* slower in four links, faster in four */
F(leak_link, chain(1 + ((!word(w, 0)) & odd_link)))                       /* in four links of eight */
F(leak_late, chain(1 + 5 * (!word(w, 0) & !(++before % 17))))             /* one call in 17 */
F(marked_2400, (chain(80), ct_mark(), chain(120)))
F(public, chain(1 + (w[8] & 3)))
F(leak_ones, chain(1 + !~word(w, 0)))
static int records;
static void count(const struct ct_op *op, uint8_t *work, uint8_t *secret, const uint8_t *in) { (void)op, records++, memcpy(work, in, 8), memset(secret, 1, 8); }
F(leak_finer, chain(1 + (w[0] & (records == 256))))                       /* only on the table of the finer test */
F(accepted, chain(1 + !word(w, 0)))
#ifdef __x86_64__
F(leak_mxcsr, chain(1 + ((!word(w, 0)) & ~__builtin_ia32_stmxcsr() >> 5)))
#endif

#define OP(f, inputs, flags) {"-", #f, inputs, 8, flags, 0, 0, f, 0, 0}
static const struct ct_op ops[] = {
    OP(cycles_4000, "X:8", 0), OP(leak_second, "X:8,Y:8", 0), OP(leak_relation, "X:8,y:8", 0), OP(leak_case, "x:8,Case:a|b|c", 0),
    OP(leak_same, "X:8", 0), OP(leak_next, "X:8", 0), OP(leak_sign, "X:8", 0), OP(leak_link, "X:8", 0), OP(leak_late, "X:8", 0), OP(marked_2400, "X:8", 0),
    OP(public, "X:8,y:8", CT_VARIES), {"-", "public_fixed", "X:8,y=8", 8, 0, 0, 0, public, 0, 0}, {"-", "leak_public", "X:8,y:8", 8, 0, 0, 0, public, 0, 0},
    {"-", "leak_finer", "X:8", 8, 0, 8, count, leak_finer, 0, 0}, OP(leak_ones, "X:8", 0), OP(accepted, "X:8", 0),
#ifdef __x86_64__
    OP(leak_mxcsr, "X:8", 0),
#endif
};
static const struct ct_lib lib = {CT_ABI, "plant", sizeof ops / sizeof *ops, ops};

const struct ct_lib *ct_open(const char *arg) {
    Dl_info where;
    (void)arg;
    dladdr(&lib, &where);
    odd_link = strrchr(where.dli_fname, '/')[-1] & 1;
    return &lib;
}
