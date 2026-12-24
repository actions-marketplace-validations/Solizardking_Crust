/* scan.c: what a call leaves behind.
 *
 *   scan ADAPTER[:ARG]                       lists the operations
 *   scan ADAPTER[:ARG] SET OP TABLE [cold]
 *
 * Each call runs in a fork of the same process, on a fresh stack, with the public bytes of the table's first record
 * and the secret bytes of one of its records (and once the first secret's complement).  After the call, registers and all
 * writable memory are compared with what the first call left.  A byte that differs depends on the secret.
 * Not compared: the output, the secret inputs, the status, and calls with another status than the first.
 * Not counted: bytes within eight in a row that repeat what the call gave to ct_public.
 * The heap never gives a block out twice, so that freed blocks stay as they were left.
 * One call comes first in the parent, unless cold is given.
 *
 * Prints "calls N depth BYTES status N public BYTES", then per place: "left PLACE BYTES COPIES WHERE"; COPIES of the bytes repeat the secret input. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>
#include "../load.h"
#include "call.h"

typedef uint8_t u8;
typedef uint64_t u64;
enum { STACK = 8 << 20, ROOM = 1 << 30, REGIONS = 256, PUBLIC = 1 << 28 };
enum { RANDOM = 16 }; /* the first records of a table: copies are sought of these, since special secrets repeat ordinary bytes */
#define PAINT 0xa5a5a5a5a5a5a5a5
static void *pages(size_t n, int how) { /* between gaps, so that it stays a mapping of its own */
    u8 *p = mmap(0, n + 3 * 65536, PROT_NONE, how | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
    if (p == MAP_FAILED || mprotect(p + 65536, n, PROT_READ | PROT_WRITE)) _exit(2);
    return p + 65536;
}

/* The heap: each block follows the last, after a header with its size. */
static u8 *heap, *heap_end, *heap_before;
static void *block(size_t align, size_t n) {
    if (!heap) heap = heap_end = pages(ROOM, MAP_PRIVATE); /* before the first thread */
    u8 *end = heap_end, *p;
    do {
        p = (u8 *)(((uintptr_t)end + 16 + align - 1) & -align);
        if (n > ROOM || p + n > heap + ROOM) return errno = ENOMEM, NULL;
    } while (!__atomic_compare_exchange_n(&heap_end, &end, p + n, 0, __ATOMIC_RELAXED, __ATOMIC_RELAXED));
    ((size_t *)p)[-1] = n;
    return p;
}
#define SHOWN __attribute__((visibility("default"), used))
SHOWN void *malloc(size_t n) { return block(16, n); }
SHOWN void *calloc(size_t k, size_t n) { return k && n > ROOM / k ? NULL : block(16, k * n); }
SHOWN void *aligned_alloc(size_t a, size_t n) { return block(a < 16 ? 16 : a, n); }
SHOWN void *memalign(size_t a, size_t n) { return aligned_alloc(a, n); }
SHOWN int posix_memalign(void **p, size_t a, size_t n) { return (*p = aligned_alloc(a, n)) ? 0 : ENOMEM; }
SHOWN size_t malloc_usable_size(void *p) { return p ? ((size_t *)p)[-1] : 0; }
SHOWN void free(void *p) { (void)p; }
SHOWN void *realloc(void *p, size_t n) {
    volatile u8 *q = malloc(n);
    for (size_t i = 0, old = malloc_usable_size(p); q && i < old && i < n; i++) q[i] = ((u8 *)p)[i];
    return (void *)q;
}

/* Sets of eight bytes in a row, as they lie and reversed. */
struct windows { u64 *v; size_t n; };
static int order(const void *a, const void *b) { return (*(u64 *)a > *(u64 *)b) - (*(u64 *)a < *(u64 *)b); }
static struct windows windows(const u8 *p, const u8 *mask, size_t n) {
    struct windows w = {pages(16 * n + 16, MAP_PRIVATE), 0};
    for (size_t i = 0; i + 8 <= n; i++) {
        u64 x;
        memcpy(&x, p + i, 8);
        if (!mask || !memchr(mask + i, 0, 8)) w.v[w.n++] = x, w.v[w.n++] = __builtin_bswap64(x);
    }
    qsort(w.v, w.n, 8, order);
    return w;
}
static int within(struct windows w, const u8 *p, const u8 *lo, const u8 *hi) {
    for (const u8 *q = p - 7 < lo ? lo : p - 7; q <= p && q + 8 <= hi; q++) {
        u64 x;
        memcpy(&x, q, 8);
        if (bsearch(&x, w.v, w.n, 8, order)) return 1;
    }
    return 0;
}

static struct state { u64 v[1100], r[WORDS], stack[STACK / 8]; } __attribute__((aligned(64))) *now;
struct region { u8 *lo, *hi; size_t at; };
/* Shared by all calls: the first call's memory, and a mark for each of its bytes. */
enum { DIFFERS = 1, COPY = 2, UNSTEADY = 4 };
static struct {
    int status, n, calls, moved, reached;
    u64 result;
    const char *changed;
    size_t depth, n_told;
    struct region region[REGIONS];
    u8 told[PUBLIC], first[ROOM], mark[ROOM];
} *all;

/* What a call makes public is noted, and replaced by what the first call made public, so that all take the same path. */
static u8 told[PUBLIC];
static size_t n_told;
static int replay;
SHOWN void ct_mark(void) {}
__attribute__((used)) void made_public(void *p, size_t n) { /* byte by byte, in general registers */
    for (volatile u8 *b = p; n-- && n_told < PUBLIC; b++) {
        told[n_told] = *b;
        if (replay) *b = all->told[n_told];
        n_told++;
    }
}

/* The writable mappings and those of no file, which are made readable, without this program's own data and stack and the unused heap. */
static int regions(struct region *r) {
    extern u8 __data_start, _end;
    static char text[1 << 16];
    int fd = open("/proc/self/maps", O_RDONLY), n = 0;
    size_t len = 0, at = 0;
    for (ssize_t k; (k = read(fd, text + len, sizeof text - 1 - len)) > 0;) len += k;
    if (!len || len == sizeof text - 1) die("cannot read the mappings");
    text[len] = 0;
    r[n++] = (struct region){(u8 *)now, (u8 *)(now + 1), 0};
    r[n++] = (struct region){heap, heap_end, 0};
    for (char *l = strtok(text, "\n"); l; l = strtok(0, "\n")) {
        char how[5];
        struct region *x = r + n;
        int named = 0;
        sscanf(l, "%p-%p %4s %*s %*s %*s %n", (void **)&x->lo, (void **)&x->hi, how, &named);
        if (how[1] != 'w' && (l[named] || how[3] != 'p' || how[2] == 'x')) continue;
        if (how[0] != 'r' && mprotect(x->lo, x->hi - x->lo, PROT_READ)) continue;
        if (x->lo == (u8 *)all || strstr(l, "[stack]") || x->lo == heap || x->lo == (u8 *)now || (x->lo < &_end && x->hi > &__data_start)) continue;
        if (++n > REGIONS - 1) die("too many mappings");
    }
    for (int i = 0; i < n; i++) r[i].at = at, at += r[i].hi - r[i].lo;
    if (at > ROOM) die("too much memory");
    return n;
}

static void fresh(const struct ct_op *op, u8 *out, u8 *work) {
    for (u64 *w = now->v; w < (u64 *)(now + 1); w++) *w = PAINT;
    for (int i = 0; i < WORDS; i++) now->r[i] += i;
    for (int i = 0; i < 1100; i++) now->v[i] += i;
    vectors_before(now->v);
    now->r[0] = (u64)op, now->r[1] = (u64)out, now->r[2] = (u64)work;
    n_told = 0;
    CALL((void *)op->run, now->r, now->v, now->stack + STACK / 8);
}

/* The C library keeps the number of the thread and of its processor. */
static int by_system(const u8 *p) {
    extern const ptrdiff_t __rseq_offset __attribute__((weak));
    const u8 *self = (u8 *)pthread_self(), *word = (u8 *)((uintptr_t)p & -4);
    if (&__rseq_offset && (size_t)(p - ((u8 *)__builtin_thread_pointer() + __rseq_offset)) < 32) return 1;
    return (size_t)(p - self) < 1024 && *(pid_t *)word == getpid();
}

/* One call in a child.  turn 0 is kept, turn 1 repeats it, later ones have other secrets. */
static void turn(int k, const struct ct_op *op, u8 *out, u8 *work, const u8 *from, const u8 *secret, size_t len) {
    int status;
    if (fork()) {
        wait(&status);
        if (status) die("the call died");
        return;
    }
    static struct region r[REGIONS];
    memcpy(work, from, len);
    replay = k > 0;
    fresh(op, out, work);
    if (mode_after(now->v)) all->changed = mode_after(now->v);
    for (int i = SCRATCH; i < SCRATCH + KEPT; i++)
        if (now->r[i] != PAINT + i) all->changed = "a register of the caller not restored";
    status = (int)now->r[STATUS], now->r[STATUS] >>= 32;
    size_t unused = 0;
    while (now->stack[unused] == PAINT) unused++;
    if (STACK - 32 - 8 * unused > all->depth) all->depth = STACK - 32 - 8 * unused;
    if (n_told == PUBLIC) die("too many public bytes");
    int n = regions(r);
    struct windows key = windows(from, secret, len), known = {0}, before = {0};
    u64 result = status; /* of status, output and public bytes */
    for (size_t i = 0; i < op->out_len + n_told; i++) result = (result ^ (i < n_told ? told[i] : out[i - n_told])) * 0x100000001b3;
    if (k == 0) all->result = result;
    all->reached |= k > 1 && result != all->result;
    memset(out, 0, op->out_len);
    for (size_t i = 0; i < len; i++) work[i] &= -!secret[i];
    if (k == 0) {
        all->status = status, all->n = n, all->n_told = n_told;
        memcpy(all->region, r, sizeof r), memcpy(all->told, told, n_told);
        for (int i = 0; i < n; i++) memcpy(all->first + r[i].at, r[i].lo, r[i].hi - r[i].lo);
        _exit(0);
    }
    if (status != all->status) _exit(0);
    if (n_told != all->n_told) all->changed = "the count of public bytes follows the secret";
    if (n != all->n || memcmp(r, all->region, n * sizeof *r)) all->moved = 1, _exit(0);
    all->calls++;
    for (int i = 0; i < n; i++) {
        u8 *first = all->first + r[i].at, *mark = all->mark + r[i].at;
        size_t size = r[i].hi - r[i].lo;
        for (size_t j = 0; j < size; j++) {
            if (j % 4096 == 0 && size - j >= 4096 && !memcmp(first + j, r[i].lo + j, 4096)) { j += 4095; continue; }
            if (first[j] == r[i].lo[j] || by_system(r[i].lo + j)) continue;
            if (k > 1 && !known.v) known = windows(told, 0, n_told), before = windows(all->told, 0, all->n_told);
            if (k == 1) mark[j] |= UNSTEADY;
            else if (!within(known, r[i].lo + j, r[i].lo, r[i].hi) || !within(before, first + j, first, first + size))
                mark[j] |= DIFFERS | (k <= RANDOM && within(key, r[i].lo + j, r[i].lo, r[i].hi) ? COPY : 0);
        }
    }
    _exit(0);
}

/* The place of an address, and where within it. */
static const char *place(const struct region *r, const u8 *p, const u8 *work, size_t len, char *where) {
    Dl_info d;
    const u8 *top = (u8 *)(now->stack + STACK / 8) - 32;
    if (p >= work && p < work + len) return sprintf(where, "+%zu", (size_t)(p - work) & ~(size_t)63), "input";
    if (r->lo == heap) return sprintf(where, "%s", p < heap_before ? "older-blocks" : "blocks-of-the-call"), "heap";
    if (r->lo != (u8 *)now) {
        int known = dladdr(p, &d);
        snprintf(where, 100, "%s", known && d.dli_sname ? d.dli_sname : known ? strrchr(d.dli_fname, '/') + 1 : "mapping");
        return known ? "data" : "memory";
    }
    if (p < (u8 *)now->r) return vector_name(where, p - (u8 *)now->v), "vectors";
    if (p < (u8 *)now->stack) return sprintf(where, "%s", names[(p - (u8 *)now->r) / 8]), "registers";
    return sprintf(where, "%zu", (size_t)(top - p)), "stack";
}

int main(int argc, char **argv) {
    if (argc != 2 && argc != 5 && argc != 6) die("usage: see the head of scan.c");
    const struct ct_lib *lib = load(argv[1]);
    for (size_t i = 0; argc == 2 && i < lib->n_ops; i++) printf("%s %s %s %s\n", lib->name, lib->ops[i].set, lib->ops[i].name, lib->ops[i].inputs);
    if (argc == 2) return 0;
    const struct ct_op *op = find(lib, argv[2], argv[3]);
    uint32_t n;
    u8 *table = read_table(argv[4], op, &n);
    size_t len = work_len(op), size = 1 + inputs_len(op, NULL);
    u8 *secret = malloc(len), *other = malloc(len), *from = malloc((n + 2) * len);
    u8 *work = aligned_alloc(64, len), *out = aligned_alloc(64, op->out_len);
    for (uint32_t i = 0; i < n; i++) prepare(op, from + (i + 1) * len, i ? other : secret, table + i * size + 1);
    if (!memchr(secret, 1, len)) die("no secret byte");
    for (size_t j = 0; j < len; j++) { /* from: the first record twice, the others, the complement */
        from[j] = from[len + j], from[(n + 1) * len + j] = ~from[j];
        for (uint32_t i = 2; i < n + 2 && !secret[j]; i++) from[i * len + j] = from[j];
    }
    now = pages(sizeof *now, MAP_PRIVATE), all = pages(sizeof *all, MAP_SHARED);
    if (argc == 5) fresh(op, out, memcpy(work, from, len));
    heap_before = heap_end;
    for (uint32_t i = 0; i < n + 2; i++) turn(i, op, out, work, from + i * len, secret, len);

    printf("calls %d depth %zu status %d public %zu\n", all->calls, all->depth, all->status, all->n_told);
    if (!all->reached) printf("left empty 0 0 no secret reached the output, the status or ct_public\n");
    if (all->changed) printf("left changed 0 0 %s\n", all->changed);
    if (all->moved) printf("left allocation 0 0 the sizes of heap or mappings follow the secret\n");
    static const char *const places[] = {"registers", "vectors", "stack", "heap", "data", "memory", "input"};
    for (int unsteady = 0; unsteady < 2; unsteady++)
        for (int k = 0; k < 7; k++) {
            size_t bytes = 0, copies = 0;
            char list[400] = "", where[128], last[128] = "";
            for (struct region *r = all->region; r < all->region + all->n; r++)
                for (u8 *p = r->lo, *m = all->mark + r->at; p < r->hi; p++, m++) {
                    if (!(unsteady ? *m & UNSTEADY : *m & DIFFERS && !(*m & UNSTEADY)) || strcmp(place(r, p, work, len, where), places[k])) continue;
                    bytes++, copies += (*m & COPY) != 0;
                    if (strcmp(where, last) && strlen(list) < 250 && (k != 2 || bytes == 1)) strcat(strcat(strcat(list, " "), where), strlen(list) + strlen(where) < 249 ? "" : " more");
                    strcpy(last, where);
                }
            if (k == 2) strcat(strcat(strcat(list, " to "), last), " bytes down");
            if (bytes) printf("left %s%s %zu %zu%s\n", unsteady ? "unsteady-" : "", places[k], bytes, copies, list);
        }
    return 0;
}
