/* main.c: linked statically with an adapter.
 *
 *   PROGRAM ARG                              lists the operations
 *   PROGRAM ARG SET OP TABLE PUBLIC SECRET   makes one call between the marks ct_begin and ct_end, on a stack of its own, with the
 *                                            public bytes of record PUBLIC and the secret bytes of record SECRET (-1: zeros) */
#define CT_STATIC
#include "../load.h"

static uint8_t stack[8 << 20] __attribute__((aligned(4096)));
/* between calls f(op, out, in) with all other registers cleared; taint.c reads area at ct_begin. */
int between(void *area, void *f, const void *op, void *out, const void *in, void *top);
__attribute__((used)) static uint64_t kept[24];
#define KEPT(op) "adrp x9, kept\n add x9, x9, :lo12:kept\n" op " x19, x20, [x9]\n" op " x21, x22, [x9, #16]\n" op " x23, x24, [x9, #32]\n" \
    op " x25, x26, [x9, #48]\n" op " x27, x28, [x9, #64]\n" op " x29, x30, [x9, #80]\n" op " d8, d9, [x9, #96]\n" op " d10, d11, [x9, #112]\n" \
    op " d12, d13, [x9, #128]\n" op " d14, d15, [x9, #144]\n" op " x10, x18, [x9, #160]\n"
__asm__(".text\n.globl between\nbetween: mov x10, sp\n" KEPT("stp") "mov sp, x5\n mov x30, x1\n"
        ".irp i,1,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29\n mov x\\i, #0\n .endr\n"
        ".irp i,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31\n movi v\\i\\().16b, #0\n .endr\n"
        "msr nzcv, xzr\n msr fpsr, xzr\n"
        ".globl ct_begin\nct_begin: mov x0, x2\n mov x1, x3\n mov x2, x4\n blr x30\n"
        ".globl ct_end\nct_end:" KEPT("ldp") "mov sp, x10\n ret\n"
        ".globl ct_public\nct_public: ret\n.globl ct_mark\nct_mark: ret\n");

int main(int argc, char **argv) {
    if (argc != 2 && argc != 7) die("usage: see the head of main.c");
    const struct ct_lib *lib = load(argv[1]);
    for (size_t i = 0; argc == 2 && i < lib->n_ops; i++) printf("%s %s %s %s\n", lib->name, lib->ops[i].set, lib->ops[i].name, lib->ops[i].inputs);
    if (argc == 2) return 0;
    const struct ct_op *op = find(lib, argv[2], argv[3]);
    uint32_t n;
    uint8_t *table = read_table(argv[4], op, &n) + 1;
    if ((uint32_t)atoi(argv[5]) >= n || (uint32_t)abs(atoi(argv[6])) >= n) die("no such record");
    size_t len = work_len(op), size = 1 + inputs_len(op, NULL);
    uint8_t *secret = malloc(len), *spare = malloc(len), *other = calloc(len, 1);
    uint8_t *work = aligned_alloc(64, len + 64), *out = aligned_alloc(64, op->out_len + 64);
    memset(out, 0, op->out_len);
    prepare(op, work, secret, table + atoi(argv[5]) * size);
    prepare(op, other, spare, table + abs(atoi(argv[6])) * size); /* also for zeros, so that the heap is the same */
    if (atoi(argv[6]) < 0) memset(other, 0, len);
    for (size_t i = 0; i < len; i++) work[i] = secret[i] ? other[i] : work[i];
    uint64_t area[] = {(uint64_t)work, len, (uint64_t)secret, (uint64_t)out, op->out_len, (uint64_t)stack, sizeof stack};
    printf("%d\n", between(area, (void *)op->run, op, out, work, stack + sizeof stack));
    return 0;
}
