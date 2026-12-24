/* run.h: executes one instruction on the state in C.  Vector registers, predicates, FPCR, FPSR, DIT and the thread pointer stay in the processor. */
#include "base.h"
#include "access.h"
__attribute__((used, aligned(64))) static struct {
    u64 x[32], nzcv, target, sp, lr, fp, pc; /* x[31]: the stack pointer; target to fp: for enter and leave */
} C;
/* enterB loads all general registers but xB and jumps to target, which holds the instruction and a branch to leaveB.  The instruction does not name xB. */
extern const u32 enter19[], enter20[], leave19[], leave20[], read_q[], read_z[], read_p[], load_p[];
__asm__(".macro PAIR one, two, a, b, base\n .if \\a == \\base\n \\one x\\b, [x\\base, #8 * \\b]\n .elseif \\b == \\base\n \\one x\\a, [x\\base, #8 * \\a]\n"
        " .else\n \\two x\\a, x\\b, [x\\base, #8 * \\a]\n .endif\n.endm\n"
        ".macro ALL one, two, base\n PAIR \\one, \\two, 0, 1, \\base\n PAIR \\one, \\two, 2, 3, \\base\n PAIR \\one, \\two, 4, 5, \\base\n PAIR \\one, \\two, 6, 7, \\base\n"
        " PAIR \\one, \\two, 8, 9, \\base\n PAIR \\one, \\two, 10, 11, \\base\n PAIR \\one, \\two, 12, 13, \\base\n PAIR \\one, \\two, 14, 15, \\base\n"
        " PAIR \\one, \\two, 16, 17, \\base\n PAIR \\one, \\two, 18, 19, \\base\n PAIR \\one, \\two, 20, 21, \\base\n PAIR \\one, \\two, 22, 23, \\base\n"
        " PAIR \\one, \\two, 24, 25, \\base\n PAIR \\one, \\two, 26, 27, \\base\n PAIR \\one, \\two, 28, 29, \\base\n \\one x30, [x\\base, #240]\n.endm\n"
        ".macro OF_C r\n adrp x\\r, C\n add x\\r, x\\r, :lo12:C\n.endm\n"
        ".irp b,19,20,21,22,23,24,25,26,27\n.p2align 6\n"
        "enter\\b: OF_C \\b\n mov x0, sp\n stp x0, x30, [x\\b, #272]\n str x29, [x\\b, #288]\n ldp x0, x1, [x\\b, #248]\n mov sp, x0\n msr nzcv, x1\n"
        " ALL ldr, ldp, \\b\n ldr x\\b, [x\\b, #264]\n br x\\b\n"
        "leave\\b: OF_C \\b\n ALL str, stp, \\b\n mov x0, sp\n mrs x1, nzcv\n stp x0, x1, [x\\b, #248]\n ldp x0, x30, [x\\b, #272]\n mov sp, x0\n ldr x29, [x\\b, #288]\n ret\n.endr\n"
        "read_q: .irp i," EACH_32 "\n str q\\i, [x0]\n ret\n .endr\n read_z: .irp i," EACH_32 "\n str z\\i, [x0]\n ret\n .endr\n"
        "read_p: .irp i," EACH_16 "\n str p\\i, [x0]\n ret\n .endr\n load_p: .irp i," EACH_16 "\n ldr p\\i, [x0]\n ret\n .endr\n");
static inline void through(const u32 *code, const void *at) {
    register const void *x0 __asm__("x0") = at;
    __asm__ volatile("blr %1" ::"r"(x0), "r"(code) : "x30", "memory");
}
static inline const u8 *vector(int v) { /* 16 bytes, or vl */
    static u8 b[256] __attribute__((aligned(16)));
    return through((vl ? read_z : read_q) + 2 * v, b), b;
}
static const u8 *predicate(int p) {
    static u8 b[32];
    return through(read_p + 2 * p, b), b;
}

