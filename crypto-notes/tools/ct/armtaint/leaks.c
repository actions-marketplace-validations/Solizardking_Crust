/* leaks.c: short functions that are wrong on purpose, and some that only look so.  The first word of a name is the report expected.
 * At the start x3 and v3 hold secrets, x2 points to the secret, x4 to a public table, v4 is public, and 64 bytes at sp are free. */
#include <pthread.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <unistd.h>
#include "../ct.h"

__attribute__((used, aligned(2048))) static uint64_t table[512] = {1, 2, 3, 4, 5, 6, 7, 8};
__asm__(".arch armv8.6-a+sha3+sha2+aes+sm4+i8mm+sve2\n"
        ".macro IF cond; b.\\cond 1f; nop; 1:; .endm\n .macro X5; cbz x5, 1f; nop; 1:; .endm\n"
        ".macro WRONG r; cbz \\r, 9f; fcmla v5.4s, v4.4s, v4.4s, #0; 9:; .endm\n"
        ".macro LOW; fmov x5, d5; X5; .endm\n .macro HIGH; mov x5, v5.d[1]; X5; .endm\n");
#define LEAK(name, text)                                                                                       \
    int name(const struct ct_op *, uint8_t *, const uint8_t *);                                                \
    __asm__(".text; .p2align 2; .type " #name ", %function\n" #name ": stp x29, x30, [sp, #-16]!; sub sp, sp, #64; ldp q3, q5, [x2]; stp q3, q5, [x1]\n" \
            "ldr x3, [x2]; adrp x4, table; add x4, x4, :lo12:table; ldr q4, [x4]; mov v5.16b, v4.16b; mov x5, #1; cmp x5, x5\n" \
            text "\nadd sp, sp, #64; ldp x29, x30, [sp], #16; mov x0, #0; ret");
