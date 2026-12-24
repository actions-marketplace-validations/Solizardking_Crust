/* An adapter for C and for raw machine code (raw.S, linked as raw.bin).  The operations named leak_ leak on purpose. */
#include <string.h>
#include "ct.h"

/* A tag of 32 bytes is compared with a guess.  prepare builds the cases from the secret tag. */
static void guess(const struct ct_op *op, uint8_t *work, uint8_t *secret, const uint8_t *in) {
    (void)op;
    memcpy(work, in + 1, 64), memset(secret, 1, 32);
    if (in[0]) memcpy(work + 32, work, 32);
    work[63] ^= in[0] == 2;
}
static int compare(const struct ct_op *op, uint8_t *out, const uint8_t *w) {
    (void)op;
    unsigned d = 0;
    for (int i = 0; i < 32; i++) d |= w[i] ^ w[32 + i];
    *out = (d - 1) >> 8 & 1;
    return 0;
}
static int leak_compare(const struct ct_op *op, uint8_t *out, const uint8_t *w) {
    (void)op;
    int i = 0;
    while (i < 32 && w[i] == w[32 + i]) i++;
    *out = i == 32;
    return 0;
}

extern const uint8_t raw[];
static int call(const struct ct_op *op, uint8_t *out, const uint8_t *w) {
    return ((int (*)(uint8_t *, const uint8_t *))(raw + op->len))(out, w);
}

static const struct ct_op ops[] = {
    {"c", "compare", "Case:random|equal|last,Tag:32,guess:32", 1, 0, 64, guess, compare, 0, 0},
    {"c", "leak_compare", "Case:random|equal|last,Tag:32,guess:32", 1, 0, 64, guess, leak_compare, 0, 0},
    {"raw", "square", "X:8", 8, 0, 0, 0, call, 0, 0},
    {"raw", "leak_square", "X:8", 8, 0, 0, 0, call, 0, 64},
};
static const struct ct_lib lib = {CT_ABI, "example", sizeof ops / sizeof *ops, ops};
const struct ct_lib *ct_open(const char *arg) { (void)arg; return &lib; }
