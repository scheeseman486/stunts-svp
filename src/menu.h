#ifndef STUNTS_MENU_H
#define STUNTS_MENU_H
#include "engine/types.h"
#define MENU_TRACK_COUNT 7
#define MENU_CAR_COUNT 11
#define MENU_TRACK_ROWS 11
extern u16 menu_track_index, menu_car_index, menu_column, menu_active, menu_generation;
extern u16 menu_track_selection,menu_track_first;
const char *menu_track_name(u16);
const char *menu_car_name(u16);
const char *menu_car_label(u16);
void menu_choose(void);
void menu_scene_reset(void);
void menu_video_start(void);
void menu_pipeline_start(void);
#endif
