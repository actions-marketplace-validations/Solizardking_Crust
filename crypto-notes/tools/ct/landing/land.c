/* land.c: calls under the rules of control-flow protection.
 *
 *   land ADAPTER[:ARG]                       lists the operations
 *   land ADAPTER[:ARG] SET OP step TABLE     stopped at its branches, under both rules; their offsets come on stdin (u64)
 *   land ADAPTER[:ARG] SET OP real TABLE     with the adapter's pages guarded by the processor (AArch64 with BTI)
 *
 * Each record of the table gets one call; the first call must return 0.
 *
 * Pads: an indirect call or jump into the adapter's file lands on endbr64, or on a bti of the kind that the branch needs.
 * Pairs: a return in that file goes to the instruction after the latest call that has not returned.
 * Prints "nopad TO FROM" and "unpaired FROM TO" as offsets in the file, then "done INDIRECT RETURNS SIGNS STATUS";
 * SIGNS is 1 if the processor authenticates pointers.
 * With -DPRELOAD this is a library for LD_PRELOAD that does the same to a program: offsets from descriptor 98 (none: real), lines to 99. */
#define _GNU_SOURCE
#include <elf.h>
#include <errno.h>
#include <link.h>
#include <sched.h>
#include <signal.h>
#include <sys/auxv.h>
#include <sys/mman.h>
#include <sys/ptrace.h>
#include <sys/uio.h>
#include <sys/user.h>
#include <sys/wait.h>
#include <ucontext.h>
#include <unistd.h>
#include "../load.h"

typedef uint8_t u8;
typedef unsigned long word;
void ct_mark(void) {}
void ct_public(void *p, size_t n) { (void)p, (void)n; }

#ifdef PRELOAD
enum { LOG = 99 };
#else
enum { LOG = 1 };
#endif
static word base, from, to; /* of the file, and of its code */
static int ours(word at) { return from <= at && at < to; }
static int segment(struct dl_phdr_info *f, size_t n, void *inside) {
    (void)n;
    for (int i = 0; i < f->dlpi_phnum; i++) {
        word at = f->dlpi_addr + f->dlpi_phdr[i].p_vaddr, end = at + f->dlpi_phdr[i].p_memsz;
        if (f->dlpi_phdr[i].p_type == PT_LOAD && at <= (word)inside && (word)inside < end) return base = f->dlpi_addr, from = at, to = end, 1;
    }
    return 0;
}
static void report(const char *what, word a, word b) {
    static word seen[4096][3];
    static int n;
    word key[3] = {(word)what, a, b};
    for (int i = 0; i < n; i++)
        if (!memcmp(seen[i], key, sizeof key)) return;
    if (n < 4096) memcpy(seen[n++], key, sizeof key);
    char line[80];
    if (write(LOG, line, snprintf(line, sizeof line, "%s %lx %lx\n", what, ours(a) ? a - base : 0, ours(b) ? b - base : 0)) < 0) _exit(2);
}

