.intel_syntax noprefix
sum:
  movzx eax, byte ptr [r15 + 4*r14 + 80]  # load
  {load} xor r8d, r8d
  paddd xmm1, xmm2
  sete dl
  lea rdi, [rdi - 1]
  jb .Ldone
.Ldone:
  ret
table:
  .4byte 1, 0x200
