/* plants.c: calls that leave a secret in a known place.  The name of each begins with the report that it has to get (local: heap or memory), or with ok. */
#include <pthread.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include "../ct.h"

typedef uint64_t u64;
typedef uint8_t u8;
#define OP(name) static int name(const struct ct_op *op, u8 *out, const u8 *in)
#define KEEP(p) __asm__ volatile("" ::"r"(p) : "memory")
/* The 32 secret bytes go to out; the registers that carried them are cleared.  code runs last, with the secret's address as an operand. */
#if defined(__x86_64__)
#define COPY "mov $32,%%ecx; 1: movzbl -1(%1,%%rcx),%%eax; mov %%al,-1(%2,%%rcx); dec %%ecx; jnz 1b; xor %%eax,%%eax;"
#define ASM(name, code) OP(name) { int s; (void)op; __asm__ volatile(COPY code "; mov $0,%0" : "=&a"(s) : "r"(in), "r"(out) : "rcx", "r11", "xmm9", "memory", "cc"); return s; }
ASM(ok_plain, "")
ASM(registers_scratch, "mov (%1),%%r11")
ASM(registers_flags, "cmpb $100,(%1)")
ASM(vectors_low, "movq (%1),%%xmm9")
ASM(vectors_ymm, "vinserti128 $1,(%1),%%ymm9,%%ymm9")
ASM(vectors_zmm, "vinserti64x4 $1,(%1),%%zmm9,%%zmm9")
ASM(vectors_zmm31, "vmovq (%1),%%xmm31")
ASM(vectors_mask, "kmovw (%1),%%k3")
ASM(vectors_mmx, "movq (%1),%%mm5; emms")
ASM(vectors_mxcsr, "movzbl (%1),%%eax; and $1,%%eax; shl $60,%%rax; inc %%rax; cvtsi2ss %%rax,%%xmm9; xor %%eax,%%eax; pxor %%xmm9,%%xmm9")
ASM(stack_red_zone, "movzbl (%1),%%eax; mov %%al,-100(%%rsp); xor %%eax,%%eax")
ASM(stack_first_word, "movzbl (%1),%%eax; mov %%al,-8(%%rsp); xor %%eax,%%eax")
ASM(changed_mode, "movl $0x1fc0,-8(%%rsp); ldmxcsr -8(%%rsp)")
ASM(changed_register, "xor %%r15d,%%r15d")
#define EACH(X) X(ok_plain, 1) X(registers_scratch, 1) X(registers_flags, 1) X(vectors_low, 1) X(vectors_ymm, HAS("avx2")) X(vectors_zmm, HAS("avx512f")) \
    X(vectors_zmm31, HAS("avx512f")) X(vectors_mask, HAS("avx512f")) X(vectors_mmx, 1) X(vectors_mxcsr, 1) X(stack_red_zone, 1) X(stack_first_word, 1) X(changed_mode, 1) X(changed_register, 1)
#define HAS __builtin_cpu_supports
#define CLEAR "xor %%eax,%%eax; xor %%ecx,%%ecx; xor %%edx,%%edx; xor %%esi,%%esi; xor %%edi,%%edi; xor %%r8d,%%r8d; xor %%r9d,%%r9d; xor %%r10d,%%r10d; xor %%r11d,%%r11d" \
    ::: "rax", "rcx", "rdx", "rsi", "rdi", "r8", "r9", "r10", "r11", "cc"
