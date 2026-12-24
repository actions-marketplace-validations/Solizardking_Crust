/* step.h: loads a static AArch64 program into this process and steps through it.  The tool that includes this file defines the functions declared first.
 *   TOOL [hwcap=MASK] [hwcap2=MASK] [midr=VALUE] [stack=MIB] [kernel=1] [the tool's options] -- PROGRAM ARGUMENTS */
#include "run.h"
static void option(const char *name, const char *value);
static u64 loaded(void);                              /* the address at which stepping begins, each time it is reached; 0: at the entry */
static void begun(void);
static int before(u64 pc, u32 w, const Access *a);    /* not 0: the program goes on by itself from pc */
static void after(u64 pc, u32 w, const Access *a);    /* C.pc is the next address; fault is the signal raised, if any */
static int calls(void);                               /* a system call; not 0: the tool has answered it in x0 */
static void ends(void);                               /* the program exits while it is stepped */

static u64 text, text_end, mark, follower, followed;
static u32 *words, *diverted; /* the program's code as loaded, and with the branches to near */
static u8 *classes;
static int with_kernel;
/* Next to the program's code, within reach of its branches: the ways into the tool and back, and a filter for the system calls that the program makes by itself. */
extern const u32 near_code[], near_filter[], near_back[], near_end[], near_call[], near_call_end[];
static u32 *near, *near_next;
#define NEAR(name) (near + (name - near_code))
void reached(void);
__attribute__((used, aligned(16))) static u8 own_stack[1 << 18];
__asm__(".macro SAVED op\n \\op x0, x1, [sp, #16]\n \\op x2, x3, [sp, #32]\n \\op x4, x5, [sp, #48]\n \\op x6, x7, [sp, #64]\n \\op x8, x11, [sp, #80]\n"
        " \\op x12, x13, [sp, #96]\n \\op x14, x15, [sp, #112]\n \\op x16, x17, [sp, #128]\n \\op x18, x30, [sp, #144]\n.endm\n"
        ".p2align 3\nnear_code: stp x16, x17, [sp, #-16]!\n ldr x16, 1f\n br x16\n nop\n1: .quad arrive\n"
        "near_back: ldr x19, 1f\n nop /* the branch */\n1: .quad 0\n"
        "near_filter: stp x9, x10, [sp, #-176]!\n .irp n,278,214,222,220,435,196,94\n sub w9, w8, #\\n\n cbz w9, 1f\n .endr\n ldp x9, x10, [sp], #176\n ret\n"
        "1: SAVED stp\n mrs x9, nzcv\n str x9, [sp, #168]\n add x0, sp, #16\n mov w1, w8\n ldr x9, 2f\n blr x9\n mov x10, x0\n ldr x9, [sp, #168]\n msr nzcv, x9\n SAVED ldp\n"
        " add x30, x30, x10\n ldp x9, x10, [sp], #176\n ret\n .p2align 3\n2: .quad filter\nnear_end:\n"
        /* well below sp, where a new thread of Go finds its arguments */
        "near_call: str x30, [sp, #-240]!\n nop /* bl near_filter */\n ldr x30, [sp], #240\n svc 0\n nop /* back */\n ldr x30, [sp], #240\n nop /* back */\nnear_call_end:\n"
        "arrive: OF_C 16\n ALL str, stp, 16\n ldp x0, x1, [sp], #16\n stp x0, x1, [x16, #128]\n mov x0, sp\n mrs x1, nzcv\n stp x0, x1, [x16, #248]\n"
        " adrp x0, own_stack\n add x0, x0, :lo12:own_stack\n add sp, x0, #0x40, lsl #12\n bl reached\n");
