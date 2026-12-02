/* The C mouse handler preserves callee-saved registers. Save its four
   caller-saved registers to keep the polling start within the top IRQ.
   Palette interrupts tail-call IRQ4 after the line gate. */
.text
.globl menu_results_hblank_isr
menu_results_hblank_isr:
 btst #3,0xc00005
 bne.s result_blank
 tst.w menu_mouse_irq_due
 bne.s result_mouse
 move.l %d0,-(%sp)
 move.w 0xc00008,%d0
 cmpi.w #0x0a00,%d0
 bhs.s result_palette
 move.l (%sp)+,%d0
 rte
result_mouse:
 cmpi.b #2,0xc00008
 bhs.s result_blank
 movem.l %d0-%d1/%a0-%a1,-(%sp)
 clr.w menu_mouse_irq_due
 move.w #0x8a0b,0xc00004
 jsr menu_mouse_top
 tst.w portrait_irq_remaining
 bne.s result_mouse_done
 move.w #0x8004,0xc00004
result_mouse_done:
 movem.l (%sp)+,%d0-%d1/%a0-%a1
 rte
result_blank:
 rte
result_palette:
 move.l (%sp)+,%d0
 jmp portrait_hblank_isr
