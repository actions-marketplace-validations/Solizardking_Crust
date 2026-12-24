/* forms.c: the forms that step.h interprets or moves, on values that take each branch both ways, and the C library's string functions. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/random.h>
__attribute__((noinline)) void ct_begin(void) { __asm__ volatile(".fill 8, 1, 0x90"); }
__attribute__((noinline)) void ct_end(void) { __asm__ volatile("nop"); }
uint8_t buffer[1024];
uint64_t forms(uint64_t a, uint64_t b, uint8_t *buffer);
__asm__(".data\n.p2align 6\nword: .quad 5, 6, 7, 8, 9, 10, 11, 12\nplace: .quad one\n.text\none: inc %rax\n ret\n"
        "forms: xor %eax, %eax\n"
        ".irp c,o,no,b,ae,e,ne,be,a,s,ns,p,np,l,ge,le,g\n cmp %rsi, %rdi\n j\\c 1f\n lea 1(%rax,%rax,2), %rax\n1: cmp %sil, %dil\n {disp32} j\\c 2f\n inc %rax\n2: adc %rdi, %rax\n .endr\n"
        " call one\n lea one(%rip), %r9\n call *%r9\n call *place(%rip)\n push %r9\n call *(%rsp)\n lea 3f(%rip), %r9\n mov %r9, (%rsp)\n jmp *(%rsp)\n3: lea 4f(%rip), %r9\n jmp *%r9\n4: pop %r9\n"
        " add word+8(%rip), %rax\n addl $3, word(%rip)\n cmpb $1, word+1(%rip)\n setb %cl\n add %fs:0, %rcx\n movzbl %dil, %ecx\n and $7, %ecx\n"
        " mov %al, 3(%rdx,%rcx,8)\n add %ax, -2(%rdx)\n xchg %eax, 4(%rdx)\n movbe 9(%rdx), %r8\n cmovc 16(%rdx), %r8\n pushq 8(%rdx)\n popq %r10\n add %r10, %rax\n"
        " vmovdqu (%rdx), %ymm1\n vpbroadcastd 4(%rdx), %ymm2\n vpaddd 32(%rdx), %ymm1, %ymm1\n vextracti128 $1, %ymm1, 5(%rdx)\n vpinsrw $2, 7(%rdx), %xmm2, %xmm2\n vmovq %xmm2, 64(%rdx)\n"
        " vmovdqu64 word(%rip), %zmm17\n vpaddq 64(%rdx){1to8}, %zmm17, %zmm18\n kmovq %rdi, %k3\n vpternlogd $0x55, 128(%rdx), %zmm19, %zmm19\n vmovdqu8 %zmm19, 128(%rdx){%k3}\n vmovdqu64 %zmm18, 192(%rdx)\n vpcmpuq $1, 64(%rdx), %zmm17, %k2\n"
        " stmxcsr 8(%rdx)\n ldmxcsr 8(%rdx)\n prefetcht0 (%rdx)\n mov %rdx, %rsi\n lea 256(%rdx), %rdi\n rep movsq\n mov $3, %ecx\n rep stosb\n movsb\n vzeroupper\n ret\n");
/* An argument makes the program store to its code: b before the first address, s while it is stepped, p on protected pages; r has the kernel write there. */
static void change(void) {
    volatile uint8_t *at = (uint8_t *)(uintptr_t)abort;
    *at ^= 1;
}
int main(int argc, char **argv) {
    int how = argc > 1 ? *argv[1] : 0;
    if (how && how != 'p' && mprotect((void *)((uintptr_t)abort & -4096), 4096, 7)) return 1;
    if (how == 'b' || how == 'p') change();
    static const uint64_t v[] = {0, 1, 0x7f, 0x80, 0xff, 0x7fffffffffffffff, 0x8000000000000000, -1, 0x123456789abcdef3};
    uint64_t sum = 0;
    ct_begin();
    if (how == 's') change();
    if (how == 'r' && getrandom((void *)(uintptr_t)abort, 8, 0) != 8) return 1;
    for (int i = 0; i < 81; i++) {
        sum += forms(v[i / 9], v[i % 9], buffer + 64);
        uint8_t *volatile p = malloc(40 + 37 * i);
        memset(p, i, 40 + 37 * i), memcpy(p, buffer, 11 * i), memmove(p + 1, p, 30 + i), sum += memcmp(p, buffer, i) + strlen((char *)buffer + 70), free(p);
    }
    ct_end();
    printf("%lx\n", sum);
}
