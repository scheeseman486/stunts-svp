#ifndef STUNTS_UI_POINTER_H
#define STUNTS_UI_POINTER_H
#include "engine/types.h"
/* One 16x16 sprite, four resident patterns, one SAT entry. Call during blanking. */
void ui_pointer_load(u16 pattern, u16 sat, u16 palette);
/* Use existing DOS colours 1/15 without modifying a shared UI palette. */
void ui_pointer_load_shared(u16 pattern, u16 sat, u16 palette);
void ui_pointer_show(s16 x, s16 y, u16 visible);
void ui_pointer_show_link(s16 x,s16 y,u16 visible,u16 link);
#endif
