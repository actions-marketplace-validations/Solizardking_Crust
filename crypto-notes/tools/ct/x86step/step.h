/* step.h: loads a static x86-64 program into this process and steps through it, as ../armstep/step.h does on AArch64.
 *   TOOL table=FILE [stack=MIB] [kernel=1] [tries=1] [the tool's options] -- PROGRAM ARGUMENTS       FILE is written by x86step-table
 * Vector and mask registers, MXCSR and the thread pointer stay in the processor.  The tool that includes this file defines the functions declared first. */
#include "../armstep/base.h"
enum { NONE, READS, WRITES, BOTH, PREFETCH, ACCESSES = 2 };
typedef struct { u64 at, n, mask; u8 kind; } Access; /* n bytes from at on; mask: the mask register of the instruction, or all ones */
typedef struct {
    u8 length, class, by, relative_at, mask, repeated : 1, near : 1, n, spare; /* by: the condition, or the register that holds the target */
    union {
        struct { u8 kind, base, index, scale, fs, spare; uint16_t size; u64 offset; } access[ACCESSES];
        struct { u64 spare[3], target; } jump;
    };
} Row;
static void option(const char *name, const char *value);
static u64 loaded(void);                                /* the address at which stepping begins, each time it is reached */
static void begun(void);
static int before(u64 pc, const Row *w, const Access *a); /* not 0: the program goes on by itself from pc */
static void after(u64 pc, const Row *w, const Access *a); /* C.pc is the next address */
static void ends(void);                                 /* the program exits while it is stepped */

enum { UNKNOWN, PLAIN, JUMP, CONDITIONAL, CALL, RETURN, SYSCALL, RAX = 0, RCX = 1, RDX = 2, RSP = 4, RSI = 6, RDI = 7 };
__attribute__((used, aligned(64))) static struct {
    u64 x[17], flags, target, sp, bp, pc; /* x[16] is zero; flags: ah from lahf, and OF in bit 0 */
} C;
/* enter loads the general registers and flags and jumps to target, which holds a copy of the instruction and a jump to leave. */
void enter(void), leave(void), arrive(void), read_ymm(void *), read_zmm(void *), back_from_signal(void);
extern const u8 read_k[];
__attribute__((used, aligned(16))) static u8 own_stack[1 << 18];
#define OTHERS "rcx,rdx,rbx,rsp,rbp,rsi,rdi,r8,r9,r10,r11,r12,r13,r14,r15"
__asm__(".text\n.macro SAVE\n mov %rax, C(%rip)\n lahf\n seto %al\n mov %ax, C+136(%rip)\n .set at, 8\n .irp r," OTHERS "\n mov %\\r, C+at(%rip)\n .set at, at + 8\n .endr\n.endm\n"
        ".p2align 6\nenter: mov %rsp, C+152(%rip)\n mov %rbp, C+160(%rip)\n mov C+136(%rip), %ax\n add $0x7f, %al\n sahf\n mov C(%rip), %rax\n"
        " .set at, 8\n .irp r," OTHERS "\n mov C+at(%rip), %\\r\n .set at, at + 8\n .endr\n jmp *C+144(%rip)\n"
        "leave: SAVE\n mov C+152(%rip), %rsp\n mov C+160(%rip), %rbp\n ret\n"
        "arrive: SAVE\n lea own_stack+0x40000(%rip), %rsp\n call reached\n"
        "read_ymm: .irp i," EACH_16 "\n vmovdqu %ymm\\i, 32 * \\i(%rdi)\n .endr\n ret\n"
        "read_zmm: .irp i," EACH_32 "\n vmovdqu64 %zmm\\i, 64 * \\i(%rdi)\n .endr\n ret\n"
        ".p2align 3\nread_k: .irp i,0,1,2,3,4,5,6,7\n kmovq %k\\i, %rax\n ret\n .p2align 3\n .endr\n"
        "back_from_signal: mov $15, %eax\n syscall\n"
        ".globl _start\n_start: mov (%rsp), %rdi\n lea 8(%rsp), %rsi\n call start\n");
static inline u64 mask_register(int k) { return ((u64(*)(void))(read_k + 8 * k))(); }
static inline u32 mxcsr(void) {
    u32 v;
    __asm__ volatile("stmxcsr %0" : "=m"(v));
    return v;
}
static inline u64 eflags(void) { return (C.flags >> 8 & 0xd5) | (C.flags & 1) << 11; }