enum { SPARE = 15, BRANCH = 16, MEMORY = 32, LITERAL = 64, OTHER = 128 }; /* SPARE: B - 19 */
static u32 (*slots)[2]; /* within reach of a branch to leaveB */
static volatile int fault; /* the signal that the instruction raised */
static inline u32 branch(u64 from, u64 to) { return 0x14000000 | ((to - from) >> 2 & 0x3ffffff); }
static inline int is_svc(u32 w) { return (w & 0xffe0001f) == 0xd4000001; }
static inline int exclusive(u32 w) { return (w & 0x3f800000) == 0x08000000 && (!(w >> 21 & 1) || w >> 31); }
static u64 midr; /* if not 0, what the program reads from MIDR_EL1 */
static inline int is_midr(u32 w) { return w >> 5 == 0xd5380000 >> 5; }
static inline int signs(u32 w) { return (w & 0xffffff1f) == 0xd503231f || (w & 0xfffffbff) == 0xd65f0bff; } /* paciasp, autiasp and their like; retaa, retab */
static inline int is_address(u32 w) { return (w & 0x1f000000) == 0x10000000; }
/* Writes the copy of w that slot i executes.  Exclusive accesses lose the monitor and succeed.  A literal is read through x0 or x1.
 * Return addresses are not signed, since the keys differ between runs. */
static int prepare(u64 i, u32 w) {
    u32 named = 3u << bits(w, 4, 0) | 3u << bits(w, 9, 5) | 3u << bits(w, 14, 10) | 3u << bits(w, 20, 16), copy = w;
    int spare = __builtin_ctz(~named >> 19), class = spare | MEMORY * touches(w);
    if ((w & 0x1c000000) == 0x14000000 && bits(w, 31, 25) != 0x6a) class |= BRANCH;
    if (is_svc(w) || is_address(w) || (midr && is_midr(w)) || (exclusive(w) && !(w >> 22 & 1))) class |= OTHER;
    if (exclusive(w)) copy = w >> 21 & 1 ? 0x29000000 | (w >> 30 & 1) << 31 | (w & 0x407fff) : w | 1 << 23 | 31 << 16 | 1 << 15 | 31 << 10;
    if (signs(w)) copy = 0xd503201f;
    if ((w & 0x3b000000) == 0x18000000) {
        static const u32 by_register[] = {0xb9400000, 0xf9400000, 0xb9800000, 0xf9800000, 0xbd400000, 0xfd400000, 0x3dc00000, 0};
        class |= LITERAL, copy = by_register[(w >> 26 & 1) * 4 + (w >> 30)] | !(w & 31) << 5 | (w & 31);
    }
    slots[i][0] = copy, slots[i][1] = branch((u64)&slots[i][1], (u64)(leave19 + spare * (leave20 - leave19)));
    return class;
}
static inline void execute(u64 i, int spare) {
    register const u32 *x16 __asm__("x16") = enter19 + spare * (enter20 - enter19);
    C.target = (u64)slots[i];
    __asm__ volatile("blr %0" : "+r"(x16)::"x0", "x1", "x2", "x3", "x4", "x5", "x6", "x7", "x8", "x9", "x10", "x11", "x12", "x13", "x14", "x15", "x17", "x18", "x19", "x20",
                     "x21", "x22", "x23", "x24", "x25", "x26", "x27", "x28", "x30", "cc", "memory");
}
static inline u64 general(int r) { return r == 31 ? 0 : C.x[r]; }
static inline int holds(int cond) {
    int n = C.nzcv >> 31 & 1, z = C.nzcv >> 30 & 1, c = C.nzcv >> 29 & 1, v = C.nzcv >> 28 & 1, t;
    switch (cond >> 1) {
    case 0: t = z; break;
    case 1: t = c; break;
    case 2: t = n; break;
    case 3: t = v; break;
    case 4: t = c && !z; break;
    case 5: t = n == v; break;
    case 6: t = n == v && !z; break;
    default: return 1;
    }
    return t ^ (cond & 1);
}
static inline u64 jump(u32 w, u64 pc) { /* the next address */
    if ((w & 0x7c000000) == 0x14000000) {
        if (w >> 31) C.x[30] = pc + 4;
        return pc + field(w, 25, 0) * 4;
    }
    if (w >> 24 == 0x54) return pc + (holds(w & 15) ? field(w, 23, 5) * 4 : 4);
    u64 v = general(w & 31);
    if ((w & 0x7e000000) == 0x34000000) return pc + (!(w >> 31 ? v : (u32)v) == !(w >> 24 & 1) ? field(w, 23, 5) * 4 : 4);
    if ((w & 0x7e000000) == 0x36000000) return pc + ((v >> ((w >> 31) * 32 + bits(w, 23, 19)) & 1) == (w >> 24 & 1) ? field(w, 18, 5) * 4 : 4);
    if (signs(w)) return C.x[30];
    if ((w & 0xff9ffc1f) != 0xd61f0000 || bits(w, 22, 21) == 3) stop("a branch that is not interpreted at", pc); /* br, blr and ret remain */
    v = general(bits(w, 9, 5));
    if (bits(w, 22, 21) == 1) C.x[30] = pc + 4;
    return v;
}
static void system_call(void);
/* Runs the instruction w at C.pc, prepared in slot i, whose access is a. */
static inline void step(u64 i, u32 w, int class, const Access *a) {
    u64 pc = C.pc;
    C.pc = pc + 4;
    if (class & BRANCH) {
        C.pc = jump(w, pc);
    } else if (class & LITERAL) {
        u64 through = !(w & 31), kept = C.x[through];
        C.x[through] = a->at, execute(i, class & SPARE), C.x[through] = kept;
    } else if (!(class & OTHER)) {
        execute(i, class & SPARE);
    } else if (is_svc(w)) {
        system_call();
    } else if (is_midr(w)) {
        if ((w & 31) != 31) C.x[w & 31] = midr;
    } else if (is_address(w)) {
        i64 d = field(w, 23, 5) * 4 + bits(w, 30, 29);
        if ((w & 31) != 31) C.x[w & 31] = w >> 31 ? (pc & ~4095ull) + d * 4096 : pc + d;
    } else {
        execute(i, class & SPARE);
        if (!fault && bits(w, 20, 16) != 31) C.x[bits(w, 20, 16)] = 0;
    }
}