static volatile int threads, shared, waiting; /* waiting: the process, until it is stepped */
static inline int other_threads(void) { return threads; }
static inline int shared_memory(void) { return shared; }
/* So that runs can be compared: fixed bytes from getrandom, and the heap and new mappings at fixed addresses.  If the call is answered in x[0], the result is 12, the distance by which near_call passes over its svc; else 0. */
u64 filter(u64 *x, u64 n) {
    static u64 heap = 0x800000000, next = 0x10000000000;
    if (n == EXIT_GROUP && waiting == kernel(GETPID, 0, 0, 0, 0, 0, 0)) stop("the program exits before the first address", mark);
    if (n == GETRANDOM) return memset((void *)x[0], 0x5a, x[1]), x[0] = x[1], 12;
    if (n == MMAP && !x[0]) x[0] = next, next += (x[1] + 0xffff) & ~0xffffull;
    if (n == CLONE3 || (n == CLONE && x[0] & 0x100)) threads = 1;
    if (n == SHMAT || (n == MMAP && x[3] & 1)) shared = 1;
    if (n != BRK) return 0;
    u64 from = (heap + 0xffff) & ~0xffffull, to = (x[0] + 0xffff) & ~0xffffull;
    if (x[0] >= 0x800000000 && (to > from ? (u64)kernel(MMAP, from, to - from, 3, 0x100022, -1, 0) == from : to == from || !kernel(MUNMAP, to, from - to, 0, 0, 0, 0))) {
        if (x[0] < heap) memset((void *)x[0], 0, (heap < to ? heap : to) - x[0]);
        heap = x[0];
    }
    return x[0] = heap, 12;
}
static void go_on(void) {
    u32 *back = NEAR(near_back);
    back[1] = branch((u64)&back[1], C.pc), *(u64 *)&back[2] = C.x[19], sync_code((u64)back, 16);
    C.target = (u64)back, ((void (*)(void))enter19)();
}

/* kernel=1, a test of the tool: a copy of the process runs the program's own code under the kernel's single steps and has to show the same registers after each. */
typedef struct { u64 x[32], pc, pstate; } General;
enum { OPTIONS = 0x4200, GET = 0x4204, SET, GENERAL = 1, VECTOR, STEP = 9 };
static void registers(int request, int set, void *at, u64 n) { SYS(PTRACE, request, follower, set, ((u64[]){(u64)at, n})); }
static void leave_follower(void) {
    if ((i64)follower > 0) SYS(KILL, follower, 9), SYS(WAIT4, follower, 0, 0, 0), follower = 0;
}
static void place_follower(void) {
    General g;
    registers(GET, GENERAL, &g, sizeof g), memcpy(g.x, C.x, sizeof g.x), g.pc = C.pc, g.pstate = (g.pstate & ~0xf0000000ull) | C.nzcv, registers(SET, GENERAL, &g, sizeof g);
}
static void make_follower(void) {
    if (!(follower = SYS(CLONE, 17))) {
        SYS(MPROTECT, text & -page_size, text_end - (text & -page_size), 7), memcpy((void *)text, words, text_end - text), sync_code(text, text_end - text), SYS(PTRACE, 0);
        __asm__ volatile("brk #0"); /* stops with the SVE state, which a system call would clear */
    }
    if ((i64)follower < 0) stop("no copy of the process", 0);
    SYS(WAIT4, follower, 0, 0, 0), SYS(PTRACE, OPTIONS, follower, 0, 1 << 20 /* ends with the tool */), place_follower();
}
static void follow(u64 pc, u32 w) {
    static struct { u8 v[32][16]; u32 fpsr, fpcr, spare[2]; } f;
    General g;
    if (is_svc(w) || exclusive(w) || w >> 5 == 0xd53be040 >> 5 || is_midr(w)) return leave_follower(), make_follower(); /* not repeatable: also the clock and midr */
    if (fault || signs(w)) return place_follower();
    SYS(PTRACE, STEP, follower, 0, 0), SYS(WAIT4, follower, 0, 0, 0);
    registers(GET, GENERAL, &g, sizeof g), registers(GET, VECTOR, &f, sizeof f);
    u64 fpsr;
    __asm__ volatile("mrs %0, s3_3_c4_c4_1 /* fpsr */" : "=r"(fpsr));
    u64 differ = (g.pc ^ C.pc) | (f.fpsr ^ fpsr) | ((g.pstate ^ C.nzcv) & 0xf0000000);
    for (int i = 0; i < 32; i++) {
        const u8 *v = vector(i);
        differ |= g.x[i] ^ C.x[i];
        for (int k = 0; k < 16; k++) differ |= v[k] ^ f.v[i][k];
    }
    if (differ) leave_follower(), stop("the kernel's step differs at", pc);
    followed++;
}
static inline void poke(u64 at, const void *bytes, u64 n) { /* the tool writes to the program's memory */
    memcpy((void *)at, bytes, n);
    if (follower) SYS(POKE, follower, ((u64[]){at, n}), 1, ((u64[]){at, n}), 1, 0);
}

