/* leaks.c: short functions that are wrong on purpose (and a few that only look so), to test steptaint.
 * The first word of a name is the report that is expected ("moved": a branch if STEPTAINT_PLACE is set, else none).  At the start rax holds a secret word, rdx points to the
 * secret, r8 to a public table; zmm2 is public, zmm0 zero, k2 = 0xfe, and 128 bytes of stack are free.  Needs AVX-512 IFMA,
 * VAES, GFNI and SHA.  WITH calls a function and has the secret word in rdx afterwards. */
#include "ct.h"

__attribute__((used, aligned(64))) static uint64_t table[128] = {1, 2, 3, 4, 5, 6, 7, 8};
__asm__(".intel_syntax noprefix\n"
        ".macro Z_BR; jz 1f; nop; 1:; .endm; .macro RCX_BR; test rcx, rcx; Z_BR; .endm; .macro LOW_BR; vmovq rcx, xmm1; RCX_BR; .endm\n"
        ".macro FRAME; vstmxcsr [rsp + 64]; mov dword ptr [rsp + 68], 0x1fbf; vldmxcsr [rsp + 68]; .endm; .macro BACK; vldmxcsr [rsp + 64]; .endm\n"
        ".macro RARE; cmp al, 90; sete cl; movzx ecx, cl; vmovq xmm3, rcx; .endm\n" /* a secret byte that is 0 in most runs */
        ".macro WITH f; push rbx; push rbx; mov rbx, [rsi]; call \\f@PLT; mov rdx, rbx; pop rbx; pop rbx; .endm\n"
        ".att_syntax");
#ifdef NO_AVX512 /* for valgrind */
#define WIDE "vmovdqu ymm2, [r8]"
#else
#define WIDE "vmovdqu64 zmm2, [r8]; mov ecx, 0xfe; kmovb k2, ecx"
#endif
#define LEAK(name, text)                                                                                     \
    int name(const struct ct_op *, uint8_t *, const uint8_t *);                                              \
    __asm__(".intel_syntax noprefix; .text; .type " #name ", @function\n" #name ": sub rsp, 136; vmovdqu ymm0, [rdx]; vmovdqu [rsi], ymm0\n" \
            "vmovdqu xmm0, [rdx + 32]; vmovdqu [rsi + 32], xmm0; vpxor xmm0, xmm0, xmm0; mov rax, [rdx]; lea r8, [rip + table]\n" \
            WIDE "\n" text "\nadd rsp, 136; vzeroupper; xor eax, eax; ret; .att_syntax");
