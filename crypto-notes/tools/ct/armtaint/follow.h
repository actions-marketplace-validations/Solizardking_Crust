/* follow.h: taint, by the rules of rules.py: a bit for each byte of registers and memory, and one for the flags. */
#include "../armstep/step.h"
enum { UNKNOWN, ALU, LANES, PERMUTE, TABLE, COPY, INSERT, LOAD, LOADX, LOADN, STORE, STOREN, ATOMIC, COND, JUMP, CALL, RET, ZVA, SVC, DIT, NOP, ADDR, FROM_FPSR, TO_FPSR };
enum { FR = 1, FW = 2, SLOW = 4, QC = 8, IND = 16, EXCL = 32, PART = 64, COUNT = 128 };
typedef struct {
    u8 kind, fl, dst, dw, sh, n, width, r[4], pad[5];
    union {
        struct { u64 src, addr; };                /* sets of registers */
        struct { u8 size, stride, first; } from[4]; /* LANES: the bytes of r[i] that reach the elements of the result */
        u8 map[16];                               /* PERMUTE: the byte of r[0] (0-15) or r[1] (16-31) */
    };
} Rule;
static struct {
    u64 lo, hi, begin, end, public;
} H;
static Rule *rules;
static Out out, tape = {.fd = -1}, trace = {.fd = -1};
static const u8 *replay, *replay_end;
static u8 index_[16], *met; /* instructions that met a secret */
static const char *dit_off = "DIT off";
static int dit, flags, fpsr, told, decides;
static u64 published; /* tainted bytes given to ct_public */
static u64 reg[65]; /* 0-30 general, 31 sp, 32-63 vector, 64 the zero register */
static u64 path; /* a hash of places and addresses, secret or not */
static u64 steps, hash, last, stack[4096], depth;
static struct { u64 in, in_len, secret, out, out_len, stack, stack_len; } area;
/* A byte, 0 or 1, for each byte of memory, in pieces of 64 MiB that are made at the first taint. */
typedef struct { u8 t[(1 << 26) + 4096], used[1 << 14]; u64 at; } Piece;
static Piece **pieces, *made[4096];
static int n_made;
static u8 *shadow(u64 a, int make) {
    Piece **p = &pieces[a >> 26 & 0x3fffff];
    if (!*p && !make) return NULL;
    if (!*p && n_made == 4096) stop("too much memory", a);
    if (!*p) made[n_made++] = *p = take(sizeof **p), (*p)->at = a >> 26 << 26;
    if (make) (*p)->used[a >> 12 & 0x3fff] = 1;
    return (*p)->t + (a & 0x3ffffff);
}
static Rule *rule(u64 pc) {
    static Rule none;
    return pc >= H.lo && pc < H.hi ? &rules[(pc - H.lo) / 4] : &none;
}
typedef u64 __attribute__((aligned(1), may_alias)) u64_at;
static inline u64 spread(u64 t) { return ((((t & 255) * 0x0101010101010101 & 0x8040201008040201) + 0x7f7f7f7f7f7f7f7f) >> 7) & 0x0101010101010101; } /* bit i to byte i */
static u64 load(u64 a, int n) {
    u64 t = 0;
    for (int i = 0; i < n;) {
        u8 *p = shadow(a + i, 0);
        if (n - i >= 8 && ((a + i) & 4095) <= 4088) t |= (p ? *(u64_at *)p * 0x0102040810204080 >> 56 : 0) << i, i += 8;
        else t |= (u64)(p && *p) << i, i++;
    }
    return t;
}
static void store(u64 a, int n, u64 t) {
    for (int i = 0; i < n;) {
        int k = n - i >= 8 && ((a + i) & 4095) <= 4088 ? 8 : 1;
        u8 *p = shadow(a + i, (t >> i & (k == 8 ? 255 : 1)) != 0);
        if (p && k == 8) *(u64_at *)p = spread(t >> i);
        else if (p) *p = t >> i & 1;
        i += k;
    }
}
static void wipe(u64 a, u64 n) {
    for (u64 end = a + n; a < end;) {
        Piece *p = pieces[a >> 26 & 0x3fffff];
        if (p && p->used[a >> 12 & 0x3fff]) store(a++, 1, 0);
        else a = (a | 4095) + 1;
    }
}
static u64 value(int r) { return C.x[r]; }
typedef struct {
    const char *what;
    u64 pc, n, chain[6];
} Found;
enum { PLACES = 1 << 20 };
static Found *found, **in_order;
static u64 n_found, apart_by = 1; /* reports are kept apart by this many of the last calls */
static int equal(const u64 *x, const u64 *y, int n) {
    while (n--)
        if (x[n] != y[n]) return 0;
    return 1;
}
static void report(const char *what, u64 pc) {
    u64 chain[6] = {0}, calls = 0, n = 0;
    for (u64 i = 0; i < 6 && i < depth; i++) chain[i] = stack[depth - 1 - i] - 4, calls = i < apart_by ? (calls ^ chain[i]) * 0x9e3779b1 : calls;
    Found *f = &found[(pc ^ (u64)what * 31 ^ calls) % PLACES];
    while (f->what && (f->what != what || f->pc != pc || !equal(f->chain, chain, apart_by)))
        if (f = f == found + PLACES - 1 ? found : f + 1, ++n == PLACES) stop("too many reports", pc);
    if (!f->what) {
        f->what = what, f->pc = pc, in_order[n_found++] = f;
        memcpy(f->chain, chain, sizeof chain);
    }
    f->n++, decides |= same(what, "branch") || same(what, "target") || same(what, "address"), told |= decides;
}
static u64 ones(int n) { return n < 64 ? (1ull << n) - 1 : ~0ull; }
static u64 any(u64 set, u64 narrow) {
    u64 t = 0;
    for (; set; set &= set - 1) {
        int i = __builtin_ctzll(set);
        t |= reg[i] & (narrow >> i & 1 ? 15 : ~0ull);
    }
    return t;
}
/* The hash of all that is untainted: places, addresses, results.  Runs on other secrets have to agree on it until a secret decides a place (hash),
 * and to the end (whole) if the secrets decide alike (chosen). */
