/* Each function returns 0.  Its name begins with the report that a call through a pointer has to get. */
.macro f name, text:vararg
	.globl \name
	.type \name, %function
\name:	\text
.endm
	.text
#ifdef __x86_64__
zero:	xor %eax, %eax; ret
	f ok_call, endbr64; call zero; ret
	f ok_notrack, endbr64; lea zero(%rip), %rax; notrack jmp *%rax
	f ok_pointer, endbr64; lea ok_call(%rip), %rax; call *%rax; ret
	f ok_here, endbr64; call 1f; 1: pop %rax; jmp zero
	f ok_memory, endbr64; lea ok_call(%rip), %rax; push %rax; push %rax; lea -64(%rsp), %r13; mov $9, %r9d; call *(%rsp); call *-8(%r13,%r9,8); call *64(%r13); pop %rcx; pop %rcx; ret
	f nopad_entry, jmp zero
	f nopad_call, endbr64; lea zero(%rip), %r8; call *%r8; ret
	f nopad_jump, endbr64; lea zero(%rip), %rax; jmp *%rax
	f unpaired_push, endbr64; lea zero(%rip), %rax; push %rax; ret
	f unpaired_far, endbr64; mov %cs, %eax; push %rax; lea zero(%rip), %rax; push %rax; lretq
	f unpaired_unwind, endbr64; call 1f; ud2; 1: pop %rax; jmp zero
	f unpaired_after, endbr64; call 1f; ud2; 1: call getpid@PLT; pop %rax; jmp zero
	f status_trap, endbr64; ud2
#else
zero:	mov x0, 0; ret
jump:	hint 36; b zero
	f ok_call, hint 34; mov x9, x30; bl zero; ret x9
	f ok_signed, hint 25; mov x9, x30; bl zero; mov x30, x9; hint 29; ret
	f ok_veneer, hint 34; adr x16, ok_call; br x16
	f ok_jump, hint 38; adr x9, jump; br x9
	f nopad_entry, b zero
	f nopad_call, hint 34; mov x9, x30; adr x8, jump; blr x8; ret x9
	f nopad_jump, hint 34; adr x9, ok_call; br x9
	f nopad_veneer, hint 34; adr x17, zero; br x17
	f unpaired_set, hint 34; mov x9, x30; adr x30, 1f; ret; 1: mov x30, x9; b zero
	f unpaired_unwind, hint 34; mov x9, x30; bl 1f; brk 0; 1: mov x30, x9; b zero
	f unpaired_after, hint 34; str x30, [sp, -16]!; bl 1f; brk 0; 1: bl getpid; ldr x30, [sp], 16; b zero
	f status_trap, hint 34; udf 0
	f signed_other, hint 34; mov x9, x30; hint 25; adr x30, 1f; hint 29; ret; 1: mov x30, x9; b zero
#endif
	.section .note.GNU-stack, "", %progbits