static u64 argument; /* x0 before the last system call */
static void system_call(void) {
    u64 *x = C.x, n = (u32)x[8];
    argument = x[0];
    if (calls()) return;
    if (n == EXIT || n == EXIT_GROUP) leave_follower(), ends();
    if (n == CLONE || n == CLONE3 || n == EXECVE || n == SIGRETURN) x[0] = -38; /* ENOSYS */
    else if (n == SIGALTSTACK || n == SIGMASK || (n == SIGACTION && x[1])) x[0] = 0; /* no signal reaches the program while it is stepped */
    else if (!filter(x, n)) x[0] = kernel(n, x[0], x[1], x[2], x[3], x[4], x[5]);
    if (n == PRCTL) read_vl();
}
static void run(void) {
    waiting = 0, read_vl(), catch_signals(1);
    for (u64 i = 0; i < (text_end - text) / 4; i++)
        if (((u32 *)text)[i] != diverted[i]) stop("the code has changed at", text + 4 * i);
    if (with_kernel) make_follower();
    begun();
    for (;;) {
        u64 pc = C.pc, i = (pc - text) / 4;
        if (pc - text >= text_end - text || pc % 4) stop("no code at", pc);
        u32 w = words[i];
        int class = classes[i];
        Access a = {0};
        if (class & MEMORY) a = access_of(w, pc, C.x);
        if ((a.kind == WRITES || a.kind == BOTH) && a.at < text_end && a.at + a.n > text) stop("a store to code at", pc);
        if (before(pc, w, &a)) break;
        fault = 0, step(i, w, class, &a);
        if (follower) follow(pc, w);
        after(pc, w, &a);
    }
    leave_follower(), catch_signals(0), go_on();
}
void reached(void) { C.pc = mark, run(); }