static u64 whole, chosen;
static void mix(u64 v) {
    last = (last ^ v) * 0x9e3779b97f4a7c15;
    last = last << 29 | last >> 35;
}
static void mix_register(int r) {
    if (r == 64) return;
    const u8 *b = r < 32 ? (u8 *)&C.x[r] : vector(r - 32);
    for (int i = 0; i < (r < 32 ? 8 : vl ?: 16); i += 8) mix(*(u64_at *)(b + i) | spread(reg[r] >> i) * 255);
    mix(reg[r]);
}

/* The instruction at pc has run, with the access a. */
static void after(u64 pc, u32 w, const Access *a) {
    Rule *r = rule(pc);
    if (fault == 4) return report("absent", pc);
    if (fault) stop("a signal at", pc);
    u64 t = 0, acc_lo = a->at, next = C.pc;
    int s = 0, acc_n = a->kind == PREFETCH ? 0 : a->n, width = r->fl & PART ? acc_n : r->width, bytes = r->n * width; /* PART: as many bytes as the predicate selects */
    if (r->kind == LOADN || r->kind == STOREN) bytes = r->n * (r->fl & EXCL ? width : r->dw);
    if (r->kind > PERMUTE && any(r->addr, 0)) report("address", pc), s = 1;
    int expected = r->kind >= LOAD && r->kind <= LOADN ? READS : r->kind == STORE || r->kind == STOREN || r->kind == ZVA ? WRITES : r->kind == ATOMIC ? BOTH : NONE;
    if (r->kind && (expected ? a->kind != expected || (acc_n != bytes && r->kind != ZVA) : acc_n != 0)) return report("accesses not as expected", pc);
    switch (r->kind) {
    case UNKNOWN: report("unknown instruction", pc); break;
    case ALU:
        if (r->n && reg[r->r[0]] & (r->r[0] < 32 ? 1 : ~0ull)) report("shift count", pc);
        s = any(r->src, r->addr) || (r->fl & FR && flags);
        reg[r->dst] = s ? ones(r->fl & PART ? vl : r->dw) : 0; /* PART: all of an SVE vector */
        if (r->fl & FW) flags = s;
        if (r->fl & (QC | SLOW)) fpsr |= s;
        if (s && r->fl & SLOW) report("variable time", pc);
        break;
    case LANES:
        if (r->fl & COUNT && reg[r->r[r->n - 1]]) report("shift count", pc);
        for (int e = 0; e * width < r->dw; e++)
            for (int i = 0; i < r->n; i++)
                if (reg[r->r[i]] >> (r->from[i].first + e * r->from[i].stride) & ones(r->from[i].size)) t |= ones(width) << (r->sh + e * width);
        s = !!t;
        reg[r->dst] = (reg[r->dst] & (ones(r->sh) | (r->fl & IND ? ~ones(16) : 0))) | t; /* IND: QEMU 11.1 keeps the bytes from 16 on */
        if (r->fl & QC) fpsr |= s;
        break;
    case PERMUTE:
        for (int i = 0; i < r->dw; i++) t |= (reg[r->r[r->map[i] / 16]] >> r->map[i] % 16 & 1) << i;
        s = !!(reg[r->dst] = t);
        break;
    case TABLE: /* width registers from sh on, indexed by the bytes of r[0]; IND: others keep the result's byte */
        for (int i = 0, k; i < r->dw; i++)
            t |= ((reg[r->r[0]] >> i | ((k = index_[i]) < 16 * width ? reg[32 + (r->sh + k / 16) % 32] >> k % 16 : r->fl & IND ? reg[r->dst] >> i : 0)) & 1) << i;
        s = !!(reg[r->dst] = t);
        break;
    case COPY: s = !!(reg[r->dst] = reg[r->r[0]] >> r->sh & ones(r->width)); break;
    case INSERT:
        t = reg[r->r[0]] >> r->sh & ones(r->width);
        s = !!t;
        reg[r->dst] = (reg[r->dst] & ~(ones(r->width) << r->dw)) | t << r->dw;
        break;
    case LOAD:
        for (int i = 0, bad = s; i < r->n; i++) {
            t = bad ? ones(r->fl & PART ? vl : width) : load(acc_lo + i * width, width);
            reg[r->r[i]] = r->fl & IND ? (reg[r->r[i]] & ~(ones(r->width) << r->sh)) | t << r->sh : t;
            s |= !!t;
        }
        break;
    case LOADX:
        s |= !!load(acc_lo, bytes);
        for (int i = 0; i < r->n; i++) reg[r->r[i]] = s ? ones(r->dw) : 0;
        break;
    case LOADN: /* elements go to the registers in turn; IND: one lane; EXCL: one element to all lanes */
        for (int i = 0, bad = s; i < r->n; i++) {
            reg[r->r[i]] &= r->fl & IND ? ~(ones(width) << r->sh) : 0;
            for (int e = 0; e * width < r->dw; e++) {
                t = bad ? ones(width) : load(acc_lo + (i + (r->fl & EXCL ? 0 : e * r->n)) * width, width);
                reg[r->r[i]] |= t << (r->sh + e * width);
                s |= !!t;
            }
        }
        break;
    case STORE:
        if (r->fl & EXCL) reg[r->dst] = 0;
        for (int i = 0; i < r->n; i++) {
            t = reg[r->r[i]] >> r->sh & ones(width);
            store(acc_lo + i * width, width, t);
            s |= !!t;
        }
        break;
    case STOREN:
        for (int i = 0; i < r->n; i++)
            for (int e = 0; e * width < r->dw; e++) {
                t = reg[r->r[i]] >> (r->sh + e * width) & ones(width);
                store(acc_lo + (i + e * r->n) * width, width, t);
                s |= !!t;
            }
        break;
    case ATOMIC:
        t = s ? ones(r->width) : load(acc_lo, r->width);
        s |= t || any(r->src, 0);
        store(acc_lo, r->width, (r->fl & IND ? any(r->src, 0) : s) ? ~0ull : 0);
        reg[r->dst] = t;
        break;
    case COND:
        if ((s = r->n ? !!(reg[r->r[0]] >> r->sh & ones(r->width)) : flags)) report("branch", pc);
        break;
    case JUMP:
    case CALL:
    case RET:
        if ((s = !!any(r->src, 0))) report("target", pc);
        if (r->kind == CALL) {
            reg[30] = 0;
            if (depth < 4096) stack[depth++] = pc + 4;
        } else
            for (u64 i = depth; i > 0; i--)
                if (stack[i - 1] == next) {
                    depth = i - 1;
                    break;
                }
        break;
    case ADDR: flags &= !(r->fl & FW); break;
    case ZVA: wipe(acc_lo, acc_n); break;
    case SVC:
        if (any(r->src, 0)) report("system call", pc);
        reg[0] = 0;
        if ((i64)value(0) >= 0 && ((t = (u32)value(8)) == GETRANDOM || t == MMAP || t == MUNMAP || (t == MADVISE && value(2) == 4))) wipe(t == MMAP ? value(0) : argument, value(1));
        break;
    case FROM_FPSR: reg[r->dst] = (s = fpsr) ? 15 : 0; break;
    case TO_FPSR: s = fpsr = !!any(r->src, 0); break;
    case DIT:
        if (r->n && reg[r->r[0]]) report("mode", pc);
        dit = r->n ? value(r->r[0]) >> 24 & 1 : r->sh;
        break;
    }
    reg[64] = 0;
    if (s && pc >= H.lo && pc < H.hi) {
        met[(pc - H.lo) / 4] = 1;
        if (!dit) report(dit_off, pc);
    }
    path = ((path ^ pc) * 0x9e3779b97f4a7c15 + acc_lo) * 0x9e3779b97f4a7c15 + acc_n, path ^= path >> 29;
    mix(pc), mix(acc_lo), mix_register(r->dst);
    for (int i = 0; r->kind >= LOAD && r->kind <= LOADN && i < r->n; i++) mix_register(r->r[i]);
    if (r->fl & FW && !flags) mix(C.nzcv);
    if (trace.fd >= 0) emit(&trace, (u64[]){pc, last}, 16);
    if (!told) hash = hash * 31 + last;
    if (decides) chosen = ((chosen ^ next) * 0x9e3779b97f4a7c15 + acc_lo) * 0x9e3779b97f4a7c15;
    for (u64 set = decides && r->kind == ADDR ? r->addr & 0xffffffff : 0; set; set &= set - 1) chosen = chosen * 31 + value(__builtin_ctzll(set));
    whole = whole * 31 + last, last = 0, decides = 0;
    steps++, (void)w;
}
static int dit_is_set(void) {
    u64 bit = 0;
    if (hwcap[0] >> 24 & 1) __asm__ volatile("mrs %0, s3_3_c4_c2_5" : "=r"(bit));
    return bit >> 24 & 1;
}
static void make_room(void) {
    if (vl > 64) stop("vectors of more than 512 bits", 8 * vl);
    met = take((H.hi - H.lo) / 4), pieces = take(8 << 22), found = take(PLACES * sizeof *found), in_order = take(PLACES * 8);
}
