/* count.c: a small tool.  It steps from begin=0xADDR to end=0xADDR and prints the steps, those compared with the kernel's and the accesses tried.
 * With watch=0xADDR it tests the accesses shown: in 1,024 bytes from there and around the stack pointer, only bytes named as written may change, under a mask of
 * bytes only those selected; a copy has to write what it reads; a call or return goes through the stack; the thread's block is where the kernel has it. */
#include "step.h"
static u64 begin, end, watch, steps, area[2];
static u8 earlier[2][1024], source[4096];
static void option(const char *name, const char *value) {
    if (!same(name, "begin") && !same(name, "end") && !same(name, "watch")) stop("unknown option", 0);
    *(same(name, "begin") ? &begin : same(name, "end") ? &end : &watch) = number(value);
}
static u64 loaded(void) { return begin; }
static void begun(void) {}
static int copies(const Row *w, const Access *a) { return w->class == PLAIN && w->n == 2 && a[0].kind + a[1].kind == READS + WRITES && a[0].n == a[1].n && a->n <= sizeof source; }
static int before(u64 pc, const Row *w, const Access *a) {
    static Out out = {.fd = 1};
    if (pc == end) return print(&out, "%u steps, %u as the kernel's, %u accesses tried\n", steps, followed, tried), flush(&out), 1;
    if (!watch) return 0;
    u64 block;
    area[0] = watch, area[1] = C.x[RSP] - 512, memcpy(earlier[0], (void *)area[0], 1024), memcpy(earlier[1], (void *)area[1], 1024);
    if (copies(w, a)) memcpy(source, (void *)a[a->kind != READS].at, a->n);
    if (w->n && w->access[0].fs && w->access[0].base == 16 && (SYS(158 /* arch_prctl */, 0x1003, &block), a->at != block + w->access[0].offset)) stop("not in the thread's block", pc);
    if ((w->class == CALL && a[w->n - 1].at != C.x[RSP] - 8) || (w->class == RETURN && a->at != C.x[RSP])) stop("not through the stack", pc);
    return 0;
}
static void after(u64 pc, const Row *w, const Access *a) {
    const u8 *b = code + (pc - text);
    int bytes = w->mask && b[0] == 0x62 && (b[2] & 0x83) == 3 && b[4] == 0x7f; /* vmovdqu8 to memory */
    steps++;
    for (int k = 0; watch && w->class != SYSCALL && k < 2048; k++) {
        u64 at = area[k / 1024] + k % 1024, named = 0;
        for (int i = 0; i < w->n; i++) named |= a[i].kind != READS && a[i].kind != PREFETCH && at - a[i].at < a[i].n;
        if (!named && *(u8 *)at != earlier[k / 1024][k % 1024]) stop("a write that is not named", pc);
        if (named && bytes && !(a->mask >> (at - a->at) & 1) != (*(u8 *)at == earlier[k / 1024][k % 1024])) stop("a write that does not follow the mask", pc);
    }
    for (u64 i = 0; watch && copies(w, a) && i < a->n; i++)
        if (source[i] != ((u8 *)a[a->kind == READS].at)[i]) stop("a copy from another place", pc);
}
static void ends(void) { stop("the program exits before the end at", C.pc); }