static u64 text, text_end, mark, follower, followed;
static const Row *rows;
static const u8 *code, *diverted; /* as loaded, and with the jump at mark */
static u8 (*slots)[24]; /* one for each byte of code, within 2 GiB of the program and the tool */
static int with_kernel;
static volatile u8 *stepped; /* shared with the process that waits */
static void write_jump(u8 *at, u64 to) { at[0] = 0xe9, memcpy(at + 1, &(u32){to - (u64)at - 5}, 4); }
static inline void execute(u64 pc, const Row *w) {
    u8 *slot = slots[pc - text];
    if (!slot[23]) {
        memcpy(slot, code + (pc - text), w->length), write_jump(slot + w->length, (u64)leave), slot[23] = 1;
        u32 offset;
        if (w->relative_at) memcpy(&offset, slot + w->relative_at, 4), offset += pc - (u64)slot, memcpy(slot + w->relative_at, &offset, 4);
    }
    C.target = (u64)slot;
    __asm__ volatile("call enter" ::: "rax", "rcx", "rdx", "rbx", "rsi", "rdi", "r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15", "cc", "memory");
}
static inline int holds(int condition) { /* o no b ae e ne be a s ns p np l ge le g */
    int o = C.flags & 1, c = C.flags >> 8 & 1, p = C.flags >> 10 & 1, z = C.flags >> 14 & 1, s = C.flags >> 15 & 1;
    return ((int[]){o, c, z, c | z, s, p, s ^ o, z | (s ^ o)}[condition >> 1] ^ condition) & 1;
}
static inline void accesses(const Row *w, Access *a) {
    for (int i = 0; i < w->n; i++) {
        u64 base = 0;
        if (w->access[i].fs) __asm__("mov %%fs:0, %0" : "=r"(base)); /* the thread's block begins with its own address */
        a[i].at = base + C.x[w->access[i].base] + C.x[w->access[i].index] * w->access[i].scale + w->access[i].offset;
        a[i].n = w->access[i].size * (w->repeated ? C.x[RCX] : 1), a[i].kind = w->access[i].kind, a[i].mask = w->mask ? mask_register(w->mask) : ~0ull;
    }
}
static void leave_follower(void);
static void system_call(void) {
    u64 *x = C.x, n = x[RAX];
    if (n == EXIT || n == EXIT_GROUP) leave_follower(), ends();
    if (n == CLONE || n == CLONE3 || n == FORK || n == VFORK || n == EXECVE || n == SIGRETURN) x[RAX] = -38;
    else if (n == SIGALTSTACK || n == SIGMASK || (n == SIGACTION && x[RSI])) x[RAX] = 0; /* no signal reaches the program while it is stepped */
    else x[RAX] = kernel(n, x[RDI], x[RSI], x[RDX], x[10], x[8], x[9]);
    x[RCX] = C.pc, x[11] = eflags() | 0x202;
}
static inline void step(u64 pc, const Row *w, const Access *a) {
    u64 next = C.pc = pc + w->length;
    switch (w->class) {
    case PLAIN: execute(pc, w); break;
    case CONDITIONAL: C.pc = holds(w->by) ? w->jump.target : next; break;
    case SYSCALL: system_call(); break;
    case RETURN: C.pc = *(u64 *)C.x[RSP], C.x[RSP] += 8; break;
    default:
        C.pc = w->near ? w->jump.target : w->by != 16 ? C.x[w->by] : *(u64 *)a[a[0].kind != READS].at;
        if (w->class == CALL) *(u64 *)(C.x[RSP] -= 8) = next;
    }
}

