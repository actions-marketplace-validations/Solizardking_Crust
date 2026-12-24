/* train.h: trains a data-dependent prefetcher (x86-64) for the loads of the code that runs next.
 *
 * For each of the code offsets first .. first + count - 1 modulo 1024, a load placed at that offset walks over 24
 * pointers, a stride apart (8 bytes unless a third number says otherwise), and a second load follows each pointer to a line that has been flushed.  A prefetcher that
 * keys on the low bits of the load's address then treats the words read by any load at such an offset as addresses. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <x86intrin.h>

static unsigned char *train_code;
static unsigned train_first, train_count;
static int train_stride = 8;
static unsigned long long train_lines[2048] __attribute__((aligned(4096))), *train_walk[32768]; /* room for 24 + 16 strides of 2,048 bytes each way: the prefetcher reads 16 ahead */

static inline void train_setup(void) {
    if (train_stride % 8 || train_stride < -2048 || train_stride > 2048) fputs("the stride is a multiple of 8, and 2,048 at most each way\n", stderr), exit(2);
    train_code = mmap(0, 20480, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    memset(train_code, 0x90, 20480);
    for (unsigned o = 0; o < 1024; o++) { /* mov (%rdi),%rax; jmp follow: eight bytes, so eight blocks hold all offsets */
        unsigned at = (o & 7) * 2048 + o;
        int to = 16384 - (int)(at + 8);
        memcpy(train_code + at, "\x48\x8b\x07\xe9", 4);
        memcpy(train_code + at + 4, &to, 4);
    }
    memcpy(train_code + 16384, "\x48\x8b\x00\xc3", 4); /* follow: mov (%rax),%rax; ret */
    mprotect(train_code, 20480, PROT_READ | PROT_EXEC);
}
static inline void train_at(const char *first_count) {
    sscanf(first_count, "%u,%u,%d", &train_first, &train_count, &train_stride);
    train_setup();
}
static inline void train(void) {
    unsigned long long **at = train_walk + 16384 + 256;
    int step = train_stride / 8;
    for (unsigned o = train_first; o < train_first + train_count; o++) {
        for (int k = 0; k < 24; k++) at[k * step] = train_lines + ((k * 37 % 96 * 168 + 8) % 2048 & ~7), _mm_clflush(at[k * step]);
        _mm_mfence();
        for (int k = 0; k < 24; k++) ((void (*)(void *))(train_code + (o & 7) * 2048 + o % 1024))(at + k * step);
    }
}