/* An instruction that raises a signal is passed over, and fault says which. */
static u64 n_slots;
static void raised(int signal, void *info, u64 *context) {
    u64 *pc = context + 55; /* in uc_mcontext */
    (void)info;
    if (*pc - (u64)slots >= 8 * n_slots) stop("the tool faults at", *pc);
    fault = signal, *pc += 4;
}
static struct { u64 action[32][4], stack[3], mask; } program_signals;
static void catch_signals(int on) {
    static u8 stack[1 << 16];
    u64 action[4] = {(u64)raised, 0x48000004 /* own stack, not deferred, with context */}, alternate[3] = {(u64)stack, 0, sizeof stack}, others = ~0x4d8ull; /* SIGILL, SIGTRAP, SIGBUS, SIGFPE, SIGSEGV */
    SYS(SIGMASK, 2, on ? &others : &program_signals.mask, on ? &program_signals.mask : NULL, 8);
    SYS(SIGALTSTACK, on ? alternate : program_signals.stack, on ? program_signals.stack : NULL);
    for (int s = 1; s < 32; s++)
        if (0x4d8 >> (s - 1) & 1) SYS(SIGACTION, s, on ? action : program_signals.action[s], on ? program_signals.action[s] : NULL, 8);
}
static u64 hwcap[2], page_size;
static void read_vl(void) {
    u64 n = 0;
    if (hwcap[0] >> 22 & 1) __asm__ volatile(".arch_extension sve\n rdvl %0, #1" : "=r"(n));
    vl = n;
}
/* The features of the processor, from the vector behind the environment, and room for n slots below the tool's code. */
static u64 *probe(char **env, u64 n) {
    extern char __executable_start[];
    while (*env) env++;
    u64 *aux = (u64 *)(env + 1), id;
    for (u64 *a = aux; *a; a += 2)
        if (*a == 16 || *a == 26) hwcap[*a == 26] = a[1];
        else if (*a == 6) page_size = a[1];
    read_vl();
    __asm__("mrs %0, dczid_el0" : "=r"(id));
    zva = 4 << (id & 15);
    n_slots = n, n = (8 * n + 0xffff) & ~0xffffull;
    if (n > 120 << 20) stop("too much code", n);
    slots = map((u64)__executable_start - n, n, 7);
    return aux;
}
void start(u64 argc, char **argv);
__asm__(".globl _start\n_start: ldr x0, [sp]\n add x1, sp, #8\n bl start\n");
