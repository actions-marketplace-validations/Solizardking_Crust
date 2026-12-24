/* controls.c: small functions whose behaviour is known, to test the test.
 * Each reads a secret of 48 bytes and runs for about 5,000 cycles. */
#include <string.h>
#include "ct.h"

typedef uint64_t u64;

#if defined(__x86_64__)
#define fence() __asm__ volatile("lfence" ::: "memory")
#define load_xor(a, p) __asm__("xor %1,%0" : "+r"(a) : "m"(*(const u64 *)(p))) /* not a plain load, see below */
#else
#define fence() __asm__ volatile("dsb ish\n\tisb" ::: "memory")
#define load_xor(a, p) ({ u64 w_; memcpy(&w_, p, 8); a ^= w_; })
#endif

/* Arithmetic in registers: nothing to find. */
static inline u64 mix(const uint8_t *k, int rounds) {
    u64 a = 1, b = 2, c = 3;
    for (int i = 0; i < 48; i += 24) {
        load_xor(a, k + i);
        load_xor(b, k + i + 8);
        load_xor(c, k + i + 16);
    }
    for (int i = 0; i < rounds; i++) _Pragma("GCC unroll 25") for (int j = 0; j < 25; j++) {
        a = a * b + c, b += a, c ^= a;
        __asm__ volatile("" : "+r"(a), "+r"(b), "+r"(c));
    }
    return a;
}
static int finish(uint8_t *out, u64 a, const uint8_t *k) {
    memcpy(out, k, 48);
    memcpy(out + 48, &a, 8);
    return 0;
}
static int clean(const struct ct_op *op, uint8_t *out, const uint8_t *k) {
    (void)op;
    return finish(out, mix(k, 40), k);
}

/* A branch on one bit of the secret, around four additions. */
static int branch(const struct ct_op *op, uint8_t *out, const uint8_t *k) {
    (void)op;
    u64 a = mix(k, 20);
    if (k[47] & 1) _Pragma("GCC unroll 4") for (int i = 0; i < 4; i++) {
        a += a;
        __asm__ volatile("" : "+r"(a));
    }
    return finish(out, a ^ mix(k, 20), k);
}

/* A branch that one secret in 32 takes (one value of a digit of five bits), around 300 cycles. */
static int branch_rare(const struct ct_op *op, uint8_t *out, const uint8_t *k) {
    (void)op;
    u64 a = mix(k, 20);
    if ((k[22] & 31) == 22) for (int i = 0; i < 100; i++) {
        a *= 0x2545f491;
        __asm__ volatile("" : "+r"(a));
    }
    return finish(out, a ^ mix(k, 20), k);
}

/* One load whose address depends on one byte of the secret.  op->len is
 * the distance between entries: 4,160 bytes spread the table over 1 MiB, and 8
 * bytes make a table of 2 KiB that is read whole first, as a cache-resident
 * S-box would be.  The second kind leaks to an observer of the cache, but
 * hardly through the time of the call: this test may well miss it. */
#ifdef __APPLE__ /* a larger first-level cache and larger pages: all entries in one set */
#define FAR 16384
#else
#define FAR 4160
#endif
static uint8_t table[256 * FAR] __attribute__((aligned(4096)));
static int lookup(const struct ct_op *op, uint8_t *out, const uint8_t *k) {
    u64 a = 0;
    for (int j = 0; j < 2048; j += 64) a += *(volatile uint8_t *)(table + j);
    a += mix(k, 20);
    fence();
    a += *(volatile uint8_t *)(table + k[47] * op->len);
    fence();
    return finish(out, a ^ mix(k, 20), k);
}

#if defined(__x86_64__)
/* Twelve words are multiplied by a constant, stored on the stack and read back
 * some 250 instructions later, 80 times.  Zero words stay zero and random words
 * change.  No branch or address depends on them.  With plain loads the time
 * depends on the words on some processors; with an index
 * register in the address it was not seen to. */
#define RELOAD(name, index, gap)                                                                  \
    static int name(const struct ct_op *op, uint8_t *out, const uint8_t *k) {                     \
        (void)op;                                                                                 \
        u64 w[12], n = 80, a = 1, zero = 0;                                                       \
        memcpy(w, k, 48);                                                                         \
        memcpy(w + 6, k, 48);                                                                     \
        __asm__ volatile(".p2align 6\n1:\t.irp i,0,8,16,24,32,40,48,56,64,72,80,88\n"            \
                         "\tmov \\i(%2" index "),%%rax\n\timul $0x2545f491,%%rax,%%rax\n"         \
                         "\tmov %%rax,\\i(%2)\n\t.endr\n"                                         \
                         "\t.rept " #gap "\n\tadd %3,%1\n\tnop\n\tnop\n\t.endr\n\tdec %0\n\tjnz 1b" \
                         : "+r"(n), "+r"(a) : "r"(w), "r"(zero) : "rax", "memory");               \
        __asm__ volatile("xor (%1),%0\n\txor 88(%1),%0" : "+r"(a) : "r"(w) : "memory");           \
        return finish(out, a, k);                                                                 \
    }
RELOAD(reload_plain, "", 70)
RELOAD(reload_indexed, ",%3", 70)

/* 43 words of 47 bits are cut from the secret and read by one load that steps by eight bytes and lies at offset 0 modulo 1024.
 * No address depends on them.  A data-dependent prefetcher that has been trained for this offset (train.h) follows them,
 * and its work delays the chain of loads at fixed places on other pages that comes after each pass. */
static int stride(const struct ct_op *op, uint8_t *out, const uint8_t *k) {
    (void)op;
    u64 w[64] __attribute__((aligned(64))) = {0}, a = 0;
    for (int i = 0; i < 43; i++) memcpy(w + i, k + i, 6), w[i] &= 0x7fffffffffff;
    a = mix(k, 20);
    for (int pass = 0; pass < 4; pass++) {
        u64 *p = w, n = 43, x;
        __asm__ volatile("jmp 1f\n\t.p2align 10\n1:\tmov (%1),%3\n\txor %3,%0\n\timul $0x2545f491,%0,%0\n\tadd $8,%1\n\tdec %2\n\tjnz 1b"
                         : "+r"(a), "+r"(p), "+r"(n), "=&r"(x)::"memory");
        for (int i = 0, at = 0; i < 32; i++) at = (at + 37 * FAR + *(volatile uint8_t *)(table + at) - 1) % (256 * FAR);
    }
    return finish(out, a ^ mix(k, 20), k);
}
#endif

#define OP(name, f, len) {"-", name, "Key:48", 56, 0, 0, NULL, f, NULL, len}
static const struct ct_op ops[] = {
    OP("clean", clean, 0),
    OP("branch", branch, 0),
    OP("branch_rare", branch_rare, 0),
    OP("lookup_large", lookup, FAR),
    OP("lookup_small", lookup, 8),
#if defined(__x86_64__)
    OP("reload_plain", reload_plain, 0),
    OP("reload_indexed", reload_indexed, 0),
    OP("stride", stride, 0),
#endif
};
static struct ct_lib lib = {CT_ABI, "control", sizeof ops / sizeof *ops, ops};

/* "controls.so:no-reload" offers the first five only. */
const struct ct_lib *ct_open(const char *arg) {
    if (!strcmp(arg, "no-reload")) lib.n_ops = 5;
    memset(table, 1, sizeof table); /* real pages, not the shared zero page */
    return &lib;
}
