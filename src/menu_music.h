#ifndef STUNTS_MENU_MUSIC_H
#define STUNTS_MENU_MUSIC_H
#include "engine/types.h"
/* The renderer/editor borrow the large shadow buffers. Music transport and
   menu choices survive that ownership change in a small persistent record. */
#define MENU_MUSIC_FIELDS \
 u32 cursor,frames,transitions,refills,ticks,writes,loops; \
 u16 song,selected,region,screen,page,step; \
 union { u16 previous, pal_next; }; \
 u16 stress,fault,head,last_line,min_fill,max_hold,hold_events,space;
typedef struct { MENU_MUSIC_FIELDS u16 irq_mask; } MenuMusic;
#endif
