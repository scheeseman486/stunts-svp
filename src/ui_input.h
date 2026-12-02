#ifndef STUNTS_UI_INPUT_H
#define STUNTS_UI_INPUT_H
#include "mouse.h"
typedef struct {
    u16 pad, pressed, buttons, clicked, released, double_click, connected;
    s16 x, y;
    u16 width, height, click_age, click_valid;
    s16 click_x, click_y;
    s16 motion_x, motion_y;
} UiInput;
/* One count of spatial hysteresis. No averaging, timer or velocity curve. */
void ui_input_filter_motion(UiInput *, MouseSample *);
void ui_input_reset(UiInput *, u16 width, u16 height);
/* One UI refresh sample; both devices remain active simultaneously. */
void ui_input_update(UiInput *, u16 pad, const MouseSample *);
#ifdef H40_MENU_FRONTEND
/* Mouse-only pass inside the same refresh; button age advances only at VBlank. */
void ui_input_mouse_update(UiInput *, const MouseSample *);
void ui_input_cursor_update(UiInput *, MouseSample *);
void menu_mouse_poll_cursor(MouseSample *, UiInput *, u16 *, u32 sat_command);
#endif
#endif