#define VECTOR(X, op, shape) X(branch_##op, #op " " shape "; LOW")
#define ALL(X) \
    /* one secret bit that arithmetic carries up, down or through a lane to another place */ \
    X(branch_up_add, "and x3, x3, 1; mov x6, 0x7fffffffffffffff; add x3, x3, x6; lsr x3, x3, 63; mov x5, x3; X5") \
    X(branch_up_neg, "and x3, x3, 1; neg x3, x3; lsr x3, x3, 63; mov x5, x3; X5") \
    X(branch_up_mul, "and x3, x3, 1; mov x6, 0x8000000000000001; mul x3, x3, x6; lsr x3, x3, 63; mov x5, x3; X5") \
    X(branch_up_madd, "and x3, x3, 1; mov x6, 0x3fffffffffffffff; madd x3, x3, x6, x6; lsr x3, x3, 62; mov x5, x3; X5") \
    X(branch_up_umulh, "and x3, x3, 1; add x3, x3, 1; mov x6, -1; umulh x3, x3, x6; mov x5, x3; X5") \
    X(branch_up_lsl, "and x3, x3, 1; lsl x3, x3, 63; lsr x3, x3, 63; mov x5, x3; X5") \
    X(branch_up_rounding, "and x3, x3, 255; mov x6, 20159; mul x3, x3, x6; add x3, x3, 0x100000; lsr x3, x3, 21; mov x5, x3; X5") \
    X(branch_up_csetm, "and x3, x3, 1; cmp x3, 1; csetm x3, lo; lsr x3, x3, 63; mov x5, x3; X5") \
    X(branch_up_sbc, "and x3, x3, 1; cmp x3, 1; sbc x3, xzr, xzr; lsr x3, x3, 63; mov x5, x3; X5") \
    X(branch_up_cneg, "and x3, x3, 1; cmp x3, 1; mov x6, 1; cneg x3, x6, lo; lsr x3, x3, 63; mov x5, x3; X5") \
    X(branch_up_sbfx, "and x3, x3, 1; sbfx x3, x3, 0, 1; lsr x3, x3, 63; mov x5, x3; X5") \
    X(branch_down_compare, "and x3, x3, 0x8000000000000000; cmp x3, 5; cset x3, lo; mov x5, x3; X5") \
    X(branch_down_asr, "and x3, x3, 0x8000000000000000; asr x3, x3, 63; and x3, x3, 1; mov x5, x3; X5") \
    X(branch_down_umulh, "and x3, x3, 0x8000000000000000; mov x6, 3; umulh x3, x3, x6; and x3, x3, 1; mov x5, x3; X5") \
    X(branch_down_smulh, "and x3, x3, 0x8000000000000000; mov x6, 3; smulh x3, x3, x6; and x3, x3, 1; mov x5, x3; X5") \
    X(branch_down_rev, "and x3, x3, 0x8000000000000000; rev x3, x3; and x3, x3, 255; mov x5, x3; X5") \
    X(branch_down_rbit, "and x3, x3, 0x8000000000000000; rbit x3, x3; and x3, x3, 1; mov x5, x3; X5") \
    X(branch_down_clz, "and x3, x3, 0x8000000000000000; orr x3, x3, 1; clz x3, x3; and x3, x3, 1; mov x5, x3; X5") \
    X(branch_down_ror, "and x3, x3, 0x8000000000000000; ror x3, x3, 63; and x3, x3, 1; mov x5, x3; X5") \
    X(branch_down_extr, "and x3, x3, 0x8000000000000000; extr x3, xzr, x3, 63; mov x5, x3; X5") \
    X(branch_down_carry, "and x3, x3, 0x8000000000000000; adds x3, x3, x3; adc x3, xzr, xzr; mov x5, x3; X5") \
    X(branch_down_shifted, "and x3, x3, 0x8000000000000000; mov x6, 0; add x3, x6, x3, lsr 63; mov x5, x3; X5") \
    X(branch_lane_sqrdmulh, "and x3, x3, 0x4000; fmov d0, x3; mov x6, 0x7fff; fmov d1, x6; sqrdmulh v0.4h, v0.4h, v1.4h; fmov x3, d0; ubfx x3, x3, 14, 1; mov x5, x3; X5") \
    X(branch_lane_sqdmulh, "and x3, x3, 0x8000; fmov d0, x3; mov x6, 0x7fff; fmov d1, x6; sqdmulh v0.4h, v0.4h, v1.4h; fmov x3, d0; and x3, x3, 1; mov x5, x3; X5") \
    X(branch_lane_mul, "and x3, x3, 1; fmov d0, x3; mov x6, 0x7fff; fmov d1, x6; mul v0.4h, v0.4h, v1.4h; ushr v0.4h, v0.4h, 14; fmov x3, d0; mov x5, x3; X5") \
    X(branch_lane_mls, "and x3, x3, 1; fmov d0, x3; mov x6, 0x7fff; fmov d1, x6; movi d2, 0; mls v2.4h, v0.4h, v1.4h; ushr v0.4h, v2.4h, 15; fmov x3, d0; mov x5, x3; X5") \
    X(branch_lane_umull, "and x3, x3, 0x8000; fmov d0, x3; mov x6, 0x7fff; fmov d1, x6; umull v0.4s, v0.4h, v1.4h; ushr v0.2s, v0.2s, 20; fmov x3, d0; mov x5, x3; X5") \
    X(branch_lane_srshr, "and x3, x3, 1; add x3, x3, 0xff; fmov d0, x3; mov x6, 0x7fff; fmov d1, x6; srshr v0.4h, v0.4h, 9; fmov x3, d0; mov x5, x3; X5") \
    X(branch_lane_rshrn, "and x3, x3, 1; add x3, x3, 0x7f; fmov d0, x3; mov x6, 0x7fff; fmov d1, x6; rshrn v0.8b, v0.8h, 8; fmov x3, d0; and x3, x3, 255; mov x5, x3; X5") \
    X(branch_lane_add, "and x3, x3, 1; fmov d0, x3; mov x6, 0x7fff; fmov d1, x6; add v0.4h, v0.4h, v1.4h; sshr v0.4h, v0.4h, 15; fmov x3, d0; ubfx x3, x3, 8, 8; mov x5, x3; X5") \
    X(branch_lane_compare, "and x3, x3, 1; fmov d0, x3; mov x6, 0x7fff; fmov d1, x6; cmgt v0.4h, v0.4h, 0; ushr v0.4h, v0.4h, 15; fmov x3, d0; mov x5, x3; X5") \
    X(branch_lane_saturated, "and x3, x3, 0x4000; fmov d0, x3; mov x6, 0x7fff; fmov d1, x6; uqxtn v0.8b, v0.8h; fmov x3, d0; and x3, x3, 1; mov x5, x3; X5") \
    X(branch_lane_average, "and x3, x3, 1; fmov d0, x3; mov x6, 0x7fff; fmov d1, x6; add v1.4h, v1.4h, v1.4h; urhadd v0.4h, v0.4h, v1.4h; ushr v0.4h, v0.4h, 15; fmov x3, d0; mov x5, x3; X5") \
    X(branch_lane_max, "and x3, x3, 0x8000; orr x3, x3, 1; fmov d0, x3; mov x6, 0x7fff; fmov d1, x6; movi d1, 0; smax v0.4h, v0.4h, v1.4h; fmov x3, d0; and x3, x3, 1; mov x5, x3; X5") \
    X(branch_lane_abs, "and x3, x3, 0x8000; orr x3, x3, 1; fmov d0, x3; mov x6, 0x7fff; fmov d1, x6; abs v0.4h, v0.4h; fmov x3, d0; and x3, x3, 2; mov x5, x3; X5") \
    X(branch_lane_across, "and x3, x3, 0x0001000000000000; fmov d0, x3; mov x6, 0x7fff; fmov d1, x6; addv h0, v0.4h; fmov x3, d0; and x3, x3, 1; mov x5, x3; X5") \
    X(shift_lane_ushl, "and x3, x3, 1; fmov d0, x3; mov x6, 0x7fff; fmov d1, x6; ushl v0.4h, v1.4h, v0.4h; fmov x3, d0; ubfx x3, x3, 15, 1; mov x5, x3; X5") \
    X(ok_eor, "eor x5, x3, x3; X5") \
    X(ok_overwritten, "str x3, [sp]; str x5, [sp]; ldr x5, [sp]; X5") \
    X(ok_other_byte, "str xzr, [sp]; strb w3, [sp, #1]; ldrb w5, [sp]; X5") \
    X(ok_other_lane, "mov v5.d[1], x3; LOW") \
    X(ok_upper_cleared, "mov v5.16b, v3.16b; fmov d5, d4; HIGH") \
    X(ok_upper_word, "mov x5, x3; bfi x5, x4, #0, #32; mov w5, w5; X5") \
    X(ok_counter_beside_carry, "mov x5, #3; 2: adcs x3, x3, x3; sub x5, x5, #1; cbnz x5, 2b") \
    X(ok_flags_overwritten, "cmp x3, #1; cmp x5, #1; IF eq") \
    X(ok_saturating_shift, "sqshl v5.8h, v3.8h, #5") \
    X(ok_select, "cmp x3, #1; csel x5, x4, x5, lo") \
    X(ok_table, "tbl v5.16b, {v4.16b}, v3.16b") \
    X(ok_tbl_public, "movi v4.16b, #3; tbl v5.16b, {v2.16b, v3.16b}, v4.16b; LOW") \
    X(branch_tbx_kept, "movi v4.16b, #16; tbx v3.16b, {v5.16b}, v4.16b; fmov x5, d3; X5") \
    X(ok_zeroed_line, "add x5, x4, #2048; str x3, [x5]; add x6, x5, #8; dc zva, x6; ldr x5, [x5]; X5") \
    X(ok_public, "str x3, [sp]; mov x0, sp; mov x1, #8; bl ct_public; ldr x5, [sp]; X5") \
    X(ok_public_address, "and x3, x3, #7; str x3, [sp]; mov x0, sp; mov x1, #8; bl ct_public; ldr x5, [sp]; ldrb w5, [x4, x5]") \
    X(ok_heap, "mov x0, #32; bl malloc; bl free; mov x0, #32; bl malloc; ldr x5, [x0, #8]; X5") \
    X(ok_fpsr_cleared, "sqrdmulh v5.8h, v3.8h, v3.8h; msr fpsr, xzr; mrs x5, fpsr; X5") \
    X(ok_scalable, "ptrue p0.d; mul z5.d, z4.d, z4.d; LOW") \
    X(ok_predicated_store, "str xzr, [sp, #8]; mov x6, #8; whilelo p1.b, xzr, x6; st1b {z3.b}, p1, [sp]; ldr x5, [sp, #8]; X5") \
    X(ok_predicated_load, "mov x6, #8; whilelo p1.b, xzr, x6; ld1b {z5.b}, p1/z, [x2]; HIGH") \
    X(branch_predicated_store, "mov x6, #9; whilelo p1.b, xzr, x6; st1b {z3.b}, p1, [sp]; ldrb w5, [sp, #8]; X5") \
    X(branch_predicated_load, "mov x6, #2; whilelo p1.d, xzr, x6; ld1d {z5.d}, p1/z, [x2]; HIGH") \
    X(address_predicate, "whilelo p1.b, xzr, x3") \
    X(unknown_predicate, "ptrue p0.b; cmpeq p1.b, p0/z, z3.b, #0") \
    X(unknown_gather, "ptrue p0.d; mov v5.16b, v0.16b; ld1d {z5.d}, p0/z, [x4, z6.d]") \
    X(ok_lane_eor3, "mov v5.d[1], x3; eor3 v5.16b, v5.16b, v4.16b, v4.16b; xar v5.2d, v5.2d, v4.2d, #3; rax1 v5.2d, v5.2d, v5.2d; LOW") \
    X(ok_lane_widened, "mov v5.s[1], w3; uxtl v5.2d, v5.2s; LOW") \
    X(ok_lane_upper, "mov v5.d[0], x3; umull2 v5.2d, v5.4s, v5.4s; LOW") \
    X(ok_lane_narrowed, "xtn2 v5.4s, v3.2d; LOW") \
    X(ok_lane_by_element, "mov v6.16b, v4.16b; mov v6.s[0], w3; mul v5.4s, v4.4s, v6.s[1]; LOW") \
    X(ok_zip, "zip1 v5.2d, v4.2d, v3.2d; LOW") X(ok_uzp, "uzp2 v5.4s, v4.4s, v3.4s; LOW") X(ok_trn, "trn2 v5.2d, v4.2d, v3.2d; LOW") \
    X(ok_ext, "ext v5.16b, v4.16b, v3.16b, #8; LOW") X(ok_dup, "mov v5.d[0], x3; dup v5.2d, v5.d[1]; LOW") \
    X(ok_ld2, "stp x4, x3, [sp]; stp x4, x3, [sp, #16]; ld2 {v5.2d, v6.2d}, [sp]; LOW; HIGH") \
    X(ok_st2, "st2 {v3.2d, v4.2d}, [sp]; ldr x5, [sp, #8]; X5") \
    X(ok_vector_eor, "eor v5.16b, v3.16b, v3.16b; LOW") \
    X(branch_lane_widened, "mov v5.s[1], w3; uxtl v5.2d, v5.2s; HIGH") \
    X(branch_lane_upper, "mov v5.s[2], w3; smlal2 v5.2d, v5.4s, v4.4s; fmov w5, s5; X5") \
    X(branch_lane_wide_source, "mov v5.s[3], w3; uaddw2 v5.2d, v4.2d, v5.4s; HIGH") \
    X(branch_lane_narrowed, "shrn2 v5.4s, v3.2d, #32; HIGH") \
    X(branch_lane_carry, "mov v5.b[0], w3; add v5.2d, v5.2d, v5.2d; umov w5, v5.b[7]; X5") \
    X(branch_zip, "zip2 v5.4s, v4.4s, v3.4s; LOW") X(branch_uzp, "uzp1 v5.4s, v4.4s, v3.4s; HIGH") X(branch_trn, "trn1 v5.8h, v4.8h, v3.8h; LOW") \
    X(branch_rev, "mov v5.s[0], w3; rev64 v5.4s, v5.4s; mov w5, v5.s[1]; X5") X(branch_dup_lane, "mov v5.b[15], w3; dup v5.8b, v5.b[15]; LOW") \
    X(branch_short_ext, "ext v5.8b, v4.8b, v3.8b, #1; umov w5, v5.b[7]; X5") \
    X(branch_ld3, "stp x4, x4, [sp]; stp x4, x3, [sp, #16]; ld3 {v5.2d, v6.2d, v7.2d}, [sp]; HIGH") \
    X(branch_ld2r, "stp x4, x3, [sp]; ld2r {v4.2d, v5.2d}, [sp]; HIGH") \
    X(branch_rare, "and x5, x3, #31; cmp x5, #22; IF eq") \
    X(branch_longer, "and x5, x3, #3; add x5, x5, #1; 2: sub x5, x5, #1; cbnz x5, 2b") \
    X(branch_cbz, "mov x5, x3; X5") \
    X(branch_tbz, "bfi x5, x3, #32, #8; tbz x5, #37, 1f; nop; 1:") \
    X(branch_adcs, "adds x6, x3, x3; adcs x6, xzr, xzr; IF eq") \
    X(branch_adc, "adds x6, x3, x3; adc x5, xzr, xzr; X5") \
    X(branch_sbcs, "subs x6, x3, x4; sbcs x6, xzr, xzr; IF mi") \
    X(branch_sbc, "subs x6, x3, x4; sbc x5, x4, x4; X5") \
    X(branch_ngc, "subs x6, x3, x4; ngc x5, xzr; X5") \
    X(branch_carry_chain, "adds x6, x3, x3; adcs x6, x4, x4; adcs x6, x4, x4; cset x5, cs; X5") \
    X(branch_ccmp_flags, "cmp x3, x4; ccmp x5, #1, #0, lo; IF eq") \
    X(branch_ccmp_operand, "ccmp x3, #1, #0, eq; IF eq") \
    X(branch_ccmn, "cmp x3, x4; ccmn x5, #1, #4, lo; IF eq") \
    X(branch_cfinv, "cmp x3, x4; cfinv; IF cs") \
    X(branch_rmif, "rmif x3, #3, #15; IF eq") \
    X(branch_csel_flags, "cmp x3, x4; csel x5, x4, xzr, lo; X5") \
    X(branch_csel_value, "csel x5, x3, x4, eq; X5") \
    X(branch_csetm, "tst x3, #4; csetm x5, ne; X5") \
    X(branch_nzcv_out, "cmp x3, x4; mrs x5, nzcv; X5") \
    X(branch_nzcv_in, "msr nzcv, x3; IF eq") \
    X(branch_fpsr, "msr fpsr, xzr; sqrdmulh v5.8h, v3.8h, v3.8h; mrs x5, fpsr; X5") \
    X(branch_umulh, "umulh x5, x3, x4; X5") \
    X(branch_madd, "madd x5, x4, x4, x3; X5") \
    X(branch_extr, "extr x5, x3, xzr, #60; X5") \
    X(branch_movk, "mov x5, x3; movk x5, #0; X5") \
    X(branch_bfi, "bfi x5, x3, #3, #2; X5") \
    X(branch_bfxil, "bfxil x5, x3, #56, #8; X5") \
    X(branch_bfxil_high, "mov x6, x4; bfi x6, x3, #56, #8; bfxil x5, x6, #56, #8; X5") \
    X(branch_both_widths, "mov x6, x3; bfi x6, x4, #0, #32; add x5, x6, w6, uxtw; X5") \
    X(branch_overlap, "str x3, [sp]; str wzr, [sp]; ldur w5, [sp, #1]; X5") \
    X(branch_signed_load, "ldrsb x6, [x2]; bfxil x5, x6, #56, #8; X5") \
    X(branch_pair, "stp x4, x3, [sp]; ldp x6, x5, [sp]; X5") \
    X(branch_exclusive, "mov x6, sp; ldxr x5, [x6]; stxr w7, x3, [x6]; ldr x5, [sp]; X5") \
    X(branch_swap, "mov x6, sp; swp x3, x5, [x6]; ldr x5, [sp]; X5") \
    X(branch_atomic_add, "mov x6, sp; str x3, [sp]; ldadd x4, x5, [x6]; X5") \
    X(branch_lane_kept, "mov v5.16b, v3.16b; mov v5.d[0], x4; HIGH") \
    X(branch_lane_load, "ld1 {v5.d}[1], [x2]; HIGH") \
    X(branch_lane_store, "st1 {v3.d}[1], [sp]; ldr x5, [sp]; X5") \
    X(branch_ld2, "stp x4, x3, [sp]; stp x4, x4, [sp, #16]; ld2 {v4.2d, v5.2d}, [sp]; LOW") \
    X(branch_ld2_lane, "mov v5.16b, v3.16b; ld2 {v5.d, v6.d}[0], [x4]; HIGH") \
    X(branch_st4, "st4 {v3.2d, v4.2d, v5.2d, v6.2d}, [sp]; ldr x5, [sp, #32]; X5") \
    X(branch_ld1r, "ld1r {v5.2d}, [x2]; HIGH") \
    X(branch_dup, "dup v5.2d, x3; HIGH") \
    X(branch_smov, "smov x5, v3.b[9]; X5") \
    X(branch_narrow_keeps, "mov v5.16b, v3.16b; xtn2 v5.4s, v4.2d; LOW") \
    X(branch_orr_keeps, "mov v5.16b, v3.16b; orr v5.4s, #1; LOW") \
    X(branch_tbl_index, "tbl v5.16b, {v4.16b}, v3.16b; LOW") \
    X(branch_tbl_table, "movi v4.16b, #17; tbl v5.16b, {v2.16b, v3.16b}, v4.16b; LOW") \
    X(branch_by_element, "mul v5.4s, v4.4s, v3.s[3]; LOW") \
    X(branch_accumulator, "mov v5.16b, v3.16b; mla v5.4s, v4.4s, v4.4s; LOW") \
    X(branch_aese_state, "mov v5.16b, v3.16b; aese v5.16b, v4.16b; LOW") \
    X(branch_scalable_end, "mul z5.d, z3.d, z4.d; str z5, [sp]; cntb x6; sub x6, x6, #8; ldr x5, [sp, x6]; X5") \
    X(ok_scalable_cleared, "mul z5.d, z3.d, z4.d; mov v5.16b, v4.16b; str z5, [sp]; cntb x6; sub x6, x6, #8; ldr x5, [sp, x6]; X5") \
    X(branch_exclusive_pair, "mov x6, sp; ldxp x5, x8, [x6]; stxp w7, x4, x3, [x6]; ldr x5, [sp, #8]; X5") \
    X(ok_literal, "mov v5.16b, v3.16b; ldr q5, 2f; ldr x0, 2f; add x5, x0, #1; cbz xzr, 3f; .p2align 4; 2: .quad 1, 2; 3: X5; HIGH") \
    X(second_thread, "mov x0, #0x100; mov x1, #0; mov x3, #0; mov x8, #220; svc #0") \
    /* what the stepper interprets: a wrong result leads to an unknown form */ \
    X(ok_conditions, "mov x9, #0; mov x6, #16; 2: sub x6, x6, #1; lsl x7, x6, #28; msr nzcv, x7; .irp c,eq,ne,hs,lo,mi,pl,vs,vc,hi,ls,ge,lt,gt,le\n" \
      "cset x7, \\c; mov x8, #1; b.\\c 1f; mov x8, #0; 1: eor x7, x7, x8; orr x9, x9, x7\n .endr; b.al 1f; mov x9, #1; 1: cbnz x6, 2b; WRONG x9") \
    X(ok_bit_tests, "mov x6, #1 << 40; mov x9, #1; cbnz w6, 1f; cbz x6, 1f; tbz x6, #40, 1f; tbnz x6, #8, 1f; tbnz xzr, #0, 1f; tbnz x6, #40, 2f; 1: mov x9, #2; 2: sub x9, x9, #1; WRONG x9") \
    X(ok_addresses, "2: adr x6, 2b; adr x7, 2b + 3; adrp x8, 2b; add x8, x8, :lo12:2b; ldr x9, 3f; eor x6, x6, x9; sub x7, x7, #3; eor x7, x7, x9; eor x8, x8, x9; orr x9, x6, x7; orr x9, x9, x8;" \
      "cbz xzr, 4f; .p2align 3; 3: .quad 2b; 4: WRONG x9") \
    X(ok_links, "adr x30, 2f; blr x30; 1: cbz xzr, 3f; 2: adr x9, 1b; eor x9, x9, x30; ret; 3: WRONG x9; bl 4f; 5: cbz xzr, 6f; 4: adr x9, 5b; eor x9, x9, x30; br x30; 6: WRONG x9") \
    X(ok_exclusive_status, "mov x6, sp; mov x9, #5; ldaxrb w5, [x6]; stlxrb w9, w4, [x6]; WRONG x9") \
    X(ok_registers, "stp x19, x27, [sp]; mov x19, #7; mov x27, x19; add x19, x19, x27; sub x9, x19, #14; ldp x19, x27, [sp]; WRONG x9") \
    X(ok_random_bytes, "str x3, [sp]; mov x3, #0; mov x0, sp; mov x1, #8; mov x2, #0; mov x8, #278; svc #1; ldr x5, [sp]; X5") \
    X(ok_new_mapping, ".macro MAP; mov x0, #0x300000000; mov x1, #4096; mov x2, #3; mov x3, #0x32; mov x4, #-1; mov x5, #0; mov x8, #222; svc #0; .endm\n" \
      "mov x9, x3; MAP; str x9, [x0]; MAP; ldr x5, [x0]; X5") \
    X(ok_signed, "adr x30, 2f; hint #25; hint #29; hint #25; .inst 0xd65f0bff; WRONG x4; 2:") \
    X(address_atomic_branch, "and x6, x3, #8; add x6, x6, x4; ldadd xzr, x5, [x6]; sub x5, x5, #1; X5") \
    X(stops_code_store, "adr x6, 2f; and x0, x6, #~0xffff; mov x1, #0x20000; mov x2, #7; mov x3, #0; mov x8, #226; svc #0; ldr w7, [x6]; str w7, [x6]; 2:") \
    X(stops_exit, "mov x0, #0; mov x3, #0; mov x8, #94; svc #0") \
    X(branch_scalable, "mul z5.d, z3.d, z4.d; LOW") \
    X(branch_scalable_sum, "mov v5.16b, v3.16b; ptrue p0.d; mla z5.d, p0/m, z4.d, z4.d; LOW") \
    X(branch_beside_public, "stp x3, x3, [sp]; mov x0, sp; mov x1, #8; bl ct_public; ldr x5, [sp, #8]; X5") \
    VECTOR(X, ext, "v5.16b, v4.16b, v3.16b, #12") VECTOR(X, aese, "v5.16b, v3.16b") VECTOR(X, aesmc, "v5.16b, v3.16b") \
    VECTOR(X, pmull2, "v5.1q, v3.2d, v4.2d") VECTOR(X, eor3, "v5.16b, v4.16b, v4.16b, v3.16b") VECTOR(X, bcax, "v5.16b, v4.16b, v3.16b, v5.16b") \
    VECTOR(X, xar, "v5.2d, v4.2d, v3.2d, #7") VECTOR(X, rax1, "v5.2d, v4.2d, v3.2d") VECTOR(X, sha256h, "q5, q3, v4.4s") \
    VECTOR(X, sha512h, "q5, q3, v4.2d") VECTOR(X, sha512h2, "q5, q4, v3.2d") VECTOR(X, sha512su1, "v5.2d, v4.2d, v3.2d") \
    VECTOR(X, sha512su0, "v5.2d, v3.2d") VECTOR(X, sqrdmulh, "v5.8h, v3.8h, v4.8h") VECTOR(X, sqrdmlah, "v5.8h, v3.8h, v4.8h") \
    VECTOR(X, bsl, "v5.16b, v3.16b, v4.16b") VECTOR(X, addv, "s5, v3.4s") VECTOR(X, udot, "v5.4s, v3.16b, v4.16b") VECTOR(X, cmhi, "v5.2d, v3.2d, v4.2d") \
    X(address_index, "and x5, x3, #7; ldrb w5, [x4, x5]") \
    X(address_constant, "mul x5, x3, xzr; ldrb w5, [x4, x5]") \
    X(address_base, "and x5, x3, #8; add x5, x5, x4; ldr x5, [x5]") \
    X(address_store, "and x5, x3, #8; str xzr, [sp, x5]") \
    X(address_prefetch, "prfm pldl1keep, [x4, x3]") \
    X(address_vector, "and x5, x3, #16; ldr q5, [x4, x5]") \
    X(address_step, "ld1 {v5.16b}, [x4], x3") \
    X(address_stack, "mov x6, sp; and x5, x3, #16; sub sp, sp, x5; str xzr, [sp]; mov sp, x6") \
    X(address_atomic, "and x5, x3, #8; add x5, x5, x4; ldadd xzr, x5, [x5]") \
    X(target_jump, "and x5, x3, #4; adr x6, 1f; add x6, x6, x5; br x6; 1: nop; nop") \
    X(target_return, "and x5, x3, #4; adr x30, 1f; add x30, x30, x5; ret; 1: nop; nop") \
    X(shift_general, "lsl x5, x4, x3") \
    X(shift_vector, "ushl v5.2d, v4.2d, v3.2d") \
    X(shift_saturating, "sqshl v5.8h, v4.8h, v3.8h") \
    X(branch_saturated_shift, "sqshl v5.8h, v3.8h, #5; mrs x5, fpsr; tbz x5, #27, 1f; nop; 1:") \
    X(variable_dividend, "udiv x5, x3, x4") \
    X(variable_divisor, "sdiv x5, x4, x3") \
    X(variable_float, "fmul d5, d3, d4") \
    X(system_argument, "mov x0, x3; mov x3, #0; mov x8, #172; svc #0") \
    X(system_write, "mov x0, #-1; mov x1, x2; mov x2, #4; mov x3, #0; mov x8, #64; svc #0") \
    X(system_other, "stp x2, x2, [sp]; mov x0, #-1; mov x1, sp; mov x2, #1; mov x3, #0; mov x8, #66; svc #0") \
    X(empty_nothing_public, "stp q4, q4, [x1]; mov x0, x4; mov x1, #8; bl ct_public") \
    X(mode_dit, "mrs x6, dit; lsl x5, x3, #24; msr dit, x5; msr dit, x6") \
    X(unknown_form, "fcmla v5.4s, v4.4s, v4.4s, #0") \
    X(empty_output, "stp q4, q4, [x1]")
