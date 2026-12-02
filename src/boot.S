    .section .text.boot,"ax"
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
    lea __data_load,%a0
    lea __data_start,%a1
    lea __data_end,%a2
2:
    cmpa.l %a2,%a1
    bcc.s 3f
    move.b (%a0)+,(%a1)+
    bra.s 2b
3:
    lea __bss_start,%a1
    lea __bss_end,%a2
4:
    cmpa.l %a2,%a1
    bcc.s 5f
    clr.b (%a1)+
    bra.s 4b
5:
    jsr main
6:
    bra.s 6b
    .section .text.interrupt,"ax"
    .globl vblank_isr
vblank_isr:
    movem.l %d0-%d7/%a0-%a6,-(%sp)
    jsr video_vblank
    movem.l (%sp)+,%d0-%d7/%a0-%a6
    rte
