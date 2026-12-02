/* Shared early-active menu cursor reader. Same nine nibbles, sign/overflow and 128-read
   shared budget as mouse.c; registers remove per-nibble call/stack overhead.
   The same IRQ publishes four cursor SAT words before sprite row 8 is parsed. */
.text
.globl menu_mouse_poll_cursor
.type menu_mouse_poll_cursor,@function
menu_mouse_poll_cursor:
    movem.l %d2-%d5/%a2-%a3,-(%sp)
    suba.w #10,%sp
    movea.l 38(%sp),%a1
    movea.l 42(%sp),%a3
    lea 0xa10005,%a0
    movea.l %sp,%a2
    clr.l (%a1)
    clr.l 4(%a1)
    clr.w 8(%a1)
    move.b #0x60,6(%a0)
    move.b #0x60,(%a0)
    nop
    nop
    nop
    nop
    move.b (%a0),%d0
    andi.b #15,%d0
    bne.w 9f
    move.w #127,%d3
    .macro READ_NIBBLE phase,ack
    tst.w %d3
    bmi.w 9f
    move.b #\phase,(%a0)
    nop
    nop
    nop
    nop
1:  move.b (%a0),%d0
    btst #4,%d0
    \ack 2f
    dbra %d3,1b
    bra.w 9f
2:  subq.w #1,%d3
    andi.b #15,%d0
    move.b %d0,(%a2)+
    .endm
    READ_NIBBLE 0x20,bne.s
    cmpi.b #11,(%sp)
    bne.w 9f
    READ_NIBBLE 0x00,beq.s
    READ_NIBBLE 0x20,bne.s
    READ_NIBBLE 0x00,beq.s
    READ_NIBBLE 0x20,bne.s
    READ_NIBBLE 0x00,beq.s
    READ_NIBBLE 0x20,bne.s
    READ_NIBBLE 0x00,beq.s
    READ_NIBBLE 0x20,bne.s
    move.b 3(%sp),%d5
    moveq #0,%d0
    move.b 5(%sp),%d0
    lsl.w #4,%d0
    or.b 6(%sp),%d0
    btst #2,%d5
    bne.s 3f
    btst #0,%d5
    beq.s 4f
    subi.w #256,%d0
    bra.s 4f
3:  move.w #255,%d0
    btst #0,%d5
    beq.s 4f
    neg.w %d0
4:  move.w %d0,(%a1)
    moveq #0,%d0
    move.b 7(%sp),%d0
    lsl.w #4,%d0
    or.b 8(%sp),%d0
    btst #3,%d5
    bne.s 5f
    btst #1,%d5
    beq.s 6f
    subi.w #256,%d0
    bra.s 6f
5:  move.w #255,%d0
    btst #1,%d5
    beq.s 6f
    neg.w %d0
6:  neg.w %d0
    move.w %d0,2(%a1)
    moveq #0,%d0
    move.b 4(%sp),%d0
    andi.w #15,%d0
    move.w %d0,4(%a1)
    move.w #1,6(%a1)
    lsr.b #2,%d5
    andi.w #3,%d5
    move.w %d5,8(%a1)
    /* A packet-only caller can omit the cursor and motion filter. */
    tst.l 46(%sp)
    bne.s fast_motion
    move.b #0x60,(%a0)
    bra.w fast_return
fast_motion:
    /* UiInput motion residuals follow click_y (offsets 30,32). The same
       one-count spatial hysteresis as ui_input_filter_motion, in registers
       to preserve the scanline-six cursor deadline. */
    .macro FILTER_AXIS packet,residual
    move.w \packet(%a1),%d0
    add.w \residual(%a3),%d0
    beq.s 1f
    bmi.s 2f
    move.w #1,\residual(%a3)
    subq.w #1,%d0
    bra.s 3f
2:  move.w #-1,\residual(%a3)
    addq.w #1,%d0
    bra.s 3f
