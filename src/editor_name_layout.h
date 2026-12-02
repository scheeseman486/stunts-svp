#ifndef STUNTS_EDITOR_NAME_LAYOUT_H
#define STUNTS_EDITOR_NAME_LAYOUT_H
#include "ui_options_layout.h"
enum {
    NAME_PANEL_X=52, NAME_PANEL_Y=54, NAME_PANEL_W=216, NAME_PANEL_H=104,
    NAME_WINDOW_TOP=NAME_PANEL_Y&~7,
    NAME_WINDOW_BOTTOM=(NAME_PANEL_Y+NAME_PANEL_H+7)&~7,
    NAME_WINDOW_HEIGHT=NAME_WINDOW_BOTTOM-NAME_WINDOW_TOP,
    NAME_CELL_X=72, NAME_CELL_STEP=22, NAME_CELL_W=20, NAME_CELL_TOP=98,
    NAME_CELL_BOTTOM=116, NAME_MOUSE_TOP=92, NAME_MOUSE_BOTTOM=124,
    NAME_HINT_X=60, NAME_FOOTER_Y=NAME_WINDOW_BOTTOM-UI_OPTIONS_FOOTER_INSET,
    NAME_EDIT_HINT_Y=NAME_FOOTER_Y-UI_OPTIONS_FOOTER_PITCH
};
#define NAME_SAVE_HINT "Start: Save   "
#define NAME_REQUIRED_HINT "Start: Name required   "
#define NAME_CANCEL_HINT "B: Cancel"
static inline void name_letter(u8 ch,u16 x,u16 selected,const u8 *advances,
                        void (*fill)(u16,u16,u16,u16,u16),void (*glyph)(u8,u16,u16,u16)){
    fill(x,NAME_CELL_TOP,NAME_CELL_W,18,selected?15:7);
    glyph(ch,x+(NAME_CELL_W-advances[ch])/2,103,0);
}
static inline void name_arrows(u16 x,void (*fill)(u16,u16,u16,u16,u16)){
    for(u16 k=0;k<3;k++){
        fill(x+9-k,93+k,k*2+1,1,15);
        fill(x+9-k,120-k,k*2+1,1,15);
    }
}
static inline void name_cells(const char *name,u16 caret,const u8 *advances,
                       void (*fill)(u16,u16,u16,u16,u16),void (*glyph)(u8,u16,u16,u16)){
    for(u16 i=0;i<8;i++)name_letter(name[i],NAME_CELL_X+i*NAME_CELL_STEP,i==caret,advances,fill,glyph);
    name_arrows(NAME_CELL_X+caret*NAME_CELL_STEP,fill);
}
static inline void name_footer(u16 valid,void (*text)(const char *,u16,u16,u16,u16)){
    text(valid?NAME_SAVE_HINT NAME_CANCEL_HINT:NAME_REQUIRED_HINT NAME_CANCEL_HINT,NAME_HINT_X,NAME_FOOTER_Y,15,1);
}
static inline void name_hints(u16 valid,void (*text)(const char *,u16,u16,u16,u16)){
    text("A: Next   C: Space",NAME_HINT_X,NAME_EDIT_HINT_Y,7,1);
    name_footer(valid,text);
}
#endif