#else
#include <sys/auxv.h>
#define COPY ".arch_extension sve\n ldp x9,x10,[%0]\n stp x9,x10,[%1]\n ldp x9,x10,[%0,#16]\n stp x9,x10,[%1,#16]\n mov x9,#0\n mov x10,#0\n"
#define ASM(name, code) OP(name) { (void)op; __asm__ volatile(COPY code ::"r"(in), "r"(out) : "x9", "x10", "x15", "v20", "memory", "cc"); return 0; }
ASM(ok_plain, "")
ASM(registers_scratch, "ldr x15,[%0]")
ASM(registers_flags, "ldrb w9,[%0]\n cmp w9,#100\n mov x9,#0")
ASM(registers_fpsr, "ldr b20,[%0]\n uqadd b20,b20,b20\n movi v20.16b,#0")
ASM(vectors_low, "ldr d20,[%0]")
ASM(vectors_upper_half, "ld1 {v9.d}[1],[%0]")
ASM(vectors_scalable, "ptrue p0.b\n ld1rd {z20.d},p0/z,[%0]\n index z21.d,#0,#1\n cmpls p0.d,p0/z,z21.d,#0\n mov z20.d,p0/m,#0")
ASM(vectors_predicate, "ptrue p0.b\n ldr q20,[%0]\n cmphi p5.b,p0/z,z20.b,#100\n movi v20.16b,#0\n cmp xzr,xzr")
ASM(stack_below, "ldrb w9,[%0]\n sturb w9,[sp,#-100]\n mov x9,#0")
ASM(changed_mode, "mov x9,#1<<24\n msr s3_3_c4_c2_5,x9")
ASM(changed_register, "mov x28,#0")
ASM(changed_half, "fmov d15,xzr")
#define EACH(X) X(ok_plain, 1) X(registers_scratch, 1) X(registers_flags, 1) X(registers_fpsr, 1) X(vectors_low, 1) X(vectors_upper_half, 1) X(vectors_scalable, HAS(SVE)) \
    X(vectors_predicate, HAS(SVE)) X(stack_below, 1) X(changed_mode, HAS(DIT)) X(changed_register, 1) X(changed_half, 1)
#define HAS(x) (getauxval(AT_HWCAP) & HWCAP_##x)
#define CLEAR ".irp i,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17\n mov x\\i,#0\n .endr\n cmp xzr,xzr" \
    ::: "x0", "x1", "x2", "x3", "x4", "x5", "x6", "x7", "x8", "x9", "x10", "x11", "x12", "x13", "x14", "x15", "x16", "x17", "cc"
#endif

