#ifndef STUNTS_MENU_STATE_H
#define STUNTS_MENU_STATE_H
#include "menu_music.h"
enum { MENU_MAIN, MENU_PLAYER_CAR, MENU_OPPONENT, MENU_OPPONENT_CAR, MENU_EDITOR, MENU_RACE, MENU_RESULTS, MENU_REPLAY, MENU_OPTIONS, MENU_TRACK_PREVIEW };
enum { SAVED_REPLAY_INACTIVE, SAVED_REPLAY_OPEN, SAVED_REPLAY_RETURN, SAVED_REPLAY_ERROR };
enum { RESULTS_REPLAY_INACTIVE, RESULTS_REPLAY_OPEN, RESULTS_REPLAY_RETURN };
#define RESULTS_REPLAY_MOUSE_CONNECTED 0x8000u
#define MENU_STATE_MAGIC 0x4d454e55UL
typedef struct {
 u32 magic;
 u16 player_car,player_paint,player_manual;
 u16 opponent,opponent_car,opponent_paint,opponent_manual;
 u16 main_focus,opponent_focus,car_focus,screen,generation,editor_seen;
 s16 cursor_x,cursor_y;
 void (*background_service)(void);
 MenuMusic music;
 u16 result_pending,result_view,player_finish,opponent_finish,penalty,top_speed,jumps,impact_speed,result_duration;
 u32 result_distance;
 u16 result_opening,result_middle,result_closing,result_actions;
 u16 result_replay,result_replay_mouse;
 u16 saved_replay,score_checked,score_view,score_highlight;
 u16 music_pal_patch;
 u16 fade_pending;
} MenuState;
extern MenuState menu_state;
/* Complete the live CPU race before the route arena is lent to menu drawing. */
u16 h40_opponent_pending(void);
#define H40_OPPONENT_CRASH 0x8000u
u16 h40_complete_opponent(u16 (*service)(u16,void *),void *context);
#endif