/* kernel=1, a test of the tool: a copy of the process runs the program's own code under the kernel's single steps and has to show the same registers after each. */
static const u8 place[16] = {10, 11, 12, 5, 19, 4, 13, 14, 9, 8, 7, 6, 3, 2, 1, 0}; /* in user_regs_struct; 16: rip, 18: eflags */
static void leave_follower(void) {
    if ((i64)follower > 0) SYS(KILL, follower, 9), SYS(WAIT4, follower, 0, 0, 0), follower = 0;
}
static void make_follower(void) {
    u64 g[27];
    if (!(follower = SYS(CLONE, 17))) SYS(MPROTECT, mark & -4096ull, 8192, 7), memcpy((void *)mark, code + (mark - text), 5), SYS(PTRACE, 0), SYS(KILL, SYS(GETPID), 19);
    if ((i64)follower < 0) stop("no copy of the process", 0);
    SYS(WAIT4, follower, 0, 0, 0), SYS(PTRACE, 12, follower, 0, g);
    for (int i = 0; i < 16; i++) g[place[i]] = C.x[i];
    g[15] = -1, g[16] = C.pc, g[18] = (g[18] & ~0x8d5ull) | eflags(), SYS(PTRACE, 13, follower, 0, g);
}
static void follow(u64 pc, const Row *w) {
    static u8 state[1 << 14], z[32][64];
    static u64 where[3];
    u64 g[27];
    const u8 *b = code + (pc - text);
    if (w->class == SYSCALL || (b[0] == 0x0f && (b[1] == 0x31 || b[1] == 0xa2))) return leave_follower(), make_follower(); /* not repeatable: also rdtsc and cpuid */
    do SYS(PTRACE, 9, follower, 0, 0), SYS(WAIT4, follower, 0, 0, 0), SYS(PTRACE, 12, follower, 0, g);
    while (w->repeated && g[16] == pc);
    SYS(PTRACE, 0x4204, follower, 0x202, ((u64[]){(u64)state, sizeof state})), read_zmm(z);
    for (int i = 0; !where[2]; i++) { /* the places of bits 128 to 255, of the mask registers and of bits 256 to 511; registers 16 to 31 follow */
        u32 a = 13, at, c = (int[]){2, 5, 6}[i], d;
        __asm__("cpuid" : "+a"(a), "=b"(at), "+c"(c), "=d"(d));
        where[i] = at;
    }
    u64 differ = (g[16] ^ C.pc) | ((g[18] & 0x8d5) ^ eflags()) | (*(u32 *)(state + 24) ^ mxcsr());
    for (int i = 0; i < 16; i++) {
        differ |= g[place[i]] ^ C.x[i];
        for (int k = 0; k < 64; k++)
            differ |= (z[i][k] ^ state[k < 16 ? 160 + 16 * i + k : k < 32 ? where[0] + 16 * i + k - 16 : where[2] + 32 * i + k - 32]) | (z[16 + i][k] ^ state[where[2] + 512 + 64 * i + k]);
        if (i < 8) differ |= mask_register(i) ^ *(u64 *)(state + where[1] + 8 * i);
    }
    if (differ) leave_follower(), stop("the kernel's step differs at", pc);
    followed++;
}

static volatile int trying, fault;
static void raised(int signal, void *info, u64 *context) {
    (void)info;
    if (!trying) leave_follower(), stop("a signal before", C.pc);
    fault = signal, context[21] = (u64)leave; /* rip in uc_mcontext */
}
/* tries=1, a test of the table: an instruction with one access through a base register is first run with the bytes named at the start and at the end of pages
 * between pages without access, where it may not fault, and one byte further out, where it has to.  On read-only pages writes alone have to fault. */