/* Copies n secret bytes to p (xor mask), then to out as ok_plain does. */
static int put(volatile u8 *p, int n, u8 mask, u8 *out, const u8 *in) {
    for (int i = 0; i < n; i++) p[i] = ((volatile const u8 *)in)[i] ^ mask;
    ok_plain(0, out, in);
    __asm__ volatile(CLEAR);
    return 0;
}
static void wipe(volatile u8 *p, int n) { while (n--) p[n] = 0; }
static u8 kept[64], *older, *mapped, *shared, *locked;
__attribute__((visibility("default"))) u8 one[8], two[8];
static __thread u8 local[64];
OP(stack_deep) { (void)op; u8 x[1 << 20]; KEEP(x); return put(x, 1, 0, out, in); }
OP(stack_derived) { (void)op; u8 x[64]; KEEP(x); return put(x, 32, 0x5c, out, in); }
OP(ok_stack_wiped) { (void)op; u8 x[64]; put(x, 32, 0, out, in); wipe(x, 32); return 0; }
OP(heap_freed) { (void)op; u8 *p = malloc(16); put(p, 16, 0, out, in); free(p); return 0; }
OP(heap_large) { (void)op; u8 *p = malloc(1 << 22); put(p + (1 << 21), 1, 0, out, in); free(p); return 0; }
OP(heap_moved) { (void)op; u8 *p = malloc(32); put(p, 32, 0, out, in); p = realloc(p, 64); wipe(p, 64); free(p); return put(out, 0, 0, out, in); }
OP(heap_older) { (void)op; return put(older, 8, 0, out, in); }
OP(ok_heap_wiped) { (void)op; u8 *p = malloc(32); put(p, 32, 0, out, in); wipe(p, 32); free(p); return 0; }
OP(data_global) { (void)op; return put(kept, 1, 0, out, in); }
OP(memory_mapped) { (void)op; return put(mapped, 1, 0, out, in); }
OP(memory_shared) { (void)op; return put(shared, 1, 0, out, in); }
OP(memory_locked) { (void)op; mprotect(locked, 4096, PROT_READ | PROT_WRITE); put(locked, 1, 0, out, in); mprotect(locked, 4096, PROT_NONE); return put(out, 0, 0, out, in); }
OP(data_two) { (void)op; put(one, 1, 0, out, in); return put(two, 1, 0, out, in); }
OP(ok_first_use) { (void)op; if (!kept[63]) kept[63] = 1, put(kept, 1, 0, out, in); return put(out, 0, 0, out, in); } /* data with --cold */
OP(empty_status) { (void)op; return put(out, 0, 0, out, in) + 1; }
OP(empty_output) { (void)op, (void)out, (void)in; return 0; }
OP(local_to_thread) { (void)op; return put(local, 4, 0, out, in); }
OP(input_written) { (void)op; return put((u8 *)in + 40, 4, 0, out, in); }
OP(allocation_size) { (void)op; KEEP(malloc(16 + 16 * in[0] + 4096 * in[1])); return put(out, 0, 0, out, in); }
OP(unsteady_random) { (void)op; u8 x[16]; if (getentropy(x, 16)) abort(); KEEP(x); return put(out, 0, 0, out, in); }
OP(ok_public) { (void)op; u8 x[64]; KEEP(x); put(x, 32, 0x36, out, in); ct_public(x, 32); __asm__ volatile(CLEAR); return 0; }
OP(stack_beside_public) { (void)op; u8 x[64]; KEEP(x); put(x, 32, 0x36, out, in); ct_public(x, 31); __asm__ volatile(CLEAR); return 0; }
OP(ok_from_public) { (void)op; u8 x[64]; KEEP(x); put(x, 1, 0, out, in); ct_public(x, 1); kept[0] = x[0] ^ 7; return put(out, 0, 0, out, in); }
OP(changed_count) { (void)op; u8 x[2] = {0}; ct_public(x, 1 + (in[0] & 1)); return put(out, 0, 0, out, in); }
OP(ok_public_last) { (void)op; put(out, 0, 0, out, in); ct_public(out, 32); return 0; }
OP(registers_before_public) { static u8 x[8]; registers_scratch(op, out, in); ct_public(x, 8); return 0; }
OP(vectors_before_public) { static u8 x[64]; vectors_low(op, out, in); ct_public(x, 64); return 0; }
OP(ok_public_input) { (void)op; put(kept, 32, 0, out, in + 32); return put(out, 0, 0, out, in); }
OP(empty_refused) { (void)op, (void)out; static u8 first[8]; if (!first[0]) memcpy(first, in, 8), first[0] = 1; return memcmp(first + 1, in + 1, 7) != 0; }
#define COMMON(X) X(stack_deep, 1) X(stack_derived, 1) X(ok_stack_wiped, 1) X(heap_freed, 1) X(heap_large, 1) X(heap_moved, 1) X(heap_older, 1) X(ok_heap_wiped, 1) \
    X(data_global, 1) X(memory_mapped, 1) X(memory_shared, 1) X(memory_locked, 1) X(data_two, 1) X(ok_first_use, 1) \
    X(empty_status, 1) X(empty_output, 1) X(local_to_thread, 1) X(input_written, 1) X(allocation_size, 1) X(unsteady_random, 1) X(ok_public, 1) \
    X(stack_beside_public, 1) X(ok_from_public, 1) X(changed_count, 1) X(ok_public_last, 1) X(registers_before_public, 1) X(vectors_before_public, 1) X(ok_public_input, 1) X(empty_refused, 1)

static struct ct_op ops[64];
static struct ct_lib lib = {CT_ABI, "plants", 0, ops};
static void *busy(void *mark) { /* blocks of two threads must not overlap */
    static int started;
    static void **block[2][50000];
    for (__atomic_add_fetch(&started, 1, __ATOMIC_RELAXED); __atomic_load_n(&started, __ATOMIC_RELAXED) < 2;) {}
    for (int i = 0; i < 50000; i++) *(block[!mark][i] = malloc(8)) = mark;
    for (int i = 0; i < 50000; i++)
        if (*(void *volatile *)block[!mark][i] != mark) abort();
    return 0;
}
const struct ct_lib *ct_open(const char *arg) {
    pthread_t other;
    pthread_create(&other, 0, busy, kept), busy(0), pthread_join(other, 0);
    older = malloc(8);
    KEEP(older);
    mapped = mmap(0, 4096, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    shared = mmap(0, 4096, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0), locked = mmap(0, 4096, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
#define ADD(f, runs) if (runs) ops[lib.n_ops++] = (struct ct_op){.set = "-", .name = #f, .inputs = "Key:32,msg:32", .out_len = 32, .run = f};
    EACH(ADD) COMMON(ADD)
    ADD(ok_plain, !strcmp(arg, "twice"))
    return &lib;
}
