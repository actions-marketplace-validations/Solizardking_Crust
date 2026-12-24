/* taint.c: follows secrets through the call that main.c makes.  The output is read by armtaint.py.
 * Options: rules=FILE out=FILE tape=FILE [trace=FILE] [callers=1].  A new tape gets what the call makes public; an old one replaces it, so that
 * calls on other secrets take the same path. */
#include "follow.h"
static void done(void) {
    u64 output = 0, held = 0, left[2] = {0};
    for (u64 i = 0; i < area.out_len; i++) output += load(area.out + i, 1);
    wipe(area.in, area.in_len), wipe(area.out, area.out_len);
    for (int i = 1; i < 64; i++) for (u64 t = reg[i]; t; t &= t - 1) held++; /* x0 holds the status */
    for (int k = 0; k < n_made; k++)
        for (u64 i = 0; i < 1 << 26; i += made[k]->used[i >> 12] ? 1 : 4096) left[made[k]->at + i - area.stack < area.stack_len] += made[k]->used[i >> 12] && made[k]->t[i];
    print(&out, "steps %u %x %u/%u %u %x %u %u %u %x %x %x %u %u\n", steps, hash, (u64)told, published, output, reg[0], held, left[1], left[0], path, chosen, whole, followed, 8ull * vl);
    for (u64 k = 0; k < n_found; k++) {
        Found *f = in_order[k];
        print(&out, "found %u %x", f->n, f->pc);
        for (int i = 0; i < 6; i++) print(&out, " %x", f->chain[i]);
        print(&out, " %s\n", f->what);
    }
    for (u64 i = 0; i < (H.hi - H.lo) / 4; i++)
        if (met[i]) print(&out, "met %x\n", H.lo + 4 * i);
    flush(&out), flush(&tape), flush(&trace);
}
/* System calls that show the kernel no byte of the program's memory; and write, whose bytes are checked in before. */
static int harmless(u64 call) {
    static const u64 known[] = {64 /* write */, 172, 178 /* getpid, gettid */, 214, 215 /* brk, munmap */, 226, 228, 229, 233 /* mprotect, mlock, munlock, madvise */, 278 /* getrandom */, 220, 435 /* clone, refused and reported in calls */};
    for (unsigned i = 0; i < sizeof known / sizeof *known; i++)
        if (call == known[i]) return 1;
    return call == 222 && (value(3) & 0x23) == 0x22; /* mmap, private and of no file */
}
static void begun(void) {
    memcpy(&area, (void *)value(0), sizeof area);
    for (u64 i = 0; i < area.in_len; i++) store(area.in + i, 1, ((u8 *)area.secret)[i] != 0);
    if (other_threads()) report("second thread", C.pc);
    if (shared_memory()) report("shared memory", C.pc);
    if (vl > 64) stop("vectors of more than 512 bits", 8 * vl);
    dit = dit_is_set();
}
static int before(u64 pc, u32 w, const Access *a) {
    Rule *r = rule(pc);
    (void)w, (void)a;
    if (r->kind == TABLE) memcpy(index_, vector(r->r[0] - 32), 16);
    for (u64 i = 0, n = r->kind == SVC && (u32)value(8) == WRITE ? value(2) : 0, at = n ? value(1) : 0; i < n; i++) /* write */
        if (load(at + i, 1)) report("system call", pc);
    if (r->kind == SVC && !harmless((u32)value(8))) report("system call", pc);
    if (pc == H.public) {
        if (reg[0] | reg[1]) report("address", pc);
        u64 at = value(0), n = value(1);
        for (u64 i = 0; i < n; i++) published += load(at + i, 1);
        wipe(at, n);
        if (!replay) emit(&tape, (void *)at, n);
        else if (n <= (u64)(replay_end - replay)) poke(at, replay, n), replay += n;
    }
    return pc == H.end ? done(), 1 : 0;
}
static int calls(void) {
    if ((u32)value(8) == CLONE || (u32)value(8) == CLONE3) report("second thread", C.pc - 4);
    return 0;
}
static void ends(void) { stop("the program exits inside the call at", C.pc - 4); }
static void option(const char *name, const char *file) {
    u64 n;
    if (same(name, "rules")) {
        if (!(rules = (Rule *)read_file(file, &n)) || n < sizeof H) stop("no rules", 0);
        memcpy(&H, rules, sizeof H), rules = (Rule *)((u8 *)rules + sizeof H);
        if ((n - sizeof H) / sizeof *rules < (H.hi - H.lo) / 4) stop("too few rules", n);
    } else if (same(name, "out")) out.fd = open_file(file, 0x241);
    else if (same(name, "callers")) apart_by = 6;
    else if (same(name, "trace")) trace.fd = open_file(file, 0x241);
    else if (!same(name, "tape")) stop("unknown option", 0);
    else if ((replay = read_file(file, &n))) replay_end = replay + n;
    else tape.fd = open_file(file, 0x241);
}
static u64 loaded(void) { return make_room(), H.begin; }