static u64 tried;
static int with_tries;
static int faults(u64 pc, const Row *w, u64 moved) {
    static u8 state[1 << 14] __attribute__((aligned(64)));
    u64 kept[18];
    memcpy(kept, &C, sizeof kept), C.x[w->access[0].base] += moved, trying = 1, fault = 0;
    __asm__ volatile("xsave %0" : "=m"(state) : "a"(0xe7), "d"(0));
    execute(pc, w);
    __asm__ volatile("xrstor %0" ::"m"(state), "a"(0xe7), "d"(0));
    return memcpy(&C, kept, sizeof kept), trying = 0, fault == 11 || fault == 7;
}
static void try_access(u64 pc, const Row *w, const Access *a) {
    static u8 *page;
    enum { SIZE = 0x10000 };
    if (slots[pc - text][23] || w->class != PLAIN || w->n != 1 || w->repeated || w->mask || a->kind == PREFETCH || w->access[0].base == 16 || w->access[0].base == w->access[0].index) return;
    if (!page) page = (u8 *)take(3 * SIZE) + SIZE, SYS(MPROTECT, page - SIZE, SIZE, 0), SYS(MPROTECT, page + SIZE, SIZE, 0);
    u64 low = (u64)page - a->at, high = low + SIZE - a->n;
    memset(page, 0, 64), memset(page + SIZE - 64, 0, 64); /* a value that MXCSR takes */
    int wrong = faults(pc, w, low) || faults(pc, w, high) || !faults(pc, w, low - 1) || !faults(pc, w, high + 1);
    SYS(MPROTECT, page, SIZE, 1), wrong |= faults(pc, w, low) != (a->kind != READS), SYS(MPROTECT, page, SIZE, 3);
    if (wrong) leave_follower(), stop("the access is not as the table has it at", pc);
    tried++;
}
static struct { u64 action[32][4], stack[3], mask; } program_signals;
static void catch_signals(int on) {
    static u8 stack[1 << 16];
    u64 action[4] = {(u64)raised, 0x4c000004 /* own stack, not deferred, with context */, (u64)back_from_signal}, alternate[3] = {(u64)stack, 0, sizeof stack}, others = ~0x4d8ull;
    SYS(SIGMASK, 2, on ? &others : &program_signals.mask, on ? &program_signals.mask : NULL, 8);
    SYS(SIGALTSTACK, on ? alternate : program_signals.stack, on ? program_signals.stack : NULL);
    for (int s = 1; s < 32; s++)
        if (0x4d8 >> (s - 1) & 1) SYS(SIGACTION, s, on ? action : program_signals.action[s], on ? program_signals.action[s] : NULL, 8);
}
static void go_on(void) { C.target = C.pc, enter(); }
static void unchanged(void) {
    for (u64 at = text; at < text_end; at++)
        if (*(u8 *)at != diverted[at - text]) leave_follower(), stop("the code has changed at", at);
}
void reached(void) {
    C.pc = mark, *stepped = 1, catch_signals(1);
    unchanged();
    if (with_kernel) make_follower();
    begun();
    for (;;) {
        u64 pc = C.pc;
        if (pc - text >= text_end - text || !rows[pc - text].class) leave_follower(), stop("no instruction that the table has at", pc);
        const Row *w = &rows[pc - text];
        Access a[ACCESSES] = {0};
        accesses(w, a);
        for (int i = 0; i < w->n; i++)
            if ((a[i].kind == WRITES || a[i].kind == BOTH) && a[i].n && (a[i].at - text < text_end - text || text - a[i].at < a[i].n)) leave_follower(), stop("a store to code at", pc);
        if (before(pc, w, a)) break;
        if (with_tries) try_access(pc, w, a);
        step(pc, w, a);
        if (w->class == SYSCALL) unchanged();
        if (follower) follow(pc, w);
        after(pc, w, a);
    }
    leave_follower(), catch_signals(0), go_on();
}

/* The program exits by itself, so another process waits for it and fails the run if no step was made. */
static void wait_for_program(void) {
    if ((u64)(stepped = (u8 *)SYS(MMAP, 0x1f00000000, 4096, 3, 0x100021, -1, 0)) != 0x1f00000000) stop("cannot map", 0x1f00000000);
    i64 child = SYS(CLONE, 17);
    int status = 0;
    if (!child) return (void)SYS(PRCTL, 1 /* ends with its parent */, 9);
    if (SYS(WAIT4, child, &status, 0, 0) != child) stop("no process for the program", 0);
    if (!status && !*stepped) stop("the program exits before the first address", mark);
    SYS(EXIT_GROUP, status & 127 ? 128 + (status & 127) : status >> 8);
}

