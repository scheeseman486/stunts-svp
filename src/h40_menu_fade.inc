#include "h40_menu_fade.h"

static inline u16 menu_fade_lock_vdp(void) {
    u16 status;
    __asm__ volatile("move.w %%sr,%0\n move.w #0x2700,%%sr"
                     : "=d"(status) :: "memory","cc");
    return status;
}

static inline void menu_fade_unlock_vdp(u16 status) {
    __asm__ volatile("move.w %0,%%sr" :: "d"(status) : "memory","cc");
}

/* Reset the physical blank wait from the middle of active display. PAL's late counter
   alias cannot be mistaken for the start of a new refresh. Cursor sampling
   runs in active display, before the VDP transaction. */
static void menu_fade_blank(const MenuFade *fade) {
    volatile u16 *hv = (volatile u16 *)0xc00008;
    u16 last = 256;
    for (;;) {
        u16 line = *hv >> 8;
        if (line >= 128 && line < 168) break;
        if (line != last && !(line & 7) && fade->service) fade->service();
        last = line;
    }
    fade->poll_cursor();
    for (;;) {
        u16 line = *hv >> 8;
        if (line >= 224) break;
        if (line != last && line < 192 && !(line & 7) && fade->service) fade->service();
        last = line;
    }
}

/* After the outgoing screen is fully dark, replace its planes with a
   transparent tile and map while the cursor keeps using the existing SAT.
   This also removes hardware highlight's fixed pedestal and any art which
   shares the pointer's two palette entries. The next owner reloads VRAM. */
static void menu_fade_curtain(u16 enable_display) {
    volatile u16 *ctrl = (volatile u16 *)0xc00004;
    volatile u32 *command = (volatile u32 *)0xc00004;
    volatile u16 *data = (volatile u16 *)0xc00000;
    *ctrl = enable_display & ~0x40;
    *ctrl = 0x8004;
    *ctrl = 0x8c81;
    *ctrl = 0x8220;
    *ctrl = 0x8404;
    *ctrl = 0x9000;
    *ctrl = 0x9100;
    *ctrl = 0x9200;
    *ctrl = 0x8700;
    *ctrl = 0x8f02;
    *command = 0x40000000UL;
    for (u16 i = 0; i < 16; ++i) *data = 0;
    /* VDP VRAM fill writes one byte per increment. */
    *ctrl = 0x8f01;
    *ctrl = 0x93ff;
    *ctrl = 0x9407;
    *ctrl = 0x9780;
    *command = 0x40000082UL;
    *data = 0;
    while (*ctrl & 2) {}
    *ctrl = 0x8f02;
}

static inline u16 menu_fade_level(u16 direction, u16 frame, u16 length, u16 step) {
    if (direction == MENU_FADE_OUT)
        return frame >= length ? MENU_FADE_BLACK : 1 + frame / step;
    return frame >= length ? 0 : 3 - frame / step;
}

void menu_fade_run(const MenuFade *fade, u16 direction, u16 scale) {
    volatile u16 *ctrl = (volatile u16 *)0xc00004;
    volatile u32 *command = (volatile u32 *)0xc00004;
    volatile u16 *data = (volatile u16 *)0xc00000;
    volatile u16 *observe = (volatile u16 *)0xff0178;
    u16 palette[64], shades[5][64];
    u16 step = MENU_FADE_STEP * scale, length = MENU_FADE_LENGTH * scale;
    u16 end = direction == MENU_FADE_OUT ? length + MENU_FADE_HOLD * scale : length;
    u16 last = 65535;
    menu_fade_blank(fade);
    /* Read the current palette before it is transformed, including any
       live colour selection; raster owners may replace their base colours. */
    u16 status = menu_fade_lock_vdp();
    *ctrl = 0x8f02;
    *command = 0x00000020UL;
    for (u16 i = 0; i < 64; ++i) palette[i] = *data & 0x0eee;
    menu_fade_unlock_vdp(status);
    if (direction == MENU_FADE_IN && fade->incoming_backdrop)
        palette[0] = fade->incoming_backdrop;
    for (u16 darkness = 0; darkness <= MENU_FADE_BLACK; ++darkness)
        for (u16 i = 0; i < 64; ++i)
            shades[darkness][i] = (i == fade->cursor_white || i == fade->cursor_blue)
                ? palette[i] : menu_fade_color(palette[i], darkness);

    /* Computing the levels above can cross the blank on a 68000. Arm the
       actual frame-zero write at the next physical blank. */
    if (fade->prepare_effects) fade->prepare_effects(menu_fade_level(direction,0,length,step));
    for (u16 frame = 0; frame <= end; ++frame) {
        menu_fade_blank(fade);
        u16 darkness = menu_fade_level(direction,frame,length,step);
        u16 only = darkness == MENU_FADE_BLACK;
        status = menu_fade_lock_vdp();
        observe[1] = frame;
        observe[2] = darkness;
        observe[0] = only ? MENU_FADE_WAIT : direction;
        if (only && darkness != last) menu_fade_curtain(fade->enable_display | 0x10);
        if (darkness != last || (fade->raster && !only)) {
            *ctrl = 0x8f02;
            *command = 0xc0000000UL;
            const u16 *colors = shades[darkness];
            for (u16 i = 0; i < 64; ++i) *data = *colors++;
            if (darkness != last && !only && fade->effects) fade->effects(darkness);
            last = darkness;
        }
        if (fade->raster && !only) fade->raster(darkness);
        fade->draw_cursor(only);
        if (!frame || only) *ctrl = fade->enable_display;
        menu_fade_unlock_vdp(status);
        if (fade->music) fade->music(frame, end);
        if (fade->prepare_effects && frame < end) {
            u16 next=menu_fade_level(direction,frame+1,length,step);
            if (next != darkness && next != MENU_FADE_BLACK) fade->prepare_effects(next);
        }
    }
    observe[0] = 0;
    if (direction == MENU_FADE_IN) {
        /* Sample once in the fully visible frame before returning input
           ownership. A button pressed on the fade's last scanlines is held,
           rather than a new action on the incoming screen. */
        menu_fade_blank(fade);
        status = menu_fade_lock_vdp();
        if (fade->raster) fade->raster(0);
        fade->draw_cursor(0);
        menu_fade_unlock_vdp(status);
    }
}
