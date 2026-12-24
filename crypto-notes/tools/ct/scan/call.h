/* call.h: call(f, r, v, top) runs f(r[0], r[1], r[2]) on the stack that ends at top.  All other registers are
 * loaded from r and v before, and all are written back after.
 * ct_public calls made_public on another stack, and changes no register, so that it hides nothing. */
#include <stdint.h>
void call(void *f, uint64_t *r, void *v, void *top) __asm__("call");

__attribute__((used, aligned(16))) static uint64_t aside[512];

#if defined(__x86_64__)
#include <cpuid.h>
enum { STATUS = 6, SCRATCH = 10, KEPT = 6, WORDS = 16 }; /* v is an XSAVE area with x87, SSE, AVX and AVX-512 */
static const char *const names[] = {"rdi", "rsi", "rdx", "rcx", "r8", "r9", "rax", "r10", "r11", "flags"};
#define EACH(m) m(rdi, 0) m(rsi, 1) m(rdx, 2) m(rcx, 3) m(r8, 4) m(r9, 5) m(r10, 7) \
    m(rbx, 10) m(rbp, 11) m(r12, 12) m(r13, 13) m(r14, 14) m(r15, 15)
#define IN(r, i) "mov " #i "*8(%rax), %" #r ";"
#define OUT(r, i) "mov %" #r ", " #i "*8(%rax);"
__asm__(".text\ncall:\n"
        "push %rbx; push %rbp; push %r12; push %r13; push %r14; push %r15\n"
        "mov %rsp, -8(%rcx); mov %rsi, -16(%rcx); mov %rdx, -24(%rcx); lea -32(%rcx), %rsp\n"
        "mov %rdi, %r11; mov %rdx, %rcx; mov $0xe7, %eax; xor %edx, %edx; xrstor (%rcx)\n"
        "mov %rsi, %rax\n" EACH(IN)
        "xor %eax, %eax; call *%r11\n"
        "mov %rax, (%rsp); mov 16(%rsp), %rax; pushfq; pop 72(%rax); mov %r11, 64(%rax); mov (%rsp), %r11; mov %r11, 48(%rax)\n" EACH(OUT)
        "movq $0, (%rsp); movq $0, -8(%rsp)\n" /* what the line above left; the call's own stack begins below */
        "mov 8(%rsp), %rcx; mov $0xe7, %eax; xor %edx, %edx; xsave (%rcx); fninit; vzeroupper\n"
        "mov 24(%rsp), %rsp\n"
        "pop %r15; pop %r14; pop %r13; pop %r12; pop %rbp; pop %rbx; ret");
__asm__(".globl ct_public\nct_public: mov %rsp, aside(%rip); lea aside+4096(%rip), %rsp\n"
        "pushfq; .irp r,rax,rcx,rdx,rsi,rdi,r8,r9,r10,r11; push %\\r; .endr; call made_public\n"
        ".irp r,r11,r10,r9,r8,rdi,rsi,rdx,rcx,rax; pop %\\r; .endr; popfq; mov aside(%rip), %rsp; ret");

static void vectors_before(uint64_t *v) {
    uint64_t parts;
    __asm__("xgetbv" : "=a"(parts) : "c"(0) : "rdx");
    memset(v, 0, 160), memset(v + 64, 0, 64);
    v[64] = parts & 0xe6, v[3] = 0x1f80; /* x87 starts empty */
}
static const char *mode_after(const uint64_t *v) { return (v[3] & 0xffffffc0) != 0x1f80 ? "MXCSR not restored" : NULL; }
/* The register at byte i of v. */
static void vector_name(char *s, unsigned i) {
    static const struct { unsigned part, size, first; const char *name; } p[] = {{2, 16, 0, "ymm"}, {5, 8, 0, "k"}, {6, 32, 0, "zmm"}, {7, 64, 16, "zmm"}};
    unsigned size, at, c, d;
    sprintf(s, i >= 24 && i < 32 ? "mxcsr" : i < 160 ? "x87" : i < 416 ? "xmm%u" : "xsave", (i - 160) / 16);
    for (int k = 0; k < 4; k++) {
        __cpuid_count(13, p[k].part, size, at, c, d);
        if (size && i >= at && i < at + size) sprintf(s, "%s%u", p[k].name, p[k].first + (i - at) / p[k].size);
    }
}
#define CALL call

#elif defined(__aarch64__)
#include <sys/auxv.h>
enum { STATUS = 0, SCRATCH = 19, KEPT = 11, WORDS = 32 }; /* v holds q0 to q31, or z0 to z31 and from 8192 on p0 to p15 and FFR */
static const char *const names[] = {"x0", "x1", "x2", "x3", "x4", "x5", "x6", "x7", "x8", "x9", "x10", "x11", "x12", "x13", "x14", "x15",
                                    "x16", "x17", "x18", [30] = "flags", "fpsr"};
