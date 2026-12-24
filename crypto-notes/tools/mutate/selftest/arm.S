add3:
  ldr x2, [x0, #8]
  adds x2, x2, x1
  sub v0.8h, v1.8h, v2.8h
  csel x0, x2, x1, eq
  movi v0.16b, #0
eor x1, x1, x2
1: lsr x1, x1, #3
  ret
