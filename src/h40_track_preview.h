#ifndef STUNTS_TRACK_PREVIEW_H
#define STUNTS_TRACK_PREVIEW_H
#include "menu.h"
#include "engine/geometry.h"
#include "save_store.h"

/* Directory IDs survive sorting. 0..6 are ROM tracks and 7..14 are SRAM slots. */
#define PREVIEW_TRACK_COUNT (MENU_TRACK_COUNT+SAVE_SLOTS)
#define PREVIEW_DRAFT PREVIEW_TRACK_COUNT

typedef struct {
    u16 id;
    char name[9];
} PreviewTrackEntry;

u16 editor_preview_directory(PreviewTrackEntry *,u16 *,void (*service)(void));
const u8 *editor_preview_track(u16 id,void (*service)(void));
u16 editor_preview_select(u16 id);
u16 editor_preview_best(u16 id,SaveScore *out);
typedef void (*PreviewMeshDraw)(const Mesh *,s16 x,s16 y,s16 z,u16 yaw,u16 ordered);
void h40_preview_cell(const u8 *,u16 column,u16 row,PreviewMeshDraw);
const u16 *h40_preview_sky(u16 theme);
#endif