typedef struct { u32 type, flags; u64 offset, at, physical, in_file, size, align; } Segment;
void start(u64 argc, char **argv) {
    u64 k = 1, stack = 64, size = 0, low = -1, high = 0, headers = 0, held = 0, *table = NULL;
    for (; k < argc && !same(argv[k], "--"); k++) {
        char *value = argv[k];
        while (*value && *value != '=') value++;
        if (*value) *value++ = 0;
        if (same(argv[k], "table")) {
            int fd = open_file(value, 0);
            table = fd < 0 ? NULL : (u64 *)SYS(MMAP, 0x1800000000, held = SYS(LSEEK, fd, 0, 2), 1, 0x100002, fd, 0), SYS(CLOSE, fd);
        } else if (same(argv[k], "stack")) stack = number(value);
        else if (same(argv[k], "kernel")) with_kernel = number(value);
        else if (same(argv[k], "tries")) with_tries = number(value);
        else option(argv[k], value);
    }
    u8 *file = ++k < argc ? read_file(argv[k], &size) : NULL;
    if (!file || size < 64 || *(u32 *)file != 0x464c457f || *(u32 *)(file + 16) != (62 << 16 | 2)) stop("needs a static x86-64 program at fixed addresses", 0);
    if ((u64)table != 0x1800000000) stop("needs a table", 0);
    u64 *head = (u64 *)file, n_segments = head[7] & 0xffff, *aux = (u64 *)(argv + argc + 1);
    if (head[4] > size || 56 * n_segments > size - head[4]) stop("the headers do not fit", 0);
    Segment *segment = (Segment *)(file + head[4]);
    for (Segment *s = segment; s < segment + n_segments; s++) {
        if (s->type == 3) stop("needs a static program", 0);
        if (s->type != 1) continue;
        if (s->offset > size || s->in_file > size - s->offset || s->in_file > s->size) stop("a segment does not fit", s->at);
        if (s->at < low) low = s->at;
        if (s->at + s->size > high) high = s->at + s->size;
        if (head[4] - s->offset < s->in_file) headers = s->at + head[4] - s->offset;
    }
    low &= ~0xffffull, high = (high + 0xffff) & ~0xffffull, map(low, high - low, 7);
    for (Segment *s = segment; s < segment + n_segments; s++)
        if (s->type == 1) memcpy((void *)s->at, file + s->offset, s->in_file);
    u64 sum = 0xcbf29ce484222325;
    for (u64 i = 0; i < size; i++) sum = (sum ^ file[i]) * 0x100000001b3;
    if (held < sizeof *rows || table[2] != sum) stop("the table is of another program", 0);
    text = table[0], text_end = table[1], rows = (Row *)table + 1, size = text_end - text;
    if (text < low || text_end > high || high > 0x20000000 || size > 1 << 25 || held < sizeof *rows * (size + 1)) stop("the table does not fit, or too much code", size);
    code = memcpy(take(size), (void *)text, size), slots = map(0x20000000, (24 * size + 0xffff) & ~0xffffull, 7);
    mark = loaded();
    if (mark < text || mark + 5 > text_end) stop("the first address is not in the code", mark);
    write_jump((u8 *)mark, (u64)arrive), diverted = memcpy(take(size), (void *)text, size);
    for (Segment *s = segment; s < segment + n_segments; s++) /* read, write, execute: 4, 2, 1 in the file and 1, 2, 4 for the kernel */
        if (s->type == 1) SYS(MPROTECT, s->at & -4096ull, s->size + s->at % 4096, (s->flags >> 2 & 1) | (s->flags & 2) | (s->flags & 1) << 2);
    /* The stack: the vectors at a fixed address, the strings above them. */
    while (*aux++) {}
    u64 top = 0xf00000000, *sp = (u64 *)(top - 0x10000), *p = sp;
    char *string = (char *)top;
    if (!stack || stack > 1024) stop("stack is 1 to 1024 MB", 0);
    map(top - (stack << 20), (stack << 20) + 0x40000, 3), memset(string, 0x5a, 16), memcpy(string + 16, "x86_64", 7), string += 24;
    *p++ = argc - k;
    for (char **from = argv + k; from < (char **)aux; from++) {
        *p++ = *from ? (u64)string : 0;
        for (char *c = *from; c && (u64)string < top + 0x40000 && (*string++ = *c++);) {}
        if ((u64)p > top - 0x1000 || (u64)string == top + 0x40000) stop("arguments too long", 0);
    }
    for (; *aux; aux += 2) {
        u64 key = aux[0], v = key == 3 ? headers : key == 4 ? 56 : key == 5 ? n_segments : key == 7 ? 0 : key == 9 ? head[3] : key == 15 ? top + 16 : key == 25 ? top : key == 31 ? sp[1] : aux[1];
        if (key != 33) *p++ = key, *p++ = v; /* no code from the kernel */
    }
    wait_for_program();
    C.x[RSP] = (u64)sp, C.pc = head[3], go_on();
}
