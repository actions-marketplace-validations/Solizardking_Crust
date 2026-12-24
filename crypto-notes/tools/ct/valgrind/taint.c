/* taint.c: marks secrets for Valgrind's Memcheck, after Langley's ctgrind.
 *
 *   valgrind -q taint ADAPTER[:ARG] SET OP TABLE
 *
 * The secret bytes of every record are undefined for Memcheck, which then reports each branch and address that depends on them. */
#include <ucontext.h>
#include <unistd.h>
#include <valgrind/memcheck.h>
#include "load.h"

static size_t opened; /* secret bytes made public */

static size_t marked(const void *p, size_t n) {
    uint8_t bits[256];
    size_t count = 0;
    for (size_t at = 0; at < n; at += sizeof bits) {
        size_t k = n - at < sizeof bits ? n - at : sizeof bits;
        (void)VALGRIND_GET_VBITS((const uint8_t *)p + at, bits, k);
        for (size_t j = 0; j < k; j++) count += bits[j] != 0;
    }
    return count;
}
void ct_mark(void) {}
void ct_public(void *p, size_t n) {
    (void)VALGRIND_CHECK_VALUE_IS_DEFINED(p);
    (void)VALGRIND_CHECK_VALUE_IS_DEFINED(n);
    opened += marked(p, n);
    VALGRIND_MAKE_MEM_DEFINED(p, n);
}

static char **argv;
static uint8_t stack[8 << 20] __attribute__((aligned(4096)));

static void calls(void) {
    const struct ct_lib *lib = load(argv[1]);
    const struct ct_op *op = find(lib, argv[2], argv[3]);
    uint32_t records, reached = 0, refused = 0;
    size_t left = 0, public = 0;
    size_t len = work_len(op), size = 1 + inputs_len(op, NULL), secrets = 0;
    uint8_t *table = read_table(argv[4], op, &records), *secret = malloc(len);
    uint8_t *work = aligned_alloc(64, (len + 63) & ~(size_t)63), *out = aligned_alloc(64, (op->out_len + 64) & ~(size_t)63);
    for (uint32_t i = 0; i < records; i++) {
        prepare(op, work, secret, table + i * size + 1);
        VALGRIND_MAKE_MEM_DEFINED(work, len);
        for (size_t j = 0; j < len; j++)
            if (secret[j]) VALGRIND_MAKE_MEM_UNDEFINED(work + j, 1), secrets++;
        memset(out, 0, op->out_len);
        opened = 0;
        size_t below = (size_t)((uint8_t *)__builtin_frame_address(0) - stack) - 1024;
        VALGRIND_MAKE_MEM_DEFINED(stack, below);
        VALGRIND_ENABLE_ERROR_REPORTING;
        int status = op->run(op, out, work);
        VALGRIND_DISABLE_ERROR_REPORTING;
        if (i == 0) left = marked(stack, below), public = opened;
        refused += i < 2 && status != 0; /* the first two records are random */
        /* The marks have to arrive somewhere, or nothing was tested. */
        reached += marked(out, op->out_len) + marked(&status, sizeof status) + opened != 0;
    }
    printf("%s %s %s: %u calls, %zu secret bytes, marks arrived in %u calls, %zu made public, left on stack %zu%s\n", lib->name, op->set, op->name, records, secrets, reached,
           public, left, refused ? ", random inputs refused" : "");
    fflush(stdout);
    VALGRIND_ENABLE_ERROR_REPORTING;
    _exit(reached != records || refused ? 3 : 0);
}

/* The calls get a stack of their own, which the Valgrind of build.sh treats as it does any memory. */
int main(int argc, char **args) {
    static ucontext_t c;
    if (argc != 5 || !RUNNING_ON_VALGRIND) die("usage: see the head of taint.c");
    VALGRIND_DISABLE_ERROR_REPORTING; /* but in run */
    VALGRIND_PRINTF("main\n");        /* taint.py drops what the dynamic linker caused before */
    argv = args;
    (void)VALGRIND_STACK_REGISTER(stack, stack + sizeof stack);
    getcontext(&c);
    c.uc_stack.ss_sp = stack, c.uc_stack.ss_size = sizeof stack;
    makecontext(&c, calls, 0);
    return setcontext(&c);
}