enum { CALL = 1, RETURN = 2, PAD_C = 4, PAD_J = 8 }; /* a branch accepts any of its PAD bits */
#ifdef __x86_64__
#define PC(r) (r).rip
#define SP(r) (r).rsp
#define TRAP "\xcc"
#define AFTER_TRAP 1
static int kind(word at) {
    const u8 *p = (const u8 *)at;
    int notrack = 0, segment = 0;
    for (; *p && strchr("\x26\x2e\x36\x3e\x64\x65\x66\x67\xf2\xf3", *p); p++) notrack |= *p == 0x3e, segment |= *p >> 1 == 0x32;
    p += *p == 0xd5 ? 2 : *p >> 4 == 4;
    if (*p == 0xe8) return memcmp(p + 1, "\0\0\0", 4) ? CALL : 0; /* a call of the next instruction is not kept */
    if ((*p & 0xf6) == 0xc2 || *p == 0xcf) return RETURN;
    int k = *p == 0xff ? p[1] >> 3 & 7 : 0;
    return k < 2 || k > 5 ? 0 : (k < 4 ? CALL : 0) | (notrack && !segment && k % 2 == 0 ? 0 : PAD_C);
}
static int pad(word at) { return memcmp((const void *)at, "\xf3\x0f\x1e\xfa", 4) ? 0 : PAD_C; }
static word link_of(int pid, const struct user_regs_struct *r) { return ptrace(PTRACE_PEEKDATA, pid, r->rsp, 0); }
/* Does to r what the branch at r->rip does, or returns 0. */
static int take(int pid, struct user_regs_struct *r, int k) {
    const unsigned long long x[] = {r->rax, r->rcx, r->rdx, r->rbx, r->rsp, r->rbp, r->rsi, r->rdi, r->r8, r->r9, r->r10, r->r11, r->r12, r->r13, r->r14, r->r15};
    const u8 *p = (const u8 *)r->rip;
    p += *p == 0xf2 || *p == 0xf3;
    int rex = *p >> 4 == 4 ? *p++ : 0, op = *p++, mod = *p >> 6, rm = *p & 7, sib = p[1];
    int32_t wide;
    word to = 0;
    errno = 0;
    if (op == 0xc3) to = ptrace(PTRACE_PEEKDATA, pid, r->rsp, 0);
    else if (op == 0xe8) memcpy(&wide, p, 4), p += 4, to = (word)p + wide;
    else if (op != 0xff || *p++ & 8) return 0;
    else if (mod == 3) to = x[rm | (rex & 1) << 3];
    else {
        int index = (sib >> 3 & 7) | (rex & 2) << 2, indexed = rm == 4, low = indexed ? *p++ & 7 : rm;
        if (indexed && index != 4) to = x[index] << (sib >> 6);
        if (mod || low != 5) to += x[low | (rex & 1) << 3];
        if (mod == 1) to += (int8_t)*p++;
        else if (mod == 2 || low == 5) memcpy(&wide, p, 4), p += 4, to += wide + (!mod && !indexed ? (word)p : 0);
        to = ptrace(PTRACE_PEEKDATA, pid, to, 0);
    }
    if (errno || (k & CALL && ptrace(PTRACE_POKEDATA, pid, r->rsp - 8, p))) return 0;
    r->rsp += k & CALL ? -8 : k & RETURN ? 8 : 0, r->rip = to;
    return 1;
}
static int guard(void) { return 0; }
static int signs(void) { return 0; }
#else
#define PC(r) (r).pc
#define SP(r) (r).sp
#define TRAP "\0\0\x20\xd4"
#define AFTER_TRAP 0
static int kind(word at) {
    uint32_t w = *(const uint32_t *)at, n = w >> 5 & 31;
    if (w >> 26 == 0x25) return CALL;
    switch (w & 0xfeff0000) { /* also the forms that authenticate */
    case 0xd61f0000: return PAD_J | (n == 16 || n == 17 ? PAD_C : 0);
    case 0xd63f0000: return CALL | PAD_C;
    case 0xd65f0000: return RETURN;
    }
    return 0;
}
static int pad(word at) {
    uint32_t w = *(const uint32_t *)at;
    if (w == 0xd503233f || w == 0xd503237f) return PAD_C; /* paciasp, pacibsp */
    return (w & 0xffffff3f) != 0xd503241f ? 0 : (w >> 6 & 1 ? PAD_C : 0) | (w >> 7 & 1 ? PAD_J : 0);
}
static word link_of(int pid, const struct user_regs_struct *r) { return (void)pid, r->regs[30]; }
static int take(int pid, struct user_regs_struct *r, int k) {
    uint32_t w = *(const uint32_t *)r->pc;
    word link = r->pc + 4;
    if (w >> 26 == 0x25) r->pc += (int64_t)((uint64_t)w << 38) >> 36;
    else if (w & 0x0100fc1f || (w >> 5 & 31) == 31) return 0;
    else r->pc = r->regs[w >> 5 & 31];
    if (k & CALL) r->regs[30] = link;
    return (void)pid, 1;
}
static void refused(int sig, siginfo_t *info, void *context) {
    mcontext_t *m = &((ucontext_t *)context)->uc_mcontext;
    (void)info;
    if (!(m->pstate >> 10 & 3)) return (void)signal(sig, SIG_DFL);
    report("nopad", m->pc, m->regs[30] - 4);
    m->pstate &= ~(3ul << 10); /* goes on as if after a direct branch */
}
static int signs(void) { return getauxval(AT_HWCAP) >> 30 & 1; }
static int guard(void) {
    word page = getpagesize(), start = from & -page;
    struct sigaction s = {.sa_sigaction = refused, .sa_flags = SA_SIGINFO};
    return (getauxval(AT_HWCAP2) >> 17 & 1) && !sigaction(SIGILL, &s, 0) && !mprotect((void *)start, to - start, PROT_READ | PROT_EXEC | 0x10);
}
#endif

