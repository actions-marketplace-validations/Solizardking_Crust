.syntax unified
half:
lsrs r0, r1, #1 @ by 2
ldr.w r2, [r1, #4]
bne half
