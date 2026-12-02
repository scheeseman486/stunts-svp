#ifndef STUNTS_EDITOR_TRACK_H
#define STUNTS_EDITOR_TRACK_H
/* Route-compiler branch scratch is released before driving. Two 640-byte
   panorama maps also use the remaining editor-only workspace tail. */
#define EDITOR_DRIVING_SCRATCH_OFFSET 14592
#define EDITOR_DRIVING_SCRATCH_BYTES 1280
#include "engine/types.h"
extern u16 editor_custom_active,editor_custom_stock,editor_custom_horizon;
extern u16 editor_start_column,editor_start_row;
const u8 *editor_scene_elements(void);
const u8 *editor_scene_terrain(void);
u16 editor_track_validate(void);
#ifdef H40_OPTIONS
void editor_initialize_physics(void);
void editor_stock_race_initialize(void);
void editor_invalidate_stock_route(void);
#endif
void editor_race_initialize(void);
void editor_race_initialize_from(const u8 *track);
u16 editor_track_sign(u16 column,u16 row,s16 *position,u16 *yaw,u16 *shape,u16 *index);
#endif
