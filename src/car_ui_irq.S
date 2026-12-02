/* Route menu input/SAT work and the game's VBlank handler. */
#ifdef H40_MENU_FRONTEND
#include "h40_intro_studio.h"
#endif
.text
.globl car_ui_vblank_isr
.type car_ui_vblank_isr,@function
car_ui_vblank_isr:
    cmpi.w #1,0xff00c4
    bne.s 1f
    cmpi.w #0xca12,0xff0100
    bne.s 1f
    movem.l %d0-%d7/%a0-%a6,-(%sp)
    move.w 0xc00004,%d0
    jsr car_ui_vblank
    movem.l (%sp)+,%d0-%d7/%a0-%a6
    rte
#ifdef H40_MENU_FRONTEND
    /* The game's C handler preserves the callee-saved registers. Enter it
       directly so its existing H40 admission check can run sooner. */
1:  cmpi.w #INTRO_VDP_OWNER,0xff00c4
    bne.s 2f
    /* Intro DMA and palette changes stay in the foreground. */
    addq.w #1,STUDIO_CLOCK_ADDRESS
    rte
2:  movem.l %d0-%d1/%a0-%a1,-(%sp)
    cmpi.w #4,0xff00c4
    bne.s 3f
    jsr progress_vblank
    bra.s 4f
3:  jsr car_ui_game_vblank
4:
    movem.l (%sp)+,%d0-%d1/%a0-%a1
    rte
#else
1:  jmp car_ui_original_vblank
#endif

.size car_ui_vblank_isr,.-car_ui_vblank_isr
