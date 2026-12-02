/* Scanline zero owns the bounded mouse/cursor pass. Reload 95 followed by
   the pending top interrupt restores four-line portrait IRQ spacing.
   Preload from line 96, allowing for a pending top interrupt shifting the
   first four-line tick. Four-colour bursts retain their reserved preceding-line write and fixed
   cursor slots 1..3. Other engine contexts never enter this menu handler. */
.text
/* Replay shares the early-active mouse pass with the menus. */
replay_hblank:
    cmpi.w #2,0xff00c4
    bne.s intro_hblank
    movem.l %d0-%d1/%a0-%a1,-(%sp)
    jsr replay_play_input_irq
    movem.l (%sp)+,%d0-%d1/%a0-%a1
    rte
intro_hblank:
    cmpi.w #5,0xff00c4
    bne.s 1f
    /* Ignore a pending interrupt from the previous reload. A switch
       outside active lines would scroll the credits text above the split. */
    cmpi.b #174,0xc00008
    blo.s 1f
    cmpi.b #224,0xc00008
    bhs.s 1f
    /* Credits switch only the HScroll table. Its Plane A word is zero. */
    move.w #0x8d3d,0xc00004
    move.w #0x8004,0xc00004
1:  rte

.globl menu_hblank_isr
.type menu_hblank_isr,@function
menu_hblank_isr:
    cmpi.w #1,0xff00c4
    bne.s replay_hblank
    cmpi.w #6,0xff0140
    beq.w menu_results_hblank_isr
menu_regular_hblank:
    /* The C mouse handler preserves the ABI's callee-saved registers. Save
       only its four caller-saved registers here, keeping diagonal motion
       inside the line-six cursor deadline. Palette-only saves follow below. */
    movem.l %d0-%d1/%a0-%a1,-(%sp)
    cmpi.w #1,0xff00c4
    bne.w 4f
    btst #3,0xc00005
    bne.w 4f
    tst.w menu_mouse_irq_due
    beq.s 5f
    move.w 0xc00008,%d0
    cmpi.w #0x0200,%d0
    bhs.w 4f
    clr.w menu_mouse_irq_due
    move.w #0x8a5f,0xc00004
    tst.w menu_irq_remaining
    bne.s 6f
    move.w #0x8004,0xc00004
6:  jsr menu_mouse_top
    bra.w 4f
5:  tst.w menu_irq_remaining
    beq.w 3f
    move.w 0xc00008,%d0
    cmpi.w #0x7100,%d0
    bhs.w 4f
    move.w #0x8a03,0xc00004
    cmpi.w #0x6000,%d0
    blo.w 4f
    movem.l %d2-%d3/%d6-%d7/%a2-%a3,-(%sp)
    movea.l menu_irq_cursor,%a0
    lea 0xc00000,%a1
    lea 4(%a1),%a2
    lea 8(%a1),%a3
    move.w 14(%a0),%d6
    andi.w #0xff00,%d6
    ori.w #0xa0,%d6
    move.w #0x8f02,(%a2)
    move.l 2(%a0),(%a2)
    move.w 6(%a0),%d2
    move.w 8(%a0),%d3
    move.l 10(%a0),%d1
    subi.w #0x0100,%d6
1:  cmp.w (%a3),%d6
    bhi.s 1b
    move.w (%a3),20(%a0)
    move.w %d2,(%a1)
    move.w (%a3),22(%a0)
    addi.w #0x0100,%d6
2:  cmp.w (%a3),%d6
    bhi.s 2b
    move.w (%a3),%d7
    move.w %d3,(%a1)
    move.l %d1,(%a1)
    move.w (%a3),26(%a0)
    move.w %d7,(%a0)
    lea 28(%a0),%a0
    move.l %a0,menu_irq_cursor
    subq.w #1,menu_irq_remaining
    movem.l (%sp)+,%d2-%d3/%d6-%d7/%a2-%a3
    bne.s 4f
3:  move.w #0x8004,0xc00004
4:  movem.l (%sp)+,%d0-%d1/%a0-%a1
    rte

.size menu_hblank_isr,.-menu_hblank_isr