ALL(LEAK)
/* Something is done before the call. */
static void *idle(void *p) { return pause(), p; }
static pthread_t thread;
#define FIRST(X) \
    X(second_before, "", if (!thread) pthread_create(&thread, NULL, idle, NULL)) \
    X(shared_before, "", mmap(NULL, 4096, 3, MAP_SHARED | MAP_ANONYMOUS, -1, 0)) \
    X(stops_changed_code, "", (mprotect((void *)((uintptr_t)op->run & ~0xffffull), 0x20000, 7), ((uint32_t *)op->run)[8] = 0xd503201f)) \
    X(branch_longer_vectors, "mul z5.d, z3.d, z4.d; str z5, [sp]; cntb x6; sub x6, x6, #8; ldr x5, [sp, x6]; X5", prctl(PR_SVE_SET_VL, 64))
#define BEFORE(f, text, code) LEAK(f, text) static void f##_first(const struct ct_op *op, uint8_t *work, uint8_t *secret, const uint8_t *in) { \
        memcpy(work, in, 32), memset(secret, 1, 32); code; }
FIRST(BEFORE)
/* The same copy from two lines, through a function that passes for Rust's library. */
static void through(uint8_t *, const uint8_t *, void *(*)(void *, const void *, size_t));
static void *(*volatile copy)(void *, const void *, size_t) = memcpy;
static int ok_two_callers(const struct ct_op *op, uint8_t *out, const uint8_t *in) {
    through(out, in, copy);
    through(out + 16, in + 16, copy);
    return !op;
}
#define OP(f, text) {.set = "-", .name = #f, .inputs = "Key:32", .out_len = 32, .run = f},
#define PREPARED(f, text, code) {.set = "-", .name = #f, .inputs = "Key:32", .out_len = 32, .work_len = 32, .prepare = f##_first, .run = f},
static const struct ct_op ops[] = {ALL(OP) FIRST(PREPARED) OP(ok_two_callers, )};
static const struct ct_lib lib = {CT_ABI, "leaks", sizeof ops / sizeof *ops, ops};
const struct ct_lib *ct_open(const char *arg) { return (void)arg, &lib; }
#line 1 "/rustc/x.rs"
__attribute__((noinline)) static void through(uint8_t *out, const uint8_t *in, void *(*f)(void *, const void *, size_t)) { f(out, in, 16); __asm__ volatile(""); }
