#ifndef STUNTS_H40_MENU_FADE_H
#define STUNTS_H40_MENU_FADE_H
#include "engine/types.h"

enum { MENU_FADE_STEP = 5, MENU_FADE_LENGTH = 3 * MENU_FADE_STEP, MENU_FADE_HOLD = 30,
       MENU_FADE_NORMAL = 1, MENU_FADE_RACE = 2, MENU_FADE_BLACK = 4 };
enum { MENU_FADE_OUT = 1, MENU_FADE_IN = 2, MENU_FADE_WAIT = 3 };

typedef struct {
    void (*service)(void);
    void (*poll_cursor)(void);
    void (*draw_cursor)(u16 only);
    void (*raster)(u16 darkness);
    void (*music)(u16 elapsed, u16 total);
    u16 cursor_white, cursor_blue, enable_display;
    void (*effects)(u16 darkness);
    void (*prepare_effects)(u16 darkness);
    u16 incoming_backdrop;
} MenuFade;

static inline u16 menu_fade_color(u16 color, u16 darkness) {
    u16 result = 0;
    if (darkness == MENU_FADE_BLACK) return 0;
    for (u16 shift = 1; shift < 12; shift += 4) {
        u16 rgb = (color >> shift) & 7;
        if (rgb > darkness) result |= (rgb - darkness) << shift;
    }
    return result;
}

void menu_fade_run(const MenuFade *fade, u16 direction, u16 scale);
#endif
