/* The adapter for plants.S. */
#include <pthread.h>
#include <sched.h>
#include <stdlib.h>
#include <unistd.h>
#include "../ct.h"
#ifdef __x86_64__
#define ALL X(ok_call) X(ok_notrack) X(ok_pointer) X(ok_here) X(ok_memory) X(nopad_entry) X(nopad_call) X(nopad_jump) X(unpaired_push) X(unpaired_far) X(unpaired_unwind) X(unpaired_after) X(status_trap)
#else
#define ALL X(ok_call) X(ok_signed) X(ok_veneer) X(ok_jump) X(nopad_entry) X(nopad_call) X(nopad_jump) X(nopad_veneer) X(unpaired_set) X(unpaired_unwind) X(unpaired_after) X(status_trap) X(signed_other)
#endif
typedef int f(const struct ct_op *, uint8_t *, const uint8_t *);
#define X(name) f name;
ALL
static int last_case(const struct ct_op *op, uint8_t *out, const uint8_t *w) {
    f *volatile to = w[0] == 2 ? nopad_entry : ok_call;
    return to(op, out, w);
}
static int order(const void *a, const void *b) { return *(const uint8_t *)a - *(const uint8_t *)b; }
static __attribute__((noinline)) int tail(void) { return getppid(), sched_yield(); }
static int left_twice(const struct ct_op *op, uint8_t *out, const uint8_t *w) { return tail() | ok_call(op, out, w); }
static int called_back(const struct ct_op *op, uint8_t *out, const uint8_t *w) {
    uint8_t x[8];
    for (int i = 0; i < 8; i++) x[i] = w[i];
    qsort(x, 8, 1, order);
    return ok_call(op, out, w) | (x[0] > x[7]);
}
#undef X
#define X(name) {"p", #name, "X:8", 1, 0, 0, 0, name, 0, 0},
static const struct ct_op ops[] = {ALL{"p", "ok_back", "X:8", 1, 0, 0, 0, called_back, 0, 0}, {"p", "ok_tail", "X:8", 1, 0, 0, 0, left_twice, 0, 0},
                                   {"p", "nopad_case", "Case:a|b|c,X:8", 1, 0, 0, 0, last_case, 0, 0}};
static const struct ct_lib lib = {CT_ABI, "plants", sizeof ops / sizeof *ops, ops};
const struct ct_lib *ct_open(const char *arg) { (void)arg; return &lib; }
#ifdef PROGRAM
static void *second(void *w) { return last_case(ops, 0, w), w; }
int main(void) {
    pthread_t t;
    return last_case(ops, 0, (uint8_t[]){0}) | pthread_create(&t, 0, second, (uint8_t[]){2}) | pthread_join(t, 0);
}
#endif
