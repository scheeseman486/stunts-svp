#ifndef STUNTS_UI_PROMPT_H
#define STUNTS_UI_PROMPT_H
#include "editor_font.h"
#include "editor_name_layout.h"
#include "pad.h"

enum { UI_PROMPT_LIMIT=3 };
enum {
#define PROMPT(id, text) UI_PROMPT_##id,
#include "ui_prompt_labels.inc"
#undef PROMPT
    UI_PROMPT_COUNT
};

typedef struct {
    u16 x,y,end,key,label;
} UiPrompt;

extern const u8 editor_prompt_widths[UI_PROMPT_COUNT];

static inline u16 ui_prompt_width(const char *text) {
    u16 width=0;
    while(*text)width+=editor_advances[1][(u8)*text++];
    return width;
}

static inline const char *ui_prompt_text(u16 label) {
    static const char *const labels[]={
#define PROMPT(id, text) text,
#include "ui_prompt_labels.inc"
#undef PROMPT
    };
    return labels[label];
}

static inline UiPrompt ui_prompt(u16 x,u16 y,u16 label,u16 key) {
    return (UiPrompt){x,y,x+editor_prompt_widths[label],key,label};
}

static inline u16 ui_name_prompts(u16 valid,UiPrompt *out) {
    if(valid)*out++=ui_prompt(NAME_HINT_X,NAME_FOOTER_Y,UI_PROMPT_SAVE,PAD_START);
    u16 cancel=NAME_HINT_X+ui_prompt_width(valid?NAME_SAVE_HINT:NAME_REQUIRED_HINT);
    *out=ui_prompt(cancel,NAME_FOOTER_Y,UI_PROMPT_CANCEL,PAD_B);
    return valid?2:1;
}

static inline u16 ui_prompt_at(const UiPrompt *buttons,u16 count,s16 x,s16 y) {
    for(u16 i=0;i<count;i++) {
        const UiPrompt *b=buttons+i;
        if(x>=(s16)b->x&&x<(s16)b->end&&y>=(s16)b->y&&y<(s16)b->y+8)return b->key;
    }
    return 0;
}

static inline u16 ui_prompt_sprites(u16 *sat,const UiPrompt *b,u16 tile,u16 palette) {
    u16 left=(b->end-b->x+7)/8,count=0;
    for(u16 x=b->x;left;count++) {
        u16 width=left>4?4:left;
        *sat++=b->y+128;*sat++=((width-1)<<10)|(count+2);
        *sat++=0x8000|palette|tile;*sat++=x+128;
        tile+=width;x+=width*8;left-=width;
    }
    sat[-3]&=0xff00;
    return count;
}
#endif