static struct user_regs_struct registers(int pid) {
    struct user_regs_struct r;
    struct iovec v = {&r, sizeof r};
    ptrace(PTRACE_GETREGSET, pid, NT_PRSTATUS, &v);
    return r;
}
static void put(int pid, word at, const void *bytes) {
    word w = ptrace(PTRACE_PEEKTEXT, pid, at, 0);
    memcpy(&w, bytes, sizeof TRAP - 1);
    ptrace(PTRACE_POKETEXT, pid, at, w);
}
/* Sets a trap on each branch in the list, and takes the branch for the thread that meets it (rare forms by a single step).
 * Code outside the file runs freely; a call that leaves the file counts as returned once the stack pointer is back. */
static void step(int first, int *status, word entry, const word *stops, size_t n, word count[2]) {
    enum { DEEP = 1 << 12, THREADS = 1 << 10 };
    static struct { int pid, depth; struct { word link, sp; int left; } calls[DEEP]; } threads[THREADS];
    int pid = first, pass = 0, t;
    ptrace(PTRACE_SETOPTIONS, pid, 0, PTRACE_O_TRACECLONE);
    for (size_t i = 0; i < n; i++)
        if (kind(base + stops[i])) put(pid, base + stops[i], TRAP);
    if (entry && !(pad(entry) & PAD_C)) report("nopad", entry, 0);
    for (t = 0; t < THREADS; t++) threads[t].pid = 0;
    while (ptrace(PTRACE_CONT, pid, 0, pass), pid = waitpid(-1, status, __WALL), pid > 0 && (WIFSTOPPED(*status) || pid != first)) {
        for (t = 0; threads[t].pid && threads[t].pid != pid; t++) continue;
        if (t == THREADS - 1) die("too many threads");
        __typeof__(threads[t].calls[0]) *calls = threads[t].calls;
        int depth = threads[t].pid ? threads[t].depth : 1;
        calls[0].sp = -1, calls[0].left = 1, threads[t].pid = pid, threads[t].depth = depth;
        pass = WIFSTOPPED(*status) && WSTOPSIG(*status) != SIGSTOP && !(*status >> 16) ? WSTOPSIG(*status) : 0;
        if (pass != SIGTRAP) continue;
        struct user_regs_struct r = registers(pid);
        struct iovec v = {&r, sizeof r};
        word before = PC(r) -= AFTER_TRAP, sp = SP(r);
        int k = ours(before) ? kind(before) : 0;
        if (!k) continue;
        int taken = take(pid, &r, k);
        ptrace(PTRACE_SETREGSET, pid, NT_PRSTATUS, &v);
        if (!taken) {
            put(pid, before, (void *)before);
            ptrace(PTRACE_SINGLESTEP, pid, 0, 0);
            waitpid(pid, status, __WALL);
            if (!WIFSTOPPED(*status) && pid == first) return;
            put(pid, before, TRAP);
            if ((pass = WSTOPSIG(*status)) != SIGTRAP) continue;
            r = registers(pid);
        }
        pass = 0;
        word at = PC(r);
        if (k & (PAD_C | PAD_J) && ours(at) && (count[0]++, !(k & pad(at)))) report("nopad", at, before);
        while (calls[depth - 1].left && calls[depth - 1].link != at && calls[depth - 1].sp <= sp) depth--;
        if (k & CALL) {
            if (depth == DEEP) die("calls too deep");
            calls[depth].link = link_of(pid, &r), calls[depth].sp = SP(r), calls[depth++].left = 0;
        }
        count[1] += !!(k & RETURN);
        if (!(k & RETURN)) calls[depth - 1].left |= !ours(at);
        else if (calls[depth - 1].link == at) depth--;
        else if (ours(at) || !calls[depth - 1].left) { /* else the end of a call from outside */
            report("unpaired", before, at);
            while (depth > 1 && calls[--depth].link != at) continue;
        }
        threads[t].depth = depth;
    }
}

