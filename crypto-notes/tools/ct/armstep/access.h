/* access.h: the bytes that an instruction reads or writes, from its word and the registers before it runs. */
enum { NONE, READS, WRITES, BOTH, PREFETCH };
typedef struct {
    u64 at;
    int n;          /* bytes from at on; -1: a form that is not decoded */
    u8 kind, piece; /* piece: log2 of the bytes of a register or element */
} Access;
static u64 zva; /* bytes of dc zva */
static const u8 *predicate(int p);
static inline i64 field(u32 w, int high, int low) { return (int32_t)(w << (31 - high)) >> (31 - high + low); } /* signed */
static inline u32 bits(u32 w, int high, int low) { return w << (31 - high) >> (31 - high + low); }
static inline int is_zva(u32 w) { return w >> 5 == 0xd50b7420 >> 5; }
static inline int touches(u32 w) { return (w & 0x0a000000) == 0x08000000 || (w & 0x9e000000) == 0x84000000 || is_zva(w); }

/* Elements under a predicate, which has to select the first ones. */
static int selected(u32 w, int size) {
    const u8 *p = predicate(bits(w, 12, 10));
    int n = 0;
    for (int i = 0; i < vl; i += 1 << size)
        if (p[i / 8] >> i % 8 & 1 && n++ << size != i) return -1;
    return n;
}
static Access scalable(u32 w, u64 base, u64 index) {
    int group = bits(w, 31, 29), op = bits(w, 15, 13), high = bits(w, 24, 23), low = bits(w, 22, 21), kind = group == 7 ? WRITES : READS;
    if (!vl) return (Access){0, -1};
    if (bits(w, 24, 22) == 6 && group != 5 && group != 6 && (op == 2 || (op == 0 && !(w & 16)))) { /* ldr and str of a vector or a predicate */
        int n = op ? vl : vl / 8;
        return (Access){base + (field(w, 21, 16) * 8 + bits(w, 12, 10)) * n, n, kind, 0};
    }
    int broadcast = group == 4 && w >> 22 & 1 && op >= 4, offset = op == (group == 7 ? 7 : 5) && !(w >> 20 & 1), indexed = op == 2 && bits(w, 20, 16) != 31;
    if (broadcast) low = op & 3;
    else if ((group != 5 && group != 7) || !(offset || indexed) || (group == 7 && high > low)) return (Access){0, -1};
    int memory = high <= low ? high : 3 - high, size = high <= low ? low : 3 - low, n = selected(w, size); /* high > low: with sign extension */
    if (n < 0) return (Access){0, -1};
    if (broadcast) return (Access){base + (bits(w, 21, 16) << memory), !!n << memory, kind, memory};
    return (Access){base + ((offset ? field(w, 19, 16) * (vl >> size) : index) << memory), n << memory, kind, memory};
}
/* x: the general registers and, as x[31], the stack pointer */
static Access access_of(u32 w, u64 pc, const u64 *x) {
    u64 base = x[bits(w, 9, 5)], index = bits(w, 20, 16) == 31 ? 0 : x[bits(w, 20, 16)];
    int size = w >> 30, vector = w >> 26 & 1, opc = bits(w, 23, 22), kind = w >> 22 & 1 ? READS : WRITES, op = bits(w, 15, 12);
    if ((w & 0x3a000000) == 0x38000000) { /* one register */
        int scale = vector && opc & 2 ? 4 : size, how = bits(w, 11, 10);
        if (!vector) kind = !opc ? WRITES : size == 3 && opc == 2 ? PREFETCH : READS;
        if (w >> 24 & 1) return (Access){base + ((u64)bits(w, 21, 10) << scale), 1 << scale, kind, scale};
        if (!(w >> 21 & 1)) return (Access){base + (how == 1 ? 0 : field(w, 20, 12)), 1 << scale, kind, scale};
        if (how == 0) return (Access){base, vector || (op > 8 && op != 12) ? -1 : 1 << size, op == 12 ? READS : BOTH, size}; /* atomic; ldapr */
        if (how != 2 || (kind == PREFETCH && bits(w, 4, 3) == 3)) return (Access){0, -1};
        if (!(op & 2)) index = op & 8 ? (u64)(int32_t)index : (u32)index;
        return (Access){base + (index << (op & 1 ? scale : 0)), 1 << scale, kind, scale};
    }
    if ((w & 0x3a000000) == 0x28000000) { /* pair */
        int scale = 2 + (vector ? size : size >> 1);
        if (size == 3 || (size == 1 && !vector && kind == WRITES)) return (Access){0, -1};
        return (Access){base + (bits(w, 24, 23) == 1 ? 0 : field(w, 21, 15) * (1 << scale)), 2 << scale, kind, scale};
    }
    if ((w & 0xbf000000) == 0x0c000000) { /* whole vector registers */
        int regs = "\4\0\4\0\3\0\3\1\2\0\2\0\0\0\0"[op], scale = 3 + size;
        return (Access){base, regs ? regs << scale : -1, kind, scale};
    }
    if ((w & 0xbf000000) == 0x0d000000) { /* one lane of each register */
        int scale = op >> 2 == 3 ? bits(w, 11, 10) : op >> 2 == 2 ? 2 + (w >> 10 & 1) : op >> 2;
        return (Access){base, ((op & 2) + (w >> 21 & 1) + 1) << scale, kind, scale};
    }
    if ((w & 0x3f000000) == 0x08000000) { /* exclusive, ordered, compare and swap */
        if (!(w >> 21 & 1)) return (Access){base, 1 << size, kind, size};
        if (opc & 2) return (Access){base, 1 << size, BOTH, size};
        return size & 2 ? (Access){base, 2 << size, kind, size} : (Access){base, 8 << size, BOTH, 2 + size};
    }
    if ((w & 0x3f200c00) == 0x19000000) return (Access){base + field(w, 20, 12), 1 << size, opc ? READS : WRITES, size}; /* ldapur, stlur */
    if ((w & 0x3b000000) == 0x18000000) { /* literal */
        int scale = vector ? 2 + size : 2 + (size & 1);
        return (Access){pc + field(w, 23, 5) * 4, vector && size == 3 ? -1 : 1 << scale, !vector && size == 3 ? PREFETCH : READS, scale};
    }
    if (is_zva(w)) return (Access){(bits(w, 4, 0) == 31 ? 0 : x[bits(w, 4, 0)]) & -zva, zva, WRITES, __builtin_ctzll(zva)};
    return w >> 27 & 1 ? (Access){0, -1} : scalable(w, base, index);
}
