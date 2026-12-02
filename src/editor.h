#ifndef STUNTS_EDITOR_H
#define STUNTS_EDITOR_H
#include "save_store.h"
#include "ui_input.h"
#include "ui_prompt.h"
#include "ui_options_layout.h"
enum { ED_NONE, ED_HORIZON, ED_LOAD, ED_SLOTS, ED_NAME, ED_REPLACE, ED_DELETE, ED_CHANGED, ED_MESSAGE, ED_HELP };
enum { ED_OPTIONS = ED_HELP + 1, ED_MANAGE, ED_RESET_SCORES };
enum { ED_UNSAVED = ED_RESET_SCORES + 1, ED_TERRAIN };
enum { ED_SAVE_FIRST, ED_LEAVE_UNSAVED, ED_UNSAVED_COUNT };
enum { ED_EXIT_DONE = 1, ED_EXIT_UNSAVED };
enum { OPTION_TRACKS, OPTION_REPLAY, OPTION_SCORES, OPTION_COUNT };
enum { OPTIONS_ROW = UI_OPTIONS_ROW, OPTIONS_PANEL_HEIGHT = UI_OPTIONS_PADDING + OPTION_COUNT * OPTIONS_ROW + 10,
       OPTIONS_PANEL_TOP = (224 - OPTIONS_PANEL_HEIGHT) / 2,
       OPTIONS_X = 64 + UI_OPTIONS_TEXT_X, OPTIONS_Y = OPTIONS_PANEL_TOP + UI_OPTIONS_FIRST_Y, OPTIONS_WIDTH = 176,
       OPTIONS_CONFIRM_Y = 128 };
enum { ED_MAP, ED_PICKER, ED_BUTTONS };
enum { EDITOR_SLOT_DELETE_X=248 };
enum { ED_UNSAVED_LEFT = 64, ED_UNSAVED_TOP = 72, ED_UNSAVED_HEIGHT = 72,
       ED_UNSAVED_X = ED_UNSAVED_LEFT + UI_OPTIONS_TEXT_X,
       ED_UNSAVED_Y = ED_UNSAVED_TOP + UI_OPTIONS_FIRST_Y,
       ED_UNSAVED_WIDTH = UI_OPTIONS_PANEL_WIDTH - 2 * UI_OPTIONS_TEXT_X };
enum { ED_SLOT_FIRST_Y=70, ED_SLOT_PITCH=12,
       ED_MANAGE_FIRST_Y=UI_OPTIONS_MANAGE_TOP+UI_OPTIONS_MANAGE_FIRST_ROW,
       ED_MANAGE_ROW_SHIFT=ED_MANAGE_FIRST_Y-ED_SLOT_FIRST_Y,
       ED_SLOT_PRIMARY_Y=192-UI_OPTIONS_FOOTER_INSET-UI_OPTIONS_FOOTER_PITCH,
       ED_SLOT_FOOTER_Y=192-UI_OPTIONS_FOOTER_INSET,
       ED_MANAGE_FOOTER_Y=UI_OPTIONS_MANAGE_TOP+UI_OPTIONS_MANAGE_HEIGHT-UI_OPTIONS_FOOTER_INSET,
       ED_HORIZON_COUNT=5, ED_TERRAIN_COUNT=5, ED_HORIZON_TOP=48, ED_HORIZON_HEIGHT=104,
       ED_HORIZON_FIRST_Y=75, ED_CHANGED_FIRST_Y=95,
       ED_CHANGED_TOP=72, ED_CHANGED_HEIGHT=72, ED_CHANGED_X=60,
       ED_CHANGED_FOOTER_Y=ED_CHANGED_TOP+ED_CHANGED_HEIGHT-UI_OPTIONS_FOOTER_INSET,
       ED_HORIZON_FOOTER_Y=ED_HORIZON_TOP+ED_HORIZON_HEIGHT-UI_OPTIONS_FOOTER_INSET,
       ED_HELP_FOOTER_Y=184-UI_OPTIONS_FOOTER_INSET,
       ED_MESSAGE_FOOTER_Y=144-UI_OPTIONS_FOOTER_INSET,
       ED_DELETE_FOOTER_Y=136-UI_OPTIONS_FOOTER_INSET,
       ED_REPLACE_FOOTER_Y=144-UI_OPTIONS_FOOTER_INSET };
enum { ED_PLACE_OK, ED_PLACE_EDGE, ED_PLACE_WATER, ED_PLACE_SLOPE, ED_PLACE_TERRAIN };
typedef struct {
    u8 track[SAVE_TRACK_BYTES], entry[SAVE_TRACK_BYTES];
    char name[9], name_before[9], entry_name[9];
    SaveStore *store;
    u16 active,dirty,focus,page,px,py,button,column,row,vx,vy;
    u16 selected,terrain,dialog,choice,slot,caret,pending,redraw,accepted,map_generation;
    s16 saved_slot,entry_slot;
    const char *message;
    u8 dirty_left,dirty_top,dirty_right,dirty_bottom;
    u8 mouse_drag;
    u16 placement_error;
    s16 mouse_x,mouse_y,drag_offset;
    u16 mouse_seen,drag_bar,prompt_hover,delete_return;
#ifdef H40_OPTIONS
    const char *options_version;
    u16 options_open_manage;
#endif
    const char *message_title;
} Editor;
extern Editor editor;
extern SaveStore editor_store;
extern UiInput editor_input;
extern u16 editor_active,editor_frames,editor_pool_used,editor_error;
void editor_begin(Editor *,SaveStore *,const u8 *,const char *);
void editor_event(Editor *,u16 pressed);
u16 editor_prompts(const Editor *,UiPrompt *);
void editor_mouse(Editor *,s16 x,s16 y,u16 clicked,u16 held);
u16 editor_place(Editor *,u16 erase);
u16 editor_owner(const u8 *track,u16 column,u16 row,u16 *x,u16 *y);
u16 editor_picker_owner(u16 page,u16 x,u16 y,u16 *ox,u16 *oy);
void editor_save_refresh(void);
enum { RACE_TRACK_STOCK, RACE_TRACK_SAVED, RACE_TRACK_UNSAVED };
u16 editor_race_track_source(void);
#if defined(H40_OPTIONS) || defined(H40_MENU_FRONTEND)
void editor_directory_begin(void);
void editor_directory_prefetch(void);

#endif
void editor_run(u16 stock);
void editor_render(Editor *);
void editor_video_enter(void);
void editor_video_leave(void);
enum { NAME_EDITING, NAME_CANCEL, NAME_ACCEPT };
u16 editor_direction_repeat(u16 pad,u16 pressed,u16 rate,u16 *held,u16 *repeat,u16 name_entry);
u16 editor_name_input(char name[9],u16 *caret,u16 pressed);
u16 editor_name_mouse(const char name[9],u16 *caret,s16 x,s16 y,u16 clicked);
u16 editor_options_run(const char *version, s16 *x, s16 *y, u16 *mouse_state, u16 resume);
#endif
