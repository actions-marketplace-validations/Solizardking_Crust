/* out = x (2x + 1) mod 2^64, at offset 0; at offset 64 the same, with a shortcut for x = 0. */
#ifdef __x86_64__
        mov (%rsi),%rax
1:      lea 1(%rax,%rax),%rdx
        imul %rdx,%rax
2:      mov %rax,(%rdi)
        xor %eax,%eax
        xor %edx,%edx
        ret
        .org 64
        mov (%rsi),%rax
        test %rax,%rax
        jz 2b
        jmp 1b
#else
        ldr x2,[x1]
1:      add x3,x2,x2
        madd x2,x2,x3,x2
2:      str x2,[x0]
        mov x0,0
        mov x2,0
        mov x3,0
        ret
        .org 64
        ldr x2,[x1]
        cbz x2,2b
        b 1b
#endif