#define PAIRS(op) ".irp i,0,2,4,6,8,10,12,14,16,18,20,22,24,26,28\n pair " op ",\\i,%(\\i+1)\n.endr\n"
#define TO_15 ".irp i,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15"
#define TO_31 TO_15 ",16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31\n"
#define QUADS(op, ffr) TO_31 op " q\\i, [x30, #16*\\i]\n.endr\n"
#define SCALABLE(op, ffr) TO_31 op " z\\i, [x30, #\\i, mul vl]\n.endr\n add x30, x30, #8192\n" \
    TO_15 "\n" op " p\\i, [x30, #\\i, mul vl]\n.endr\n" ffr
#define HALVES(op) op " d8, d9, [sp, #272]\n" op " d10, d11, [sp, #288]\n" op " d12, d13, [sp, #304]\n" op " d14, d15, [sp, #320]\n"
#define BODY(name, VECTORS)                                                                     \
    ".p2align 2\n.globl " name "\n" name ":\n"                                                                 \
    "stp x29, x30, [sp, #-400]!\n add x30, sp, #16\n" PAIRS("stp") HALVES("stp")                \
    "mov x9, sp\n stp x9, x1, [x3, #-16]\n stp x0, x2, [x3, #-32]\n sub sp, x3, #32\n"          \
    "msr fpsr, xzr\n msr nzcv, xzr\n mov x30, x2\n" VECTORS("ldr", "setffr\n")                  \
    "mov x30, x1\n" PAIRS("ldp")                                                                \
    "ldr x30, [sp]\n blr x30\n"                                                                 \
    "ldr x30, [sp, #24]\n" PAIRS("stp") "mrs x9, nzcv\n mrs x10, fpsr\n stp x9, x10, [x30, #240]\n" \
    "ldr x30, [sp, #8]\n" VECTORS("str", "rdffr p0.b\n str p0, [x30, #16, mul vl]\n")           \
    "ldr x9, [sp, #16]\n mov sp, x9\n add x30, sp, #16\n" PAIRS("ldp") HALVES("ldp")            \
    "ldp x29, x30, [sp], #400\n ret\n"
void call_sve(void *f, uint64_t *r, void *v, void *top) __asm__("call_sve");
__asm__(".text\n.altmacro\n.macro pair op,i,j\n \\op x\\i, x\\j, [x30, #8*\\i]\n.endm\n" BODY("call", QUADS)
        ".arch_extension sve\n" BODY("call_sve", SCALABLE)
        ".globl ct_public\nct_public: adrp x16, aside\n add x16, x16, :lo12:aside\n mov x17, sp\n stp x17, x30, [x16, #240]\n mov x30, x16\n" /* x16 and x17 are the linker's */
        PAIRS("stp") "mrs x19, nzcv\n add sp, x30, #4096\n bl made_public\n msr nzcv, x19\n sub x30, sp, #4096\n" PAIRS("ldp")
        "ldp x17, x30, [x30, #240]\n mov sp, x17\n ret\n.noaltmacro");

static unsigned width(void) {
    uint64_t bytes = 16;
    if (getauxval(AT_HWCAP) & HWCAP_SVE) __asm__ volatile(".arch_extension sve\n rdvl %0, #1" : "=r"(bytes));
    return bytes;
}
static uint64_t halves[8];
static void vectors_before(uint64_t *v) { for (int i = 0; i < 8; i++) halves[i] = v[width() / 8 * (8 + i)]; }
static const char *mode_after(const uint64_t *v) {
    uint64_t dit = 0, fpcr;
    if (getauxval(AT_HWCAP) & HWCAP_DIT) __asm__ volatile("mrs %0, s3_3_c4_c2_5" : "=r"(dit));
    __asm__ volatile("mrs %0, fpcr" : "=r"(fpcr));
    for (int i = 0; i < 8; i++)
        if (halves[i] != v[width() / 8 * (8 + i)]) return "d8 to d15 not restored";
    return dit ? "DIT not restored" : fpcr ? "FPCR not restored" : NULL;
}
static void vector_name(char *s, unsigned i) {
    unsigned p = (i - 8192) / (width() / 8);
    if (i < 8192) sprintf(s, "%c%u", i % width() < 16 ? 'v' : 'z', i / width());
    else sprintf(s, p < 16 ? "p%u" : "ffr", p);
}
#define CALL (getauxval(AT_HWCAP) & HWCAP_SVE ? call_sve : call)
#else
#error "x86-64 and AArch64 only"
#endif
