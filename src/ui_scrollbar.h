#ifndef STUNTS_UI_SCROLLBAR_H
#define STUNTS_UI_SCROLLBAR_H
#include "engine/types.h"

static inline s16 ui_scrollbar_grab(s16 pos,u16 length,u16 total,u16 visible,u16 first) {
    u16 start=(u32)length*first/total;
    u16 end=(u32)length*(first+visible)/total;
    return pos>=start&&pos<end?pos-start:(end-start)/2;
}
static inline u16 ui_scrollbar_scroll(s16 pos,s16 grab,u16 length,u16 total,u16 limit) {
    pos-=grab;
    u16 first=pos<=0?0:((u32)pos*total+length/2)/length;
    return first>limit?limit:first;
}
#endif
