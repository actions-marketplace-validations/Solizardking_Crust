add3:
  movq 8(%rdi), %rax
  addq %rsi, %rax
  vpsubw %ymm1, %ymm2, %ymm3  // difference
  jne .Ldone
.Ldone:
  vzeroall
  ret
table:
  .long 1, 0x200
