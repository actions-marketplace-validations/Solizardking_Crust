/* leaks.c: short functions that leak on purpose, and some that only look so, to test the Valgrind in use.
 * The first word of a name is the report that is expected.  At the start register A holds a secret word and B the number 1. */
#include <string.h>
#include <unistd.h>
#include "ct.h"

#if defined(__x86_64__)
#define LEAK(name, text) FUNCTION(name, ".intel_syntax noprefix; .macro CUT; lea r8, [rip + 9f]; jmp r8; 9:; .endm;" text "; nop; 1: .purgem CUT; .att_syntax", "a", "c", "rdx", "r8", "xmm0", "xmm1")
#define ALL(X) \
    X(branch_bit, "test al, 1; jz 1f") \
    X(branch_adc, "add rax, rax; adc rcx, 0; jz 1f") \
    X(branch_carry_past_adox, "xor edx, edx; adcx rax, rax; adox rcx, rcx; CUT; jc 1f") \
    X(branch_high_product, "mul rax; test rdx, rdx; jz 1f") \
    X(branch_sign_mask, "sar rax, 63; test al, 1; jz 1f") \
    X(value_index, "movzx eax, al; movzx edx, byte ptr [rsp + rax]") \
    X(value_dividend, "CUT; xor edx, edx; div rcx") \
    X(value_divisor, "lea rcx, [rax + rax + 1]; xor edx, edx; mov eax, 7; div rcx") \
    X(floating_sum, "movq xmm0, rax; addsd xmm0, xmm0") \
    X(clean_cmov, "test al, 1; cmovz rax, rcx") \
    X(clean_cleared, "xor eax, eax; test eax, eax; jz 1f") \
    X(clean_counter_beside_carry, "mov ecx, 3; 2: adc rax, rax; dec ecx; jnz 2b") \
    X(clean_division, "mov eax, 7; xor edx, edx; div rcx")
#elif defined(__aarch64__)
#define LEAK(name, text) FUNCTION(name, "mov x9, %0; mov x10, %1; .macro CUT; adr x11, 9f; br x11; 9:; .endm;" text "; nop; 1: .purgem CUT", "r", "r", "x9", "x10", "x11", "v0", "v1", "v2")
#define ALL(X) \
    X(branch_bit, "tbz x9, 0, 1f") \
    X(branch_adc, "adds x9, x9, x9; adc x10, xzr, xzr; cbz x10, 1f") \
    X(branch_ccmp, "tst x9, 1; ccmp x10, 0, 4, ne; b.eq 1f") \
    X(branch_ccmp_past_block, "tst x9, 1; ccmp x10, 0, 4, ne; CUT; b.eq 1f") \
    X(branch_high_product, "umulh x9, x9, x9; cbz x9, 1f") \
    X(branch_sign_mask, "asr x9, x9, 63; tbz x9, 0, 1f") \
    X(value_index, "and x9, x9, 255; ldrb w10, [sp, x9]") \
    X(value_dividend, "CUT; udiv x9, x9, x10") \
    X(value_divisor, "udiv x9, x10, x9") \
    X(floating_sum, "fmov d0, x9; fadd d0, d0, d0") \
    X(clean_csel, "tst x9, 1; csel x9, x9, x10, eq") \
    X(clean_cleared, "mov x9, 0; cbz x9, 1f") \
    X(clean_counter_beside_carry, "mov x10, 3; 2: adcs x9, x9, x9; sub x10, x10, 1; cbnz x10, 2b") \
    X(clean_division, "udiv x10, x10, x10")
#endif
#define FUNCTION(name, text, A, B, ...)                                       \
    static int name(const struct ct_op *op, uint8_t *out, const uint8_t *in) { \
        uint64_t a, b = 1;                                                    \
        memcpy(&a, in, 8), memcpy(out, in, op->out_len);                      \
        __asm__ volatile(text : "+" A(a), "+" B(b) : : "cc", __VA_ARGS__);    \
        return 0;                                                             \
    }
ALL(LEAK)
#define X LEAK
#include "more.h" /* the Makefile joins the files *.leaks */
#undef X

static int clean_public(const struct ct_op *op, uint8_t *out, const uint8_t *in) {
    uint8_t copy[16];
    memcpy(copy, in, 16), ct_public(copy, 8);
    return branch_bit(op, out, copy);
}
static int branch_beside_public(const struct ct_op *op, uint8_t *out, const uint8_t *in) {
    uint8_t copy[16];
    memcpy(copy, in, 16), ct_public(copy + 1, 7);
    return branch_bit(op, out, copy);
}
static int unmarked_output(const struct ct_op *op, uint8_t *out, const uint8_t *in) { return (void)op, (void)in, out[0] = 1, 0; }
static int unmarked_exit(const struct ct_op *op, uint8_t *out, const uint8_t *in) { (void)op, (void)in, (void)out, _exit(0); }
static int unmarked_refused(const struct ct_op *op, uint8_t *out, const uint8_t *in) { return (void)op, out[0] = in[0], 1; }
static void tail(const struct ct_op *op, uint8_t *work, uint8_t *secret, const uint8_t *in) { /* not tested, and marks the second word alone */
    branch_bit(op, work, in), memset(secret + 8, 1, 8);
}
#define OP(name, text) {"-", #name, "Key:16", 16, 0, 0, NULL, name, NULL, 0},
static const struct ct_op ops[] = {
    ALL(OP) OP(unmarked_output, ) OP(unmarked_exit, ) OP(unmarked_refused, )
#define X OP
#include "more.h"
    {"-", "clean_public", "Key:16", 16, 0, 0, NULL, clean_public, NULL, 0},
    {"-", "branch_beside_public", "Key:16", 16, 0, 0, NULL, branch_beside_public, NULL, 0},
    {"-", "clean_prepared", "Key:16", 16, 0, 16, tail, branch_bit, NULL, 0},
    {"-", "clean_first_input", "word:8,Key:8", 16, 0, 0, NULL, branch_bit, NULL, 0},
};
static const struct ct_lib lib = {CT_ABI, "leak", sizeof ops / sizeof *ops, ops};
const struct ct_lib *ct_open(const char *arg) { return (void)arg, &lib; }