static word stops[1 << 22];
static int result_of(int status) { return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status); }

#ifdef PRELOAD
__attribute__((constructor)) static void start(void) {
    word count[2] = {0};
    int status, pid;
    ssize_t known = pread(98, stops, sizeof stops, 0) / 8;
    dl_iterate_phdr(segment, (void *)getauxval(AT_ENTRY));
    unsetenv("LD_PRELOAD");
    if (!(pid = fork())) {
        if (known > 0 ? ptrace(PTRACE_TRACEME, 0, 0, 0) || raise(SIGSTOP) : !guard()) report("unguarded", 0, 0), _exit(2);
        return;
    }
    waitpid(pid, &status, 0);
    if (WIFSTOPPED(status)) step(pid, &status, 0, stops, known, count);
    dprintf(LOG, "done %lu %lu %d %d\n", count[0], count[1], signs(), result_of(status));
    _exit(0);
}
#else
int main(int argc, char **argv) {
    if (argc != 2 && argc != 6) die("usage: land ADAPTER[:ARG] [SET OP step|real TABLE]");
    const struct ct_lib *lib = load(argv[1]);
    for (size_t i = 0; argc == 2 && i < lib->n_ops; i++) printf("%s %s %s %s\n", lib->name, lib->ops[i].set, lib->ops[i].name, lib->ops[i].inputs);
    if (argc == 2) return 0;
    const struct ct_op *op = find(lib, argv[2], argv[3]);
    dl_iterate_phdr(segment, (void *)op->run);
    int real = !strcmp(argv[4], "real"), result = 0;
    uint32_t records;
    size_t n = inputs_len(op, NULL), w = work_len(op);
    u8 *table = read_table(argv[5], op, &records), *secret = malloc(w + n + 1);
    u8 *work = aligned_alloc(64, w / 64 * 64 + 64), *out = aligned_alloc(64, op->out_len / 64 * 64 + 64);
    word count[2] = {0}, known = real ? 0 : fread(stops, 8, 1 << 22, stdin);
    cpu_set_t here; /* steps are faster if both processes share a core */
    CPU_ZERO(&here);
    CPU_SET(sched_getcpu(), &here);
    sched_setaffinity(0, sizeof here, &here);
    for (uint32_t c = 0; c < records; c++) {
        prepare(op, work, secret, table + c * (n + 1) + 1);
        int status, pid = fork();
        if (!pid) {
            if (real ? !guard() : ptrace(PTRACE_TRACEME, 0, 0, 0) || raise(SIGSTOP)) report("unguarded", 0, 0), _exit(2);
            _exit(op->run(op, out, work) && !c);
        }
        waitpid(pid, &status, 0);
        if (WIFSTOPPED(status)) step(pid, &status, (word)op->run, stops, known, count);
        result = result ? result : result_of(status);
    }
    printf("done %lu %lu %d %d\n", count[0], count[1], signs(), result);
}
#endif
