    .section .text.start,"ax"
    .globl _start
_start:
    move.w #0x2700,%sr
    move.b 0xa10001,%d0
    andi.b #15,%d0
    beq.s 1f
    move.l #0x53454741,0xa14000
1:
    move.w #0x100,0xa11100
    move.w #0x100,0xa11200
    jsr main
2:
    bra.s 2b
