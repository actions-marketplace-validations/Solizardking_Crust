/* tries.c: tries access.h on the processor.  Each word of the load and store groups that the processor runs is placed so that the bytes named begin, and then end,
 * with two pages between pages without access: it may not fault.  Moved out by one byte it has to.  On pages that are read-only, writes alone have to fault,
 * and a write has to change all bytes named.  Output: counts, and the first words that fail. */
#include "run.h"
static void system_call(void) {}
static u8 *page;
static u64 seed = 88172645463325252;
static u64 next(void) { return seed ^= seed << 13, seed ^= seed >> 7, seed ^= seed << 17; } /* Marsaglia's xorshift */
static u64 start_x[32];
/* Runs w with its access at this address: the signal, or -1 if the base does not move it there. */
static int at(u32 w, int class, u64 where) {
    memcpy(C.x, start_x, sizeof C.x), C.pc = 0;
    int base = is_zva(w) ? bits(w, 4, 0) : bits(w, 9, 5);
    u64 *moved = class & LITERAL ? &C.pc : &C.x[base];
    *moved = 0, *moved = where - access_of(w, C.pc, C.x).at;
    Access a = access_of(w, C.pc, C.x);
    if (a.at != where || C.x[31] % 16) return -1;
    fault = 0, step(0, w, class, &a);
    return fault;
}
void start(u64 argc, char **argv) {
    static Out out = {.fd = 1};
    u64 tried = 0, absent = 0, unknown = 0, wrong = 0, scalable = 0, every = argc > 1 ? number(argv[1]) : 1, size = 0x20000;
    probe(argv + argc + 1, 1), catch_signals(1);
    page = (u8 *)take(3 * size) + size, SYS(MPROTECT, page - size, size, 0), SYS(MPROTECT, page + size, size, 0);
    for (u64 k = 0; k <= 1 << 22; k++) {
        u32 w = k >> 22 ? 0xd50b7425 : k << 10 | (next() % 8 ? 5 : 31) << 5 | 4, base = bits(w, 9, 5);
        int general = !(w >> 26 & 1) && w >> 27 & 1, second = bits(w, 14, 10), status = bits(w, 20, 16), pair = (w & 0x3a000000) == 0x28000000 || (exclusive(w) && w >> 21 & 1);
        if (!touches(w) || next() % every) continue;
        if ((pair && (second == 4 || second == base)) || (general && (w & 0x3f000000) == 0x08000000 && (status | 1) == 5)) continue; /* unpredictable */
        for (int i = 0; i < 32; i++) start_x[i] = (i64)(next() % 512) - 256 + (i == 4 || next() % 2 ? next() << 32 : 0) * (i != status || bits(w, 13, 13) == 0);
        start_x[31] = 0;
        if (vl) {
            u8 p[32] = {0};
            for (int i = next() % (vl + 1); i-- > 0;) p[i / 8] |= 1 << i % 8;
            if (next() % 4 == 0) p[0] &= 0xf0 & next(); /* not the first elements */
            through(load_p + 2 * bits(w, 12, 10), p);
        }
        int class = prepare(0, w), bad = 0;
        sync_code((u64)slots, 8);
        Access a = access_of(w, 0, start_x);
        u64 low = (u64)page, high = low + size - a.n, middle = low + size / 2;
        if (a.n < 0) { unknown += at(w, class, 0) != 4; continue; }
        int first = at(w, class, middle);
        if (first == 4) { absent++; continue; }
        if (first < 0) continue;
        tried++, scalable += !(w >> 27 & 1) && !is_zva(w);
        if (a.kind == PREFETCH || !a.n) bad = at(w, class, low - 256) > 0;
        else {
            int aligned = a.kind == BOTH || (w & 0x3f000000) == 0x08000000;
            bad = first || at(w, class, low) > 0 || ((!aligned || high % a.n == 0) && at(w, class, high) > 0);
            bad |= 2 * (!at(w, class, low - 1) || !at(w, class, high + 1));
            SYS(MPROTECT, page, size, 1);
            int denied = at(w, class, middle);
            SYS(MPROTECT, page, size, 3);
            bad |= 4 * (a.kind == READS ? denied : !denied);
            u8 changed[256] = {0};
            for (int fill = 0; a.kind == WRITES && fill < 256; fill += 255) {
                memset((u8 *)middle, fill, a.n), at(w, class, middle);
                for (int i = 0; i < a.n; i++) changed[i % 256] |= ((u8 *)middle)[i] != fill;
            }
            for (int i = 0; a.kind == WRITES && i < a.n; i++) bad |= 8 * !changed[i % 256];
        }
        if (bad && wrong++ < 20) print(&out, "wrong %x test %u\n", (u64)w, (u64)bad);
    }
    print(&out, "%u words tried, %u of them SVE at %u bits; %u not on this processor, %u not decoded, %u wrong\n", tried, scalable, 8ull * vl, absent, unknown, wrong);
    flush(&out), SYS(EXIT_GROUP, wrong || !tried);
}