typedef struct { u32 type, flags; u64 offset, at, physical, in_file, size, align; } Segment;
typedef struct { u32 name, type; u64 flags, at, offset, size; u32 link, info; u64 align, entry; } Section;
static void divert(u64 pc, u32 *to) {
    if ((u64)to - pc + (1 << 27) >= 1 << 28) stop("out of reach of a branch:", pc);
    *(u32 *)pc = branch(pc, (u64)to);
}
void start(u64 argc, char **argv) {
    u64 k = 1, masks[2] = {-1, ~(1ull << 43) /* access.h does not decode the copies of FEAT_MOPS */}, stack = 64, size = 0, low = -1, high = 0, headers = 0, sites = 0;
    for (; k < argc && !same(argv[k], "--"); k++) {
        char *value = argv[k];
        while (*value && *value != '=') value++;
        if (*value) *value++ = 0;
        if (same(argv[k], "hwcap")) masks[0] = number(value);
        else if (same(argv[k], "hwcap2")) masks[1] &= number(value);
        else if (same(argv[k], "midr")) midr = number(value);
        else if (same(argv[k], "stack")) stack = number(value);
        else if (same(argv[k], "kernel")) with_kernel = number(value);
        else option(argv[k], value);
    }
    char **env = argv + argc + 1;
    u8 *file = ++k < argc ? read_file(argv[k], &size) : NULL;
    if (!file || size < 64 || *(u32 *)file != 0x464c457f || *(u32 *)(file + 16) != (183 << 16 | 2)) stop("needs a static AArch64 program at fixed addresses", 0);
    u64 *head = (u64 *)file, n_segments = head[7] & 0xffff, n_sections = head[7] >> 32 & 0xffff;
    if (head[4] > size || 56 * n_segments > size - head[4] || head[5] > size || 64 * n_sections > size - head[5]) stop("the headers do not fit", 0);
    Segment *segment = (Segment *)(file + head[4]);
    Section *section = (Section *)(file + head[5]);
    for (Segment *s = segment; s < segment + n_segments; s++) {
        if (s->type == 3) stop("needs a static program", 0);
        if (s->type != 1) continue;
        if (s->offset > size || s->in_file > size - s->offset || s->in_file > s->size) stop("a segment does not fit", s->at);
        if (s->at < low) low = s->at;
        if (s->at + s->size > high) high = s->at + s->size;
        if (head[4] - s->offset < s->in_file) headers = s->at + head[4] - s->offset;
    }
    low &= ~0xffffull, high = (high + 0xffff) & ~0xffffull, map(low, high - low, 7), text = -1;
    for (Segment *s = segment; s < segment + n_segments; s++)
        if (s->type == 1) memcpy((void *)s->at, file + s->offset, s->in_file);
    for (Section *s = section; s < section + n_sections; s++)
        if ((s->flags & 6) == 6 && s->size) text = s->at < text ? s->at : text, text_end = s->at + s->size > text_end ? s->at + s->size : text_end;
    if (text >= text_end || text < low || text_end > high) stop("no sections of code in the segments", 0);
    text_end &= ~3ull;
    u64 n = (text_end - text) / 4, *aux = probe(env, n);
    words = memcpy(take(4 * n), (void *)text, 4 * n), classes = take(n);
    for (u64 i = 0; i < n; i++) {
        classes[i] = prepare(i, words[i]), sites += is_svc(words[i]) || is_midr(words[i]);
    }
    size = (4 * (near_end - near_code) + 32 * sites + 0xffff) & ~0xffffull;
    near = memcpy(map(low >= 0x10000 + size ? low - size : high, size, 7), near_code, 4 * (near_end - near_code)), near_next = NEAR(near_end);
    mark = loaded();
    if (mark && (mark < text || mark >= text_end)) stop("the first address is not in the code", mark);
    for (Section *s = section; s < section + n_sections; s++)
        for (u64 pc = s->at; (s->flags & 6) == 6 && pc + 4 <= s->at + s->size; pc += 4) {
            u32 w = *(u32 *)pc, *p = near_next;
            if (midr && is_midr(w)) { /* movz, movk */
                p[0] = 0x52800000 | (midr & 0xffff) << 5 | (w & 31), p[1] = 0x72a00000 | (midr >> 16 & 0xffff) << 5 | (w & 31), p[2] = branch((u64)&p[2], pc + 4);
                near_next += 8, divert(pc, p);
            } else if (is_svc(w) && mark) {
                memcpy(p, near_call, 4 * (near_call_end - near_call)), near_next += 8, divert(pc, p);
                p[1] = branch((u64)&p[1], (u64)NEAR(near_filter)) | 1u << 31, p[4] = branch((u64)&p[4], pc + 4), p[6] = branch((u64)&p[6], pc + 4);
            }
        }
    if (mark) divert(mark, near);
    sync_code(text, 4 * n), sync_code((u64)near, size), sync_code((u64)slots, 8 * n);
    diverted = memcpy(take(4 * n), (void *)text, 4 * n);
    for (Segment *s = segment; s < segment + n_segments; s++) /* read, write, execute: 4, 2, 1 in the file and 1, 2, 4 for the kernel */
        if (s->type == 1) SYS(MPROTECT, s->at & -page_size, s->size + s->at % page_size, (s->flags >> 2 & 1) | (s->flags & 2) | (s->flags & 1) << 2);
    /* The stack: the vectors at a fixed address, the strings above them. */
    u64 top = 0xf00000000, *sp = (u64 *)(top - 0x10000), *p = sp;
    char *string = (char *)top;
    if (!stack || stack > 1024) stop("stack is 1 to 1024 MB", 0);
    map(top - (stack << 20), (stack << 20) + 0x40000, 3), memset(string, 0x5a, 16), memcpy(string + 16, "aarch64", 8), string += 24;
    *p++ = argc - k;
    for (char **from = argv + k; from < (char **)aux; from++) {
        *p++ = *from ? (u64)string : 0;
        for (char *c = *from; c && (u64)string < top + 0x40000 && (*string++ = *c++);) {}
        if ((u64)p > top - 0x1000 || (u64)string == top + 0x40000) stop("arguments too long", 0);
    }
    for (; *aux; aux += 2) {
        /* 3-5 program headers, 7 interpreter, 9 entry, 15 platform, 16 and 26 features, 25 random bytes, 31 name, 33 vDSO */
        u64 key = aux[0], v = key == 3 ? headers : key == 4 ? 56 : key == 5 ? n_segments : key == 7 ? 0 : key == 9 ? head[3] : key == 15 ? top + 16 : key == 25 ? top :
                              key == 31 ? sp[1] : key == 16 || key == 26 ? aux[1] & masks[key == 26] : aux[1];
        if (key != 33) *p++ = key, *p++ = v;
    }
    waiting = SYS(GETPID), C.x[31] = (u64)sp, C.pc = head[3];
    mark ? go_on() : run();
}
