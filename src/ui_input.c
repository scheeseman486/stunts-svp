#include "ui_input.h"
static s16 clamp(s32 value, u16 size) {
    if (value < 0) return 0;
    if (value >= size) return (s16)(size - 1);
    return (s16)value;
}
static s16 motion(s16 delta,s16 *residual) {
    s16 sum=delta+*residual;
    s16 keep=sum>0?1:sum<0?-1:0;
    *residual=keep;
    return sum-keep;
}
void ui_input_filter_motion(UiInput *input,MouseSample *mouse) {
    if(!mouse->connected){input->motion_x=input->motion_y=0;return;}
    mouse->dx=motion(mouse->dx,&input->motion_x);
    mouse->dy=motion(mouse->dy,&input->motion_y);
}
void ui_input_reset(UiInput *input, u16 width, u16 height) {
    UiInput empty = {0};
    *input = empty;
    input->width = width ? width : 1;
    input->height = height ? height : 1;
    input->x = input->width / 2;
    input->y = input->height / 2;
}
#ifdef H40_MENU_FRONTEND
static void update(UiInput *input, u16 pad, const MouseSample *mouse, u16 tick) {
    if (tick) {
#else
void ui_input_update(UiInput *input, u16 pad, const MouseSample *sample) {
    MouseSample packet=*sample;const MouseSample *mouse=&packet;
    ui_input_filter_motion(input,&packet);
#endif
    input->pressed = pad & ~input->pad;
    input->pad = pad;
#ifdef H40_MENU_FRONTEND
    if (input->click_age < 65535) ++input->click_age;
    } else input->pressed = 0;
    input->clicked = input->released = input->double_click = 0;
#else
    input->clicked = input->released = input->double_click = 0;
    if (input->click_age < 65535) ++input->click_age;
#endif
    if (!mouse->connected) {
        input->motion_x=input->motion_y=0;
        input->released = input->buttons;
        input->buttons = input->connected = input->click_valid = 0;
        return;
    }
    input->x = clamp((s32)input->x + mouse->dx, input->width);
    input->y = clamp((s32)input->y + mouse->dy, input->height);
    /* Ignore a button held while entering a menu or reconnecting a device. */
    if (input->connected) {
        input->clicked = mouse->buttons & ~input->buttons;
        input->released = input->buttons & ~mouse->buttons;
    }
    input->buttons = mouse->buttons;
    input->connected = 1;
    if (input->clicked & MOUSE_LEFT) {
        s16 dx = input->x - input->click_x, dy = input->y - input->click_y;
        input->double_click = input->click_valid && input->click_age <= 18 &&
                              dx >= -4 && dx <= 4 && dy >= -4 && dy <= 4;
        input->click_valid = !input->double_click;
        input->click_age = 0;
        input->click_x = input->x;
        input->click_y = input->y;
    }
}

#ifdef H40_MENU_FRONTEND
void ui_input_update(UiInput *input,u16 pad,const MouseSample *mouse) {
    if(mouse->dx||mouse->dy){MouseSample packet=*mouse;ui_input_filter_motion(input,&packet);update(input,pad,&packet,1);}
    else update(input,pad,mouse,1);
}
void ui_input_mouse_update(UiInput *input, const MouseSample *mouse) { update(input,input->pad,mouse,0); }
/* Apply the early-active packet after the shared assembly motion filter. */
void ui_input_cursor_update(UiInput *input, MouseSample *mouse) {
    s16 bottom = input->height - 18;
    if (input->y + mouse->dy < 8) mouse->dy = 8 - input->y;
    if (input->y + mouse->dy > bottom) mouse->dy = bottom - input->y;
    ui_input_mouse_update(input, mouse);
    if (input->y < 8) input->y = 8;
    if (input->y > bottom) input->y = bottom;
}

#endif