#define ALL(X) \
    /* one secret bit that arithmetic carries up, down or through a lane to another place */ \
    X(branch_up_add, "and eax, 1; mov rdx, 0x7fffffffffffffff; add rax, rdx; shr rax, 63; mov rcx, rax; RCX_BR") \
    X(branch_up_sub, "and eax, 1; xor edx, edx; sub rdx, rax; mov rax, rdx; shr rax, 63; mov rcx, rax; RCX_BR") \
    X(branch_up_neg, "and eax, 1; neg rax; shr rax, 63; mov rcx, rax; RCX_BR") \
    X(branch_up_imul, "and eax, 1; mov rdx, 0x8000000000000001; imul rax, rdx; shr rax, 63; mov rcx, rax; RCX_BR") \
    X(branch_up_mul_high, "and eax, 1; add eax, 1; mov rdx, -1; mul rdx; mov rax, rdx; mov rcx, rax; RCX_BR") \
    X(branch_up_shl, "and eax, 1; shl rax, 63; shr rax, 63; mov rcx, rax; RCX_BR") \
    X(branch_up_lea, "and eax, 1; lea eax, [rax + rax * 2 + 0x7ffffffd]; shr eax, 31; mov rcx, rax; RCX_BR") \
    X(branch_up_rounding, "movzx eax, al; imul rax, rax, 20159; add rax, 0x100000; shr rax, 21; mov rcx, rax; RCX_BR") \
    X(branch_up_setb, "and eax, 1; cmp rax, 1; setb al; movzx eax, al; shl rax, 63; sar rax, 63; shr rax, 40; mov rcx, rax; RCX_BR") \
    X(branch_up_sbb, "and eax, 1; cmp rax, 1; sbb rax, rax; shr rax, 63; mov rcx, rax; RCX_BR") \
    X(branch_up_inc, "and eax, 1; add eax, 0xfffe; inc eax; shr eax, 16; mov rcx, rax; RCX_BR") \
    X(branch_down_compare, "mov rdx, 0x8000000000000000; and rax, rdx; cmp rax, 5; setb al; movzx eax, al; mov rcx, rax; RCX_BR") \
    X(branch_down_sar, "mov rdx, 0x8000000000000000; and rax, rdx; sar rax, 63; and eax, 1; mov rcx, rax; RCX_BR") \
    X(branch_down_mul_high, "mov rdx, 0x8000000000000000; and rax, rdx; mov edx, 3; mul rdx; mov rax, rdx; and eax, 1; mov rcx, rax; RCX_BR") \
    X(branch_down_imul_high, "mov rdx, 0x8000000000000000; and rax, rdx; mov edx, 3; imul rdx; mov rax, rdx; and eax, 1; mov rcx, rax; RCX_BR") \
    X(branch_down_bswap, "mov rdx, 0x8000000000000000; and rax, rdx; bswap rax; movzx eax, al; mov rcx, rax; RCX_BR") \
    X(branch_down_rol, "mov rdx, 0x8000000000000000; and rax, rdx; rol rax, 1; and eax, 1; mov rcx, rax; RCX_BR") \
    X(branch_down_lzcnt, "mov rdx, 0x8000000000000000; and rax, rdx; or rax, 1; lzcnt rax, rax; and eax, 1; mov rcx, rax; RCX_BR") \
    X(branch_down_popcnt, "mov rdx, 0x8000000000000000; and rax, rdx; popcnt rax, rax; and eax, 1; mov rcx, rax; RCX_BR") \
    X(branch_down_bt, "mov rdx, 0x8000000000000000; and rax, rdx; bt rax, 63; setc al; movzx eax, al; mov rcx, rax; RCX_BR") \
    X(branch_down_shld, "mov rdx, 0x8000000000000000; and rax, rdx; xor edx, edx; shld rdx, rax, 1; mov rax, rdx; mov rcx, rax; RCX_BR") \
    X(branch_down_carry, "mov rdx, 0x8000000000000000; and rax, rdx; add rax, rax; adc eax, 0; mov rcx, rax; RCX_BR") \
    X(branch_down_movsx, "and eax, 0x80; movsx rax, al; shr rax, 63; mov rcx, rax; RCX_BR") \
    X(branch_lane_mulhrsw, "FRAME; and eax, 0x4000; mov edx, 0x7fff; vmovd xmm1, edx; vmovq xmm0, rax; vpmulhrsw xmm0, xmm0, xmm1; vmovq rax, xmm0; shr eax, 13; and eax, 1; BACK; mov rcx, rax; RCX_BR") \
    X(branch_lane_mulhw, "FRAME; and eax, 0x8000; mov edx, 0x7fff; vmovd xmm1, edx; vmovq xmm0, rax; vpmulhw xmm0, xmm0, xmm1; vmovq rax, xmm0; shr eax, 14; and eax, 1; BACK; mov rcx, rax; RCX_BR") \
    X(branch_lane_mullw, "FRAME; and eax, 1; mov edx, 0x7fff; vmovd xmm1, edx; vmovq xmm0, rax; vpmullw xmm0, xmm0, xmm1; vpsrlw xmm0, xmm0, 14; vmovq rax, xmm0; BACK; mov rcx, rax; RCX_BR") \
    X(branch_lane_mulld, "FRAME; and eax, 1; mov edx, 0x7fff; vmovd xmm1, edx; vmovq xmm0, rax; vpslld xmm1, xmm1, 16; vpmulld xmm0, xmm0, xmm1; vpsrld xmm0, xmm0, 30; vmovq rax, xmm0; BACK; mov rcx, rax; RCX_BR") \
    X(branch_lane_muludq, "FRAME; and eax, 0x80000000; mov edx, 0x7fff; vmovd xmm1, edx; vmovq xmm0, rax; vpmuludq xmm0, xmm0, xmm1; vpsrlq xmm0, xmm0, 40; vmovq rax, xmm0; BACK; mov rcx, rax; RCX_BR") \
    X(branch_lane_addw, "FRAME; and eax, 1; mov edx, 0x7fff; vmovd xmm1, edx; vmovq xmm0, rax; vpaddw xmm0, xmm0, xmm1; vpsraw xmm0, xmm0, 15; vmovq rax, xmm0; shr eax, 8; BACK; mov rcx, rax; RCX_BR") \
    X(branch_lane_compare, "FRAME; and eax, 1; vmovq xmm0, rax; vpxor xmm1, xmm1, xmm1; vpcmpgtw xmm0, xmm0, xmm1; vpsrlw xmm0, xmm0, 15; vmovq rax, xmm0; BACK; mov rcx, rax; RCX_BR") \
    X(branch_lane_mask, "FRAME; and eax, 1; vmovq xmm0, rax; vpxor xmm1, xmm1, xmm1; vpcmpgtw xmm0, xmm0, xmm1; vpmovmskb eax, xmm0; shr eax, 1; and eax, 1; BACK; mov rcx, rax; RCX_BR") \
    X(branch_lane_average, "FRAME; and eax, 1; mov edx, 0x7fff; vmovd xmm1, edx; vmovq xmm0, rax; vpaddw xmm1, xmm1, xmm1; vpavgw xmm0, xmm0, xmm1; vpsrlw xmm0, xmm0, 15; vmovq rax, xmm0; BACK; mov rcx, rax; RCX_BR") \
    X(branch_lane_saturated, "FRAME; and eax, 0x4000; vmovq xmm0, rax; vpackuswb xmm0, xmm0, xmm0; vmovq rax, xmm0; and eax, 1; BACK; mov rcx, rax; RCX_BR") \
    X(branch_lane_maddwd, "FRAME; and eax, 1; mov edx, 0x7fff; vmovd xmm1, edx; vmovq xmm0, rax; vpmaddwd xmm0, xmm0, xmm1; vpsrld xmm0, xmm0, 14; vmovq rax, xmm0; BACK; mov rcx, rax; RCX_BR") \
    X(branch_lane_subus, "FRAME; and eax, 0x8000; mov edx, 0x7fff; vmovd xmm1, edx; vmovq xmm0, rax; vpsubusw xmm0, xmm0, xmm1; vmovq rax, xmm0; and eax, 1; BACK; mov rcx, rax; RCX_BR") \
    X(branch_lane_min, "FRAME; and eax, 0x8000; or eax, 1; vmovq xmm0, rax; vpxor xmm1, xmm1, xmm1; vpmaxsw xmm0, xmm0, xmm1; vmovq rax, xmm0; and eax, 1; BACK; mov rcx, rax; RCX_BR") \
    X(branch_lane_abs, "FRAME; and eax, 0x8000; or eax, 1; vmovq xmm0, rax; vpabsw xmm0, xmm0; vmovq rax, xmm0; and eax, 2; BACK; mov rcx, rax; RCX_BR") \
    X(branch_lane_shift_by, "FRAME; and eax, 1; mov edx, 0x7fff; vmovd xmm1, edx; vmovq xmm0, rax; vpsllvd xmm0, xmm1, xmm0; vmovq rax, xmm0; shr eax, 15; and eax, 1; BACK; mov rcx, rax; RCX_BR") \
    X(clean_xor, "xor eax, eax; test rax, rax; Z_BR") \
    X(clean_counter_beside_carry, "mov ecx, 3; 2: adc rax, rax; dec ecx; jnz 2b") \
    X(clean_overwritten, "mov [rsp], rax; mov qword ptr [rsp], 1; mov rcx, [rsp]; RCX_BR") \
    X(clean_other_lane, "vmovq xmm1, rax; vpaddq xmm1, xmm1, xmm2; vmovdqu [rsp], xmm1; mov rcx, [rsp + 8]; RCX_BR") \
    X(clean_vpxor, "vpbroadcastq zmm1, rax; vpxorq zmm1, zmm1, zmm1; LOW_BR") \
    X(clean_ternlog, "vpbroadcastq zmm1, rax; vpternlogq zmm1, zmm2, zmm1, 0xcc; LOW_BR") \
    X(clean_kxor, "kmovb k1, eax; kxorw k1, k1, k1; vmovdqu64 zmm1{k1}{z}, [r8]") \
    X(clean_public_mask, "vpbroadcastq zmm1, rax; vmovdqa64 zmm1{k2}{z}, zmm1; LOW_BR") \
    X(clean_unused_mask_bits, "mov ecx, eax; mov cl, 0xc9; kmovd k1, ecx; vmovdqu64 zmm1{k1}{z}, [r8]") \
    X(cmov_memory, "test al, 1; cmovz rcx, [r8]") \
    X(cmov_stack_word, "mov [rsp], r8; cmp rax, r8; cmovb cx, [rsp]") \
    X(cmov_parity, "test al, al; cmovp ecx, [rip + table]") \
    X(cmov_past_inc, "add rax, rax; inc r8; cmovc rcx, [rdx]") \
    X(clean_cmov_register, "mov rdx, [r8]; test al, 1; cmovz rcx, rdx") \
    X(clean_cmov_memory_public_flags, "add rax, rax; inc r8; cmovz rcx, [rdx]") \
    X(clean_setcc_memory, "test al, 1; setz byte ptr [rsp]") \
    X(clean_pext_data, "mov ecx, 0x55; pext rcx, rax, rcx") \
    X(clean_product, "FRAME; vpbroadcastq zmm1, rax; vpmadd52luq zmm2, zmm1, zmm1; BACK") \
    X(branch_rare_digit, "and eax, 31; cmp eax, 22; Z_BR") \
    X(branch_carry_past_dec, "add rax, rax; mov ecx, 1; dec ecx; jc 1f; nop; 1:") \
    X(branch_adox, "xor ecx, ecx; adox rax, rax; jo 1f; nop; 1:") \
    X(branch_shift_by_zero, "test al, 1; mov ecx, 0; mov edx, 1; shl edx, cl; Z_BR") \
    X(branch_sbb, "add rax, rax; sbb rcx, rcx; RCX_BR") \
    X(branch_setcc, "cmp al, 99; mov ecx, 0; setb ch; RCX_BR") \
    X(branch_cmov, "xor ecx, ecx; mov edx, 1; test al, 1; cmovz ecx, edx; RCX_BR") \
    X(branch_partial_register, "mov ax, 0; mov rcx, rax; RCX_BR") \
    X(branch_high_product, "mov ecx, 3; mul rcx; mov rcx, rdx; RCX_BR") \
    X(branch_mulx, "mov rdx, rax; mulx rcx, rax, [r8]; RCX_BR") \
    X(branch_xchg, "xor ecx, ecx; xchg rcx, rax; RCX_BR") \
    X(branch_jrcxz, "movzx ecx, al; jrcxz 1f; nop; 1:") \
    X(branch_push_pop, "push rax; pop rcx; RCX_BR") \
    X(branch_push_from_far, "sub rsp, 0x5000; mov [rsp + 0x4ec0], rax; push qword ptr [rsp + 0x4ec0]; pop rcx; add rsp, 0x5000; RCX_BR") \
    X(branch_stack_overlap, "mov [rsp], rax; mov dword ptr [rsp], 0; mov ecx, [rsp + 1]; RCX_BR") \
    X(branch_movs, "mov rdi, rsp; mov rsi, rdx; mov ecx, 8; rep movsb; movzx ecx, byte ptr [rsp + 7]; RCX_BR") \
    X(branch_stos, "mov rdi, rsp; mov ecx, 2; rep stosq; mov rcx, [rsp + 8]; RCX_BR") \
    X(branch_shuffle, "vmovq xmm1, rax; vpshufd xmm1, xmm1, 0x4e; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(branch_legacy_keeps_upper, "vmovq xmm1, rax; vpbroadcastq ymm1, xmm1; pxor xmm1, xmm1; vextracti128 xmm1, ymm1, 1; LOW_BR") \
    X(branch_vzeroupper_low, "vmovq xmm1, rax; vzeroupper; LOW_BR") \
    X(branch_shift_count, "and eax, 63; vmovq xmm1, rax; vpsllq xmm1, xmm2, xmm1; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(branch_vpshufb_index, "vmovq xmm1, rax; vpshufb xmm1, xmm2, xmm1; LOW_BR") \
    X(branch_blendv, "vmovq xmm1, rax; vblendvpd xmm1, xmm2, xmm0, xmm1; LOW_BR") \
    X(branch_movmsk, "vmovq xmm1, rax; vpmovmskb ecx, xmm1; RCX_BR") \
    X(branch_vptest, "vmovq xmm1, rax; vptest xmm1, xmm2; Z_BR") \
    X(branch_top_lane, "vmovq xmm1, rax; vinserti64x2 zmm3, zmm2, xmm1, 3; vextracti64x2 xmm1, zmm3, 3; LOW_BR") \
    X(branch_vzeroupper_zmm16, "vpbroadcastq zmm16, rax; vzeroupper; vextracti64x2 xmm1, zmm16, 3; LOW_BR") \
    X(branch_vpermi2q_index, "vpbroadcastq zmm1, rax; vpermi2q zmm1, zmm2, zmm2; LOW_BR") \
    X(branch_vpermq_index, "vpbroadcastq zmm1, rax; vpermq zmm1, zmm1, zmm2; LOW_BR") \
    X(branch_kmov, "kmovq k1, rax; kmovq rcx, k1; RCX_BR") \
    X(branch_kmov_memory, "kmovw k1, [rdx]; kmovw [rsp], k1; movzx ecx, byte ptr [rsp + 1]; RCX_BR") \
    X(branch_kortest, "kmovb k1, eax; kortestb k1, k1; Z_BR") \
    X(branch_mask_merges, "kmovb k1, eax; vmovdqa64 zmm0{k1}, zmm2; vmovq rcx, xmm0; RCX_BR") \
    X(branch_mask_zeroes, "kmovb k1, eax; vpaddq zmm1{k1}{z}, zmm2, zmm2; LOW_BR") \
    X(branch_mask_keeps, "vpbroadcastq zmm1, rax; vmovdqa64 zmm1{k2}, zmm2; LOW_BR") \
    X(branch_vpblendvb_first, "vmovq xmm3, rax; vpblendvb xmm1, xmm3, xmm2, xmm0; LOW_BR") \
    X(branch_vpblendvb_second, "vmovq xmm3, rax; vpcmpeqd xmm4, xmm4, xmm4; vpblendvb xmm1, xmm2, xmm3, xmm4; LOW_BR") \
    X(branch_vpblendvb_mask, "vmovq xmm3, rax; vpblendvb xmm1, xmm2, xmm0, xmm3; LOW_BR") \
    X(clean_vpblendvb_other, "vmovq xmm3, rax; vpblendvb xmm1, xmm2, xmm3, xmm0; LOW_BR") \
    X(clean_vpshufd_other, "vmovq xmm1, rax; vpshufd xmm1, xmm1, 0x4e; LOW_BR") \
    X(branch_vpermq_word, "vmovq xmm1, rax; vpermq ymm1, ymm1, 0xcf; vmovdqu [rsp], ymm1; mov rcx, [rsp + 16]; RCX_BR") \
    X(clean_vpermq_other, "vmovq xmm1, rax; vpermq ymm1, ymm1, 0xcf; LOW_BR") \
    X(branch_vpermq_upper, "vmovdqu64 [rsp], zmm2; mov [rsp + 32], rax; vpermq zmm1, [rsp], 0; vmovdqu64 [rsp], zmm1; mov rcx, [rsp + 56]; RCX_BR") \
    X(branch_vinserti128_new, "vmovq xmm3, rax; vinserti128 ymm1, ymm2, xmm3, 1; vmovdqu [rsp], ymm1; mov rcx, [rsp + 16]; RCX_BR") \
    X(branch_vinserti128_kept, "vmovq xmm3, rax; vinserti128 ymm1, ymm3, xmm2, 1; LOW_BR") \
    X(clean_vinserti128_replaced, "vmovq xmm3, rax; vinserti128 ymm1, ymm3, xmm2, 0; LOW_BR") \
    X(branch_vpshufb_data, "vmovq xmm3, rax; vpshufb xmm1, xmm3, xmm0; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(branch_vpshufb_memory, "vpinsrb xmm3, xmm0, eax, 2; vpshufb xmm1, xmm3, [r8]; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(branch_vpshufb_high_index, "vpinsrq xmm3, xmm0, rax, 1; mov ecx, 0x7f; vmovq xmm4, rcx; vpshufb xmm1, xmm3, xmm4; LOW_BR") \
    X(branch_vpshufb_upper, "vmovq xmm3, rax; vinserti128 ymm3, ymm2, xmm3, 1; vpshufb ymm1, ymm3, ymm0; vmovdqu [rsp], ymm1; mov rcx, [rsp + 24]; RCX_BR") \
    X(clean_vpshufb_other, "vpinsrq xmm3, xmm0, rax, 1; vpshufb xmm1, xmm3, xmm0; LOW_BR") \
    X(clean_vpshufb_zero, "vmovq xmm3, rax; vpcmpeqd xmm4, xmm4, xmm4; vpshufb xmm1, xmm3, xmm4; LOW_BR") \
    X(branch_blend_first, "vpbroadcastq zmm3, rax; vpblendmq zmm1{k2}, zmm3, zmm2; LOW_BR") \
    X(branch_compare, "vpbroadcastq zmm1, rax; vpcmpltuq k1, zmm1, zmm2; kshiftrb k1, k1, 7; knotb k1, k1; kandb k1, k1, k1; kmovb ecx, k1; RCX_BR") \
    X(branch_masked_compare, "kmovb k1, eax; vptestmq k3{k1}, zmm2, zmm2; kmovb ecx, k3; RCX_BR") \
    X(branch_mask_to_vector, "vpbroadcastq zmm1, rax; vptestmq k1, zmm1, zmm2; vpmovm2q zmm1, k1; LOW_BR") \
    X(branch_ternlog, "vpbroadcastq zmm3, rax; vpternlogq zmm1, zmm2, zmm3, 0xaa; LOW_BR") \
    X(branch_accumulator, "vpbroadcastq zmm1, rax; FRAME; vpmadd52huq zmm1, zmm2, zmm2; BACK; LOW_BR") \
    X(branch_broadcast, "mov [rsp], rax; vpaddq zmm1, zmm2, [rsp]{1to8}; vextracti64x2 xmm1, zmm1, 3; LOW_BR") \
    X(branch_masked_store, "mov [rsp], rax; vmovdqu64 [rsp]{k2}, zmm2; mov rcx, [rsp]; RCX_BR") \
    X(target_jump, "and eax, 1; lea rcx, [rip + 1f]; add rcx, rax; jmp rcx; 1: nop") \
    X(target_return, "and eax, 1; lea rcx, [rip + 1f]; add rcx, rax; push rcx; ret; 1: nop") \
    X(target_call, "and eax, 1; lea rcx, [rip + 1f]; add rcx, rax; mov [rsp], rcx; call [rsp]; jmp 2f; 1: nop; ret; 2:") \
    X(address_index, "movzx eax, al; mov rcx, [r8 + rax]") \
    X(address_constant, "imul rax, rax, 0; mov rcx, [r8 + rax]") \
    X(variable_mask_alone, "vmovq xmm1, rax; vpmovb2m k1, xmm1; vpxor xmm1, xmm1, xmm1; vpcompressb xmm1{k1}{z}, xmm1; kxorq k1, k1, k1") \
    X(address_base, "movzx eax, al; add r8, rax; add rcx, [r8]") \
    X(address_store, "and eax, 63; mov [rsp + rax], cl") \
    X(address_vector, "movzx eax, al; vmovdqu ymm1, [r8 + rax]") \
    X(address_prefetch, "movzx eax, al; prefetcht0 [r8 + rax]") \
    X(address_count, "mov ecx, eax; and ecx, 7; xor eax, eax; mov rdi, rsp; rep stosq") \
    X(address_stack_pointer, "and eax, 8; mov rdx, rsp; sub rsp, rax; push rcx; mov rsp, rdx") \
    X(address_gather, "movzx eax, al; vpbroadcastq zmm3, rax; vpgatherqq zmm1{k2}, [r8 + zmm3]") \
    X(branch_gathered, "mov qword ptr [rsp], 0; mov [rsp + 8], rax; mov ecx, 8; vpbroadcastq xmm3, rcx; vpxor xmm1, xmm1, xmm1; vpgatherqq xmm1{k2}, [rsp + xmm3]; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(clean_gathered_other_place, "mov qword ptr [rsp], 0; mov [rsp + 8], rax; vpxor xmm1, xmm1, xmm1; vpgatherqq xmm1{k2}, [rsp + xmm0]; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(clean_gather_skips, "mov qword ptr [rsp], 0; mov [rsp + 8], rax; mov ecx, 8; vpbroadcastq xmm3, rcx; vpxor xmm1, xmm1, xmm1; vpgatherqq xmm1{k2}, [rsp + xmm3]; LOW_BR") \
    X(branch_gather_keeps, "mov qword ptr [rsp], 0; mov [rsp + 8], rax; vmovq xmm1, rax; vpgatherqq xmm1{k2}, [rsp + xmm0]; LOW_BR") \
    X(branch_gathered_backwards, "mov qword ptr [rsp], 0; mov [rsp + 8], rax; mov ecx, -1; vmovq xmm3, rcx; vpslldq xmm3, xmm3, 4; vpxor xmm1, xmm1, xmm1; vpgatherdq xmm1{k2}, [rsp + xmm3 * 8 + 16]; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(branch_gathered_by_vector_mask, "mov qword ptr [rsp], 0; mov [rsp + 8], rax; mov ecx, 3; vmovq xmm3, rcx; vpcmpeqd xmm4, xmm4, xmm4; vpxor xmm1, xmm1, xmm1; vpgatherdd xmm1, [rsp + xmm3 * 4], xmm4; LOW_BR") \
    X(clean_vector_mask_skips, "mov qword ptr [rsp], 0; mov [rsp + 8], rax; mov ecx, 3; vmovq xmm3, rcx; vpxor xmm4, xmm4, xmm4; vpxor xmm1, xmm1, xmm1; vpgatherdd xmm1, [rsp + xmm3 * 4], xmm4; LOW_BR") \
    X(branch_secret_vector_mask, "RARE; vpslld xmm4, xmm3, 31; vpxor xmm1, xmm1, xmm1; vpgatherdd xmm1, [r8 + xmm0], xmm4; LOW_BR") \
    X(branch_scattered, "vmovdqu [rsp], ymm0; mov ecx, 16; vpinsrq xmm3, xmm0, rcx, 1; vpinsrq xmm1, xmm0, rax, 1; vpscatterqq [rsp + xmm3]{k2}, xmm1; mov rcx, [rsp + 16]; RCX_BR") \
    X(clean_scatter_skips, "vmovdqu [rsp], ymm0; mov ecx, 16; vpinsrq xmm3, xmm0, rcx, 1; vmovq xmm1, rax; vpscatterqq [rsp + xmm3]{k2}, xmm1; mov rcx, [rsp]; or rcx, [rsp + 16]; RCX_BR") \
    X(clean_scatter_overwrites, "vmovdqu [rsp], ymm0; mov ecx, 16; vpinsrq xmm3, xmm0, rcx, 1; mov [rsp + 16], rax; vpscatterqq [rsp + xmm3]{k2}, xmm2; mov rcx, [rsp + 16]; RCX_BR") \
    X(address_scatter, "RARE; kxnorb k1, k1, k1; vpscatterqq [rsp + xmm3]{k1}, xmm2") \
    X(mask_scatter, "kmovb k1, eax; vpscatterqq [rsp + xmm0]{k1}, xmm2") \
    X(branch_after_masked_scatter, "RARE; kmovb k1, ecx; vmovdqu [rsp], ymm0; vpscatterqq [rsp + xmm0]{k1}, xmm2; mov rcx, [rsp]; RCX_BR") \
    X(mask_load, "kmovb k1, eax; vmovdqu64 zmm1{k1}{z}, [r8]") \
    X(mask_upper_bits, "mov ecx, eax; mov cl, 0xc9; kmovd k1, ecx; vmovdqu32 zmm1{k1}{z}, [r8]") \
    X(mask_narrow_store, "mov ecx, eax; mov cx, 0xffff; kmovd k1, ecx; vpmovwb [rsp]{k1}, zmm2") \
    X(branch_narrow_keeps, "mov [rsp], rax; vpmovqb [rsp]{k2}, zmm2; movzx ecx, byte ptr [rsp]; RCX_BR") \
    X(stored_narrow_global, "vpbroadcastq zmm3, rax; vpmovqb [r8 + 512], zmm3") \
    X(MXCSR_upper_bits, "mov ecx, eax; mov cl, 0; kmovw k1, ecx; vpmulld zmm1{k1}, zmm2, zmm2") \
    X(mask_blend, "kmovb k1, eax; vpblendmq zmm1{k1}, zmm2, [r8]") \
    X(mask_permute, "kmovb k1, eax; vpermi2q zmm1{k1}, zmm2, [r8]") \
    X(mask_store, "kmovb k1, eax; vmovdqu64 [rsp]{k1}, zmm2") \
    X(mask_folded, "kmovb k1, eax; vporq zmm1{k1}, zmm2, [r8]") \
    X(mask_of_compare, "vpbroadcastq zmm1, rax; vpcmpeqq k1, zmm1, zmm2; vpbroadcastq zmm1{k1}, [r8]") \
    X(mask_gather, "kmovb k1, eax; vpgatherqq zmm1{k1}, [r8 + zmm0]") \
    X(mask_vpmaskmov, "vmovq xmm1, rax; vpmaskmovq ymm1, ymm1, [r8]") \
    X(variable_dividend, "xor edx, edx; mov ecx, 7; div rcx") \
    X(variable_divisor, "lea rcx, [rax + rax + 1]; xor edx, edx; mov eax, 7; div rcx") \
    X(variable_root, "vpbroadcastq zmm1, rax; vsqrtpd zmm1, zmm1") \
    X(variable_pext_mask, "pext rcx, r8, rax") \
    X(variable_compress, "kmovb k1, eax; vpcompressq zmm1{k1}{z}, zmm2") \
    X(MXCSR_vpmuludq, "vmovq xmm1, rax; vpmuludq ymm1, ymm1, ymm2") \
    X(MXCSR_ifma, "vpbroadcastq zmm1, rax; vpmadd52luq zmm2, zmm1, zmm2") \
    X(MXCSR_fma, "movzx eax, al; vmovq xmm1, rax; vfmadd231pd ymm1, ymm0, ymm0") \
    X(MXCSR_restored_early, "vpbroadcastq zmm1, rax; FRAME; BACK; vpmullq zmm1, zmm1, zmm2") \
    X(MXCSR_masked, "kmovb k1, eax; vmulpd zmm1{k1}, zmm0, zmm0") \
    X(MXCSR_loaded, "vstmxcsr [rsp + 64]; and eax, 0x3f; or eax, 0x1f80; mov [rsp], eax; vldmxcsr [rsp]; BACK") \
    X(unknown_rdtsc, "rdtsc") \
    X(unknown_bit_string, "movzx eax, al; bt [r8], rax") \
    X(unknown_cmps, "mov rsi, rdx; mov rdi, r8; mov ecx, 8; repe cmpsb") \
    X(unknown_cmpsd_string, "mov rsi, rdx; mov rdi, r8; cmpsd") \
    X(variable_cmpsd, "vmovq xmm1, rax; cmpunordsd xmm1, xmm2") \
    X(unknown_pushf, "test al, 1; pushfq; pop rcx") \
    X(stored_in_global, "mov [r8 + 512], rax") \
    X(branch_vmaskmov_keeps, "and eax, 1; mov [rsp], rax; vmaskmovpd [rsp], xmm0, xmm2; mov rcx, [rsp]; RCX_BR") \
    X(branch_vpmaskmov_keeps, "and eax, 1; mov [rsp], rax; vpmaskmovq [rsp], ymm0, ymm2; mov rcx, [rsp]; RCX_BR") \
    X(branch_shld_imm0, "and eax, 1; test eax, eax; mov edx, 5; shld rdx, r8, 0; Z_BR") \
    X(branch_bt_keeps_zf, "and eax, 1; test eax, eax; mov ecx, 5; bt ecx, 1; Z_BR") \
    X(branch_cqo, "and eax, 1; shl rax, 63; cqo; mov rcx, rdx; RCX_BR") \
    X(branch_movs_overlap, "and eax, 1; mov [rsp], al; mov rsi, rsp; lea rdi, [rsp+1]; mov ecx, 20; rep movsb; movzx ecx, byte ptr [rsp+20]; RCX_BR") \
    X(branch_vpxor_secret_mask, "and eax, 1; kmovb k1, eax; vmovdqa64 zmm1, zmm2; vpxorq zmm1{k1}, zmm1, zmm1; LOW_BR") \
    X(branch_valignq, "and eax, 1; vmovq xmm3, rax; valignq zmm1, zmm3, zmm2, 1; vextracti64x2 xmm1, zmm1, 3; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(branch_multishift, "and eax, 1; vmovq xmm3, rax; vpmultishiftqb xmm1, xmm3, xmm2; LOW_BR") \
    X(branch_kunpck, "and eax, 1; kmovb k1, eax; kunpckbw k3, k1, k2; kshiftrw k3, k3, 8; kortestb k3, k3; Z_BR") \
    X(branch_vpmovq2m, "and eax, 1; shl rax, 63; vmovq xmm1, rax; vpmovq2m k1, xmm1; kortestb k1, k1; Z_BR") \
    X(branch_movlpd, "and eax, 1; vpinsrq xmm1, xmm0, rax, 1; movlpd xmm1, [r8]; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(branch_mul16_keeps, "and eax, 1; shl eax, 16; mov edx, eax; mov eax, 1; mov ecx, 1; mul cx; mov ecx, edx; RCX_BR") \
    X(address_leave, "and eax, 1; push rbp; mov rdx, rsp; lea rbp, [rsp+8*rax]; leave; mov rsp, rdx; pop rbp") \
    X(address_call_rsp, "and eax, 1; mov rdx, rsp; lea rsp, [rsp+8*rax]; call 1f; 1: mov rsp, rdx") \
    X(mask_extract_store, "and eax, 1; kmovb k1, eax; vextracti64x4 [rsp]{k1}, zmm2, 1") \
    X(mask_compare_memory, "and eax, 1; kmovb k1, eax; vpcmpeqq k3{k1}, zmm2, [r8]") \
    X(unknown_push16, "push ax; lea rsp, [rsp + 2]") \
    X(unknown_stos_addr32, "xor ecx, ecx; .byte 0x67; rep stosb") \
    X(unknown_movs_fs, "xor ecx, ecx; .byte 0x64; rep movsq") \
    X(unusual_subnormal, "movzx eax, al; or eax, 1; vmovq xmm1, rax; FRAME; vfmadd231pd ymm1, ymm0, ymm0; BACK") \
    X(unusual_underflow, "movzx eax, al; bts rax, 53; vmovq xmm1, rax; FRAME; vmulpd xmm1, xmm1, xmm1; BACK") \
    X(clean_masked_subnormal, "movzx eax, al; vmovq xmm1, rax; FRAME; vaddpd zmm1{k2}{z}, zmm1, zmm0; BACK") \
    X(branch_vpmaskmov_stores, "and eax, 1; vpinsrq xmm1, xmm0, rax, 1; vpcmpeqd xmm3, xmm3, xmm3; vpmaskmovq [rsp], ymm3, ymm1; mov rcx, [rsp + 8]; RCX_BR") \
    X(branch_vpmaskmov_loads, "and eax, 1; mov [rsp], rax; vpcmpeqd xmm3, xmm3, xmm3; vpmaskmovq ymm1, ymm3, [rsp]; LOW_BR") \
    X(clean_vpmaskmov_other_word, "mov [rsp + 16], rax; vpcmpeqd xmm3, xmm3, xmm3; vpmaskmovq [rsp], ymm3, ymm2; vpmaskmovq ymm1, ymm3, [rsp]; vptest ymm1, ymm1; Z_BR") \
    X(branch_vpmaskmov_second_word, "and eax, 1; mov [rsp + 8], rax; vpcmpeqd xmm3, xmm3, xmm3; vpmaskmovq ymm1, ymm3, [rsp]; vmovdqu [rsp + 32], xmm1; mov rcx, [rsp + 40]; RCX_BR") \
    X(branch_vpmaxsw_high_byte, "mov qword ptr [rsp], 0; mov [rsp + 1], al; vmovq xmm1, qword ptr [rsp]; vpmaxsw xmm1, xmm1, xmm2; vmovq qword ptr [rsp], xmm1; movzx ecx, byte ptr [rsp]; RCX_BR") \
    X(clean_vpmaxsw_other_word, "mov qword ptr [rsp], 0; mov [rsp + 1], al; vmovq xmm1, qword ptr [rsp]; vpmaxsw xmm1, xmm1, xmm2; vmovq qword ptr [rsp], xmm1; movzx ecx, byte ptr [rsp + 2]; RCX_BR") \
    X(branch_vpsignb_sign, "vmovq xmm1, rax; vpsignb xmm1, xmm2, xmm1; LOW_BR") \
    X(clean_vpsignb_other_byte, "movzx ecx, al; vmovd xmm1, ecx; vpsignb xmm1, xmm2, xmm1; vmovq qword ptr [rsp], xmm1; movzx ecx, byte ptr [rsp + 1]; RCX_BR") \
    X(branch_vpacksswb_upper_words, "mov qword ptr [rsp], 0; mov [rsp + 8], rax; vmovdqu xmm1, [rsp]; vpacksswb xmm1, xmm1, xmm2; LOW_BR") \
    X(clean_vpacksswb_other_half, "vmovdqu [rsp], ymm0; mov [rsp + 16], rax; vmovdqu ymm1, [rsp]; vpacksswb ymm1, ymm1, ymm2; LOW_BR") \
    X(branch_movsd_string, "mov rdi, rsp; mov rsi, rdx; mov ecx, 2; rep movsd; movzx ecx, byte ptr [rsp + 7]; RCX_BR") \
    X(clean_movsd_string_ends, "mov qword ptr [rsp], 0; mov rdi, rsp; mov rsi, rdx; mov ecx, 1; rep movsd; mov ecx, [rsp + 4]; RCX_BR") \
    X(clean_vpextrq_other_half, "vmovq xmm1, rax; vpinsrq xmm1, xmm1, r8, 1; vpextrq rcx, xmm1, 1; mov rcx, [rcx]") \
    X(clean_vpinsrq_overwrites, "vpbroadcastq xmm1, rax; vpinsrq xmm1, xmm1, r8, 1; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(clean_vpinsrq_other_half, "vpinsrq xmm1, xmm2, rax, 1; LOW_BR") \
    X(clean_vpextrb_other_byte, "vpinsrb xmm1, xmm2, eax, 5; vpextrb ecx, xmm1, 4; RCX_BR") \
    X(clean_fwait, "fwait; add rax, rax; fwait") \
    X(address_vpinsrq, "and eax, 8; add rax, r8; vpinsrq xmm1, xmm2, rax, 1; vpextrq rcx, xmm1, 1; mov rcx, [rcx]") \
    X(branch_vpinsrq_keeps, "vmovq xmm3, rax; vpinsrq xmm1, xmm3, r8, 1; LOW_BR") \
    X(branch_pinsrq_keeps, "vmovq xmm1, rax; pinsrq xmm1, r8, 1; LOW_BR") \
    X(branch_vpinsrd_index_wraps, "vpinsrd xmm1, xmm2, eax, 4; LOW_BR") \
    X(branch_vpextrw_high_byte, "movzx ecx, al; shl ecx, 8; vpinsrw xmm1, xmm2, ecx, 3; vpextrw ecx, xmm1, 3; RCX_BR") \
    X(branch_vpextrd_store, "vpinsrd xmm1, xmm2, eax, 2; vpextrd [rsp], xmm1, 2; mov ecx, [rsp]; RCX_BR") \
    X(branch_vpinsrq_load, "mov [rsp], rax; vpinsrq xmm1, xmm2, [rsp], 1; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(loaded_address, "mov [rsp], r8; mov rcx, [rsp]; mov rcx, [rcx]") \
    X(loaded_pop, "push r8; pop rcx; lea rdi, [rcx + 8]; vmovq xmm1, qword ptr [rdi]") \
    X(loaded_index, "mov qword ptr [rsp], 1; xor ecx, ecx; add rcx, [rsp]; prefetcht0 [r8 + 8 * rcx]") \
    X(loaded_jump, "mov qword ptr [rsp], 1; cmp qword ptr [rsp], 0; Z_BR") \
    X(loaded_carry, "mov qword ptr [rsp], 1; bt qword ptr [rsp], 0; mov ecx, 1; dec ecx; jc 1f; nop; 1:") \
    X(loaded_cmov, "mov qword ptr [rsp], 1; cmp qword ptr [rsp], 0; mov rcx, r8; cmovz rcx, r8; mov rcx, [rcx]") \
    X(loaded_low_byte, "mov [rsp], r8; mov rcx, [rsp]; mov cl, r8b; mov rcx, [rcx]") \
    X(loaded_count, "mov qword ptr [rsp], 1; mov rcx, [rsp]; mov rdi, rsp; rep stosq") \
    X(loaded_saved, "push rbx; pop rbx") \
    X(loaded_stack, "mov [rsp], rsp; mov rsp, [rsp]; push r8; add rsp, 8") \
    X(loaded_target, "lea rcx, [rip + 1f]; mov [rsp], rcx; jmp [rsp]; 1:") \
    X(loaded_shift_by_zero, "cmp qword ptr [r8], 0; mov ecx, 0; shl rdx, cl; Z_BR") \
    X(unloaded_shift, "cmp qword ptr [r8], 0; shr rdx, 8; Z_BR") \
    X(unloaded_vptest, "vptest xmm2, [rsp + 8]; Z_BR") \
    X(unloaded_same, "mov rcx, [r8]; cmp rcx, rcx; Z_BR") \
    X(unloaded_carrier, "mov [rsp], r8; vmovq xmm1, qword ptr [rsp]; vmovq rcx, xmm1; mov rcx, [rcx]") \
    X(unloaded_fence, "mov [rsp], r8; mov rcx, [rsp]; lfence; mov rcx, [rcx]") \
    X(unloaded_counter, "mov ecx, 3; 2: adc rax, [r8]; lea rcx, [rcx - 1]; jrcxz 1f; jmp 2b; 1:") \
    X(unloaded_other_flag, "mov ecx, 2; dec ecx; adcx rax, [r8]; Z_BR") \
    X(unloaded_cleared, "mov rcx, [r8]; xor ecx, ecx; mov rcx, [r8 + rcx]") \
    X(branch_movsd_keeps_upper, "vpbroadcastq xmm1, rax; movsd xmm1, xmm2; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(clean_movsd_load, "vpbroadcastq xmm1, rax; movsd xmm1, qword ptr [r8]; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(branch_movss_keeps_upper, "vpbroadcastq xmm1, rax; movss xmm1, xmm2; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(branch_vmovss_upper, "vpbroadcastq xmm3, rax; vmovss xmm1, xmm3, xmm2; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(clean_vmovss_load, "vpbroadcastq xmm1, rax; vmovss xmm1, dword ptr [r8]; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(branch_vpmovsxwq_sign, "mov dword ptr [rsp], 0; mov [rsp + 3], al; vpmovsxwq xmm1, dword ptr [rsp]; vmovdqu [rsp + 16], xmm1; movzx ecx, byte ptr [rsp + 31]; RCX_BR") \
    X(branch_movmskps, "vmovq xmm1, rax; movmskps ecx, xmm1; RCX_BR") \
    X(unusual_exact_subnormal, "mov rcx, 0x0020000000000001; vmovq xmm1, rcx; dec rcx; vmovq xmm3, rcx; FRAME; vsubpd xmm1, xmm1, xmm3; BACK") \
    X(unusual_infinity, "mov rcx, 0x7ff0000000000000; vmovq xmm3, rcx; FRAME; vreducepd xmm1, xmm3, 8; BACK") \
    X(unusual_addend, "mov rcx, 0x7ff8000000000000; vmovq xmm1, rcx; mov [rsp], rcx; FRAME; vfmadd231pd xmm1, xmm0, xmm0; BACK") \
    X(unusual_in_memory, "mov rcx, 0x7ff0000000000000; mov qword ptr [rsp], 0; mov [rsp + 8], rcx; FRAME; vreducepd xmm1, [rsp], 0x18; BACK") \
    X(unusual_to_zero, "mov rcx, 0x0020000000000000; vmovq xmm1, rcx; FRAME; vmulpd xmm1, xmm1, xmm1; BACK") \
    X(unusual_masked_on_lane7, "mov rcx, 0x7ff0000000000000; vpxorq zmm1, zmm1, zmm1; vpxorq zmm17, zmm17, zmm17; vmovdqu64 [rsp], zmm1; mov [rsp + 56], rcx; vmovdqu64 zmm3, [rsp]; FRAME; vreducepd zmm1{k2}, zmm3, 8; BACK") \
    X(unusual_second_source, "mov rcx, 0x7ff0000000000000; vmovq xmm3, rcx; mov rcx, 0x7ff8000000000000; vmovq xmm4, rcx; FRAME; vaddpd xmm1{k2}{z}, xmm0, xmm4; vpbroadcastq xmm3, xmm3; vreducepd xmm1{k2}{z}, xmm3, 8; BACK") \
    X(moved_input, "test dl, 15; jz 2f; test al, 1; Z_BR; 2:") \
    X(moved_output, "test sil, 15; jz 2f; test al, 1; Z_BR; 2:") \
    X(moved_stack, "lea rcx, [rsp + 144]; test cl, 63; jz 2f; test al, 1; Z_BR; 2:") \
    X(moved_mxcsr, "vstmxcsr [rsp]; cmp dword ptr [rsp], 0x1f80; je 2f; test al, 1; Z_BR; 2:") \
    X(stored_in_input, "mov [rdx], rax") \
    X(stored_in_caller_frame, "mov rcx, [rsp + 152]; mov [rsp + 152], rax; mov [rsp + 152], rcx") \
    X(output_constant, "vmovdqu [rsi], ymm2; vmovdqu [rsi + 32], xmm2") \
    X(branch_global, "mov [r8 + 512], rax; mov rcx, [r8 + 512]; RCX_BR") \
    X(branch_stored_at_secret_place, "and eax, 8; mov qword ptr [rsp], 0; mov qword ptr [rsp + 8], 0; mov [rsp + rax], r8; mov rcx, [rsp]; or rcx, [rsp + 8]; RCX_BR") \
    X(left_stack_word, "mov [rsp], rax") \
    X(left_registers_flags, "cmp al, 100; lea rsp, [rsp + 136]; vzeroupper; mov eax, 0; ret") \
    X(clean_first_use, "cmp qword ptr [r8 + 1016], 0; jne 1f; mov [r8 + 1008], rax; mov qword ptr [r8 + 1016], 1; 1:") \
    X(left_registers_r8, "mov r8, rax") \
    X(clean_public, "mov rdi, rdx; mov esi, 8; push rdx; push rdx; call ct_public@PLT; pop rdx; pop rdx; mov rcx, [rdx]; RCX_BR") \
    X(branch_beside_public, "mov rdi, rdx; mov esi, 7; push rdx; push rdx; call ct_public@PLT; pop rdx; pop rdx; mov rcx, [rdx]; RCX_BR") \
    X(address_public_length, "mov rdi, rdx; mov esi, eax; and esi, 7; call ct_public@PLT") \
    X(clean_public_stored, "mov [rsp], rax; mov rdi, rsp; mov esi, 8; call ct_public@PLT; and qword ptr [rsp], 1; mov rcx, [rsp]; RCX_BR") \
    X(clean_heap, "mov edi, 64; WITH malloc; mov [rax], rdx; mov rcx, [rax + 8]; RCX_BR; mov qword ptr [rax], 0; mov rdi, rax; call free@PLT") \
    X(branch_heap, "mov edi, 64; WITH malloc; mov [rax + 8], rdx; mov rcx, [rax + 8]; RCX_BR; mov rdi, rax; call free@PLT") \
    X(left_heap_freed, "mov edi, 64; WITH malloc; mov [rax], rdx; mov rdi, rax; call free@PLT") \
    X(branch_realloc, "mov edi, 64; WITH malloc; mov [rax + 56], rdx; mov rdi, rax; mov esi, 4096; call realloc@PLT; mov rcx, [rax + 56]; RCX_BR; mov rdi, rax; call free@PLT") \
    X(left_heap_used_again, "mov edi, 64; WITH malloc; mov [rax], rdx; mov rdi, rax; call free@PLT; mov edi, 64; call malloc@PLT; mov qword ptr [rax], 0; mov rdi, rax; call free@PLT") \
    X(left_heap_moved, "mov edi, 64; WITH malloc; mov [rax], rdx; mov rdi, rax; mov esi, 128; call realloc@PLT; mov qword ptr [rax], 0; mov rdi, rax; call free@PLT; mov edi, 64; call malloc@PLT; mov qword ptr [rax], 0; mov rdi, rax; call free@PLT") \
    X(branch_heap_used_again, "mov edi, 64; WITH malloc; mov [rax + 32], rdx; mov rdi, rax; call free@PLT; mov edi, 64; call malloc@PLT; mov rcx, [rax + 32]; RCX_BR; mov rdi, rax; call free@PLT") \
    X(clean_calloc, "mov edi, 64; WITH malloc; mov [rax + 32], rdx; mov rdi, rax; call free@PLT; mov edi, 8; mov esi, 8; call calloc@PLT; mov rcx, [rax + 32]; RCX_BR; mov rdi, rax; call free@PLT") \
    X(branch_in_memcmp, "mov rdi, rdx; mov rsi, r8; mov edx, 48; call memcmp@PLT") \
    X(address_malloc_size, "movzx edi, al; call malloc@PLT; mov rdi, rax; call free@PLT") \
    X(clean_cmov_not_taken, "xor ecx, ecx; mov edx, 1; test edx, edx; cmovz rcx, rax; RCX_BR") \
    X(branch_cmov_taken, "xor ecx, ecx; test ecx, ecx; cmovz rcx, rax; RCX_BR") \
    X(branch_cmov_keeps, "mov rcx, rax; mov edx, 1; test edx, edx; cmovz rcx, rdx; RCX_BR") \
    X(clean_bsf_overwrites, "mov rcx, rax; mov edx, 4; bsf rcx, rdx; RCX_BR") \
    X(branch_bsf_of_zero, "mov rcx, rax; xor edx, edx; bsf rcx, rdx; RCX_BR") \
    X(branch_bsf_upper_half, "mov rcx, -1; and eax, 1; bsf ecx, eax; vmovq xmm1, rcx; vpextrd ecx, xmm1, 1; RCX_BR") \
    X(branch_bsr_upper_half_kept, "vmovq xmm1, rax; xor ecx, ecx; vpinsrd xmm1, xmm1, ecx, 0; vmovq rcx, xmm1; mov dword ptr [rsp], 0; bsr ecx, dword ptr [rsp]; vmovq xmm1, rcx; vpextrd ecx, xmm1, 1; RCX_BR") \
    X(branch_cmpxchg_upper_half, "and eax, 1; xor ecx, ecx; bts rcx, 40; xor edx, edx; cmpxchg ecx, edx; vmovq xmm1, rcx; vpextrd ecx, xmm1, 1; RCX_BR") \
    X(branch_cmpxchg_upper_half_kept, "vmovq xmm1, rax; xor ecx, ecx; vpinsrd xmm1, xmm1, ecx, 0; vmovq rcx, xmm1; mov eax, 1; xor edx, edx; cmpxchg ecx, edx; vmovq xmm1, rcx; vpextrd ecx, xmm1, 1; RCX_BR") \
    X(branch_aes_key, "vpinsrq xmm3, xmm0, rax, 1; vaesenc xmm1, xmm2, xmm3; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(branch_aes_state, "vpinsrq xmm1, xmm0, rax, 1; aesenc xmm1, xmm2; LOW_BR") \
    X(clean_vaes_other_lane, "vmovq xmm3, rax; vinserti128 ymm3, ymm2, xmm3, 1; vaesenc ymm1, ymm3, ymm2; LOW_BR") \
    X(branch_clmul, "vpinsrq xmm3, xmm0, rax, 1; vpclmulqdq xmm1, xmm3, xmm2, 1; LOW_BR") \
    X(branch_sha_words, "vmovdqa xmm1, xmm2; vmovq xmm0, rax; sha256rnds2 xmm1, xmm2; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(branch_gf_matrix, "vmovq xmm3, rax; vgf2p8affineqb xmm1, xmm2, xmm3, 0; LOW_BR") \
    X(clean_gf_other_byte, "vpinsrb xmm3, xmm0, eax, 8; vgf2p8mulb xmm1, xmm3, xmm2; LOW_BR") \
    X(MXCSR_vpmulhw, "vmovq xmm1, rax; vpmulhw ymm1, ymm1, ymm2") \
    X(MXCSR_vpmaddwd, "vmovq xmm1, rax; vpmaddwd ymm1, ymm1, ymm2") \
    X(variable_scalar_double, "cvtsi2sd xmm1, rax") \
    X(branch_cvtsi2sd_keeps_upper, "vpinsrq xmm1, xmm0, rax, 1; cvtsi2sd xmm1, r8; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(branch_roundsd_keeps_upper, "vpinsrq xmm1, xmm0, rax, 1; roundsd xmm1, xmm0, 0; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(branch_cvtss2sd_keeps_upper, "vpinsrq xmm1, xmm0, rax, 1; cvtss2sd xmm1, xmm0; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(branch_rare_vpshufb_index, "RARE; mov ecx, 0x100; vmovq xmm4, rcx; vpshufb xmm1, xmm4, xmm3; LOW_BR") \
    X(branch_rare_pshufb_index, "RARE; mov ecx, 0x100; vmovq xmm1, rcx; pshufb xmm1, xmm3; LOW_BR") \
    X(branch_rare_vpermi2q_index, "RARE; vpinsrq xmm4, xmm0, r8, 1; vpermi2q ymm3, ymm4, ymm0; vmovdqa xmm1, xmm3; LOW_BR") \
    X(branch_rare_vpermq_index, "RARE; vpinsrq xmm4, xmm0, r8, 1; vpermq zmm1, zmm3, zmm4; LOW_BR") \
    X(branch_rare_blend, "RARE; vpblendvb xmm1, xmm3, xmm0, xmm3; LOW_BR") \
    X(branch_vpermq_from_upper_half, "and eax, 7; vmovdqu64 [rsp], zmm2; mov qword ptr [rsp], 7; mov [rsp + 56], rax; vmovdqu64 zmm3, [rsp]; vpermq zmm1, zmm3, zmm3; LOW_BR") \
    X(branch_vpaddq_carry, "vmovd xmm1, eax; vpaddq xmm1, xmm1, xmm1; vpextrd ecx, xmm1, 1; RCX_BR") \
    X(branch_vpsllq_upwards, "vmovd xmm1, eax; vpsllq xmm1, xmm1, 32; vpextrd ecx, xmm1, 1; RCX_BR") \
    X(branch_bsf_of_zero_in_memory, "mov rcx, rax; mov qword ptr [rsp], 0; bsf rcx, [rsp]; RCX_BR") \
    X(branch_unpacked, "vpinsrq xmm3, xmm0, rax, 1; vpunpckhqdq xmm1, xmm3, xmm2; LOW_BR") \
    X(clean_unpacked, "vpinsrq xmm3, xmm0, rax, 1; vpunpckhqdq xmm1, xmm2, xmm3; LOW_BR") \
    X(branch_halves, "vmovq xmm3, rax; vinserti128 ymm3, ymm2, xmm3, 1; vperm2i128 ymm1, ymm3, ymm2, 0x21; LOW_BR") \
    X(clean_halves, "vpbroadcastq ymm3, rax; vperm2i128 ymm1, ymm2, ymm3, 0x21; LOW_BR") \
    X(branch_vpand_ones, "vmovq xmm3, rax; vpcmpeqd xmm4, xmm4, xmm4; vpand xmm1, xmm4, xmm3; LOW_BR") \
    X(clean_vpand_zeros, "vmovq xmm3, rax; vpand xmm1, xmm3, xmm0; LOW_BR") \
    X(branch_vpand_both, "vmovq xmm3, rax; vpcmpeqd xmm4, xmm4, xmm4; vpxor xmm4, xmm4, xmm3; vpslld xmm4, xmm4, 1; vpand xmm1, xmm4, xmm3; LOW_BR") \
    X(branch_two_tables, "vpbroadcastq ymm3, rax; vpcmpeqd ymm1, ymm1, ymm1; vpermi2q ymm1, ymm2, ymm3; LOW_BR") \
    X(clean_two_tables, "vpbroadcastq ymm3, rax; vpcmpeqd ymm1, ymm1, ymm1; vpermi2q ymm1, ymm3, ymm2; LOW_BR") \
    X(branch_extract_store, "vmovq xmm3, rax; vinserti128 ymm3, ymm2, xmm3, 1; vextracti128 [rsp], ymm3, 1; mov rcx, [rsp]; RCX_BR") \
    X(branch_move_from_memory, "mov [rsp + 8], rax; vpshufd xmm1, [rsp], 0x4e; LOW_BR") \
    X(branch_move_from_register, "vpbroadcastq zmm1, rax; valignq zmm1, zmm1, zmm2, 7; vpextrq rcx, xmm1, 1; RCX_BR") \
    X(branch_pshufb_index, "vmovdqa xmm1, xmm2; vmovq xmm3, rax; pshufb xmm1, xmm3; LOW_BR") \
    X(branch_adcx_past_adox, "xor ecx, ecx; adcx rax, rax; adox rcx, rcx; jc 1f; nop; 1:") \
    X(branch_carry_past_jump, "add rax, rax; mov ecx, 1; dec ecx; lea rcx, [rip + 2f]; jmp rcx; 2: jc 1f; nop; 1:")
ALL(LEAK)

/* What prepare marks is secret, and nothing else: here the second word. */
static void second(const struct ct_op *o, uint8_t *work, uint8_t *secret, const uint8_t *in) {
    for (size_t i = 0; i < o->work_len; i++) work[i] = in[i], secret[i] = i >= 8;
}
LEAK(second_word, "mov rcx, [rdx + 8]; RCX_BR")
LEAK(first_word, "mov rcx, rax; RCX_BR")
LEAK(in_a_case, "cmp byte ptr [rdx], 0; je 1f; mov rcx, [rdx + 8]; mov [rsp], rcx; xor ecx, ecx; 1:")
#define OP(name, text) {"-", #name, "Key:48", 48, 0, 0, NULL, name, NULL, 0},
static const struct ct_op ops[] = {
    ALL(OP)
    {"-", "branch_prepared", "Key:48", 48, 0, 48, second, second_word, NULL, 0},
    {"-", "left_stack_case", "Case:a|b,Key:47", 48, 0, 48, second, in_a_case, NULL, 0},
    {"-", "clean_prepared", "Key:48", 48, 0, 48, second, first_word, NULL, 0},
    {"-", "branch_second_input", "word:8,Key:40", 48, 0, 0, NULL, second_word, NULL, 0},
    {"-", "clean_first_input", "word:8,Key:40", 48, 0, 0, NULL, first_word, NULL, 0},
};
static const struct ct_lib lib = {CT_ABI, "leak", sizeof ops / sizeof *ops, ops};
const struct ct_lib *ct_open(const char *arg) { return (void)arg, &lib; }
