    .section .text.interrupt,"ax"
    .globl portrait_hblank_isr,portrait_irq_first,portrait_irq_idle
    .globl portrait_irq_1,portrait_irq_2,portrait_irq_4
portrait_hblank_isr:
    move.l %a0,-(%sp)
    movea.l portrait_irq_handler,%a0
    jmp (%a0)
portrait_irq_first:
    btst #3,0xc00005
    bne.w portrait_irq_return
    /* The initial 14-line reload then 16-line period interrupts early enough
       to load the complete write burst before its target scanline. */
    move.w #0x8a0f,0xc00004
    move.l portrait_irq_active,portrait_irq_handler
    bra.w portrait_irq_return
portrait_irq_idle:
    bra.w portrait_irq_return
    .macro write_irq name,number,stride
\name:
    movem.l %d0-%d7/%a1-%a3,-(%sp)
    movea.l portrait_irq_cursor,%a0
    lea 0xc00000,%a1
    lea 4(%a1),%a2
    lea 8(%a1),%a3
#ifdef H40_MENU_FRONTEND
    .if \number==4
      move.w 14(%a0),%d6
    .else
      move.w (%a0),%d6
    .endif
#else
    move.w (%a0),%d6
#endif
    andi.w #0xff00,%d6
    ori.w #0xa5,%d6
    move.w #0x8f02,(%a2)
    move.l 2(%a0),(%a2)
    .if \number==1
      move.w 6(%a0),%d0
    .else
      .if \number==2
        move.l 6(%a0),%d0
      .else
        move.w 6(%a0),%d2
        move.w 8(%a0),%d3
        move.l 10(%a0),%d1
      .endif
    .endif
    .if \number==4
      subi.w #0x0100,%d6
4:
      cmp.w (%a3),%d6
      bhi.s 4b
      move.w (%a3),20(%a0)
      move.w %d2,(%a1)
      move.w (%a3),22(%a0)
      addi.w #0x0100,%d6
    .endif
1:
    /* The first 128 master clocks after V advances still contain active
       pixels. Poll the target H/V word before the preloaded burst; instruction
       and FIFO latency place the bus writes in the following blanking slots. */
    cmp.w (%a3),%d6
    bhi.s 1b
    move.w (%a3),%d7
    .if \number==1
      move.w %d0,(%a1)
    .else
      .if \number==2
        move.l %d0,(%a1)
      .else
        move.w %d3,(%a1)
        move.l %d1,(%a1)
      .endif
    .endif
    move.w (%a3),\stride-2(%a0)
    move.w %d7,(%a0)
    move.w #0x8f02,(%a2)
    lea \stride(%a0),%a0
    move.l %a0,portrait_irq_cursor
    subq.w #1,portrait_irq_remaining
    bne.s 2f
    move.w #0x8004,(%a2)
2:
    movem.l (%sp)+,%d0-%d7/%a1-%a3
    bra.w portrait_irq_return
    .endm
    write_irq portrait_irq_1,1,10
    write_irq portrait_irq_2,2,16
    write_irq portrait_irq_4,4,28
portrait_irq_return:
    movea.l (%sp)+,%a0
    rte