1:  clr.w \residual(%a3)
3:  move.w %d0,\packet(%a1)
    .endm
    move.w (%a1),%d0
    or.w 2(%a1),%d0
    beq.s filter_done
    FILTER_AXIS 0,30
    FILTER_AXIS 2,32
filter_done:
    move.w (%a1),%d0
    add.w 14(%a3),%d0
    bpl.s fast_x_positive
    moveq #0,%d0
fast_x_positive:
    cmp.w 18(%a3),%d0
    blt.s fast_x_ready
    move.w 18(%a3),%d0
    subq.w #1,%d0
fast_x_ready:
    addi.w #128,%d0
    move.w %d0,%d1
    move.w 2(%a1),%d0
    add.w 16(%a3),%d0
    cmpi.w #8,%d0
    bge.s fast_y_positive
    moveq #8,%d0
fast_y_positive:
    move.w 20(%a3),%d2
    subi.w #18,%d2
    cmp.w %d2,%d0
    ble.s fast_y_ready
    move.w %d2,%d0
fast_y_ready:
    addi.w #128,%d0
    move.w %d0,%d2
    lea 0xa10005,%a0
    move.b #0x60,(%a0)
fast_trace:
    /* The H40 observer uses these to bracket the shared cursor write.
       H32 observes the SAT directly and keeps the extra bus slots. */
    cmpi.b #0x7c,50(%sp)
    beq.s fast_publish
    move.w #0x9c59,0xc00004
    move.w #0x9c5a,0xc00004
fast_publish:
    tst.w 6(%a1)
    beq.w fast_return
    movea.l 46(%sp),%a2
    cmp.w (%a2),%d2
    bne.s fast_cursor_dirty
    cmp.w 6(%a2),%d1
    beq.s fast_return
fast_cursor_dirty:
    move.w 0xc00008,%d0
    cmpi.w #0x0600,%d0
    blo.s fast_cursor_on_time
    /* The H32 SAT command starts with 7C. When both cursor origins
       are below row 10, a line-seven commit still precedes evaluation.
       Retain the line-six deadline at the top edge. */
    cmpi.b #0x7c,50(%sp)
    bne.s fast_cursor_h40
    cmpi.w #139,%d2
    blo.s fast_cursor_top
    cmpi.w #139,(%a2)
    blo.s fast_cursor_top
    cmpi.w #0x0700,%d0
    blo.s fast_cursor_on_time
    cmpi.w #0x0800,%d0
    bhs.s fast_return
    bra.s fast_cursor_h32
fast_cursor_top:
    cmpi.w #0x0700,%d0
    bhs.s fast_return
fast_cursor_h32:
    /* H32 starts with 85..93 then E9..FF, before the active counters.
       Keep enough room for the four writes through the end of the line. */
    cmpi.b #0x85,%d0
    bhs.s fast_cursor_on_time
    cmpi.b #0x60,%d0
    blo.s fast_cursor_on_time
    bra.s fast_return
fast_cursor_h40:
    cmpi.w #0x0700,%d0
    bhs.s fast_return
    /* H40 starts each scanline at HC=A5, wraps FF->00, then ends at A4.
       Rotate that order and leave the final portion of line six for
       the four-word cursor publication. */
    addi.b #0x5b,%d0
    cmpi.b #0xb0,%d0
    bhs.s fast_return
fast_cursor_on_time:
    move.w %d2,(%a2)
    move.w %d1,6(%a2)
    move.l 50(%sp),0xc00004
    lea 0xc00000,%a0
    move.w (%a2)+,(%a0)
    move.w (%a2)+,(%a0)
    move.w (%a2)+,(%a0)
    move.w (%a2)+,(%a0)
    move.w #0x9c49,0xc00004
fast_return:
    adda.w #10,%sp
    movem.l (%sp)+,%d2-%d5/%a2-%a3
    rts
9:  move.b #0x60,(%a0)
    tst.l 46(%sp)
    beq.s fast_return
    bra.w fast_trace
.size menu_mouse_poll_cursor,.-menu_mouse_poll_cursor
