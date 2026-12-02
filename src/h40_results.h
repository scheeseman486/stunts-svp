#ifndef H40_RESULTS_H
#define H40_RESULTS_H
#include "menu_state.h"
#include "save_store.h"
enum { RESULTS_RANK_SCENE=13, RESULTS_RANK_NONE=SAVE_SCORE_COUNT };
typedef struct {
 SaveScoreTrack track;
 SaveScore rows[SAVE_SCORE_COUNT];
 const char *track_name;
 char name[9];
 u16 place;
 volatile u16 caret,prompt,submit;
 u16 held,repeat;
 volatile u16 prompt_valid;
} ResultsScores;
void results_score_load(ResultsScores *);
u16 results_score_save(ResultsScores *);
const char *menu_score_fields(const SaveScore *,char opponent[12],char time[10]);
u16 menu_results_map_pending(void);
ResultsScores *menu_results_scores(void);
void menu_results_begin(void);
void menu_results_run(u16 index);
void menu_results_vblank(void);
u16 menu_results_cancelled(void);
u16 menu_results_leaving_set(void);
void menu_results_fade(u16 direction,void (*raster)(u16));
u16 menu_results_actions_shown(void);
u16 replay_record_count(void);
void menu_results_service(void);
void menu_results_clear(void);
void menu_results_published(u16 index,u16 pose,u16 tail,u16 prompt);
void menu_results_dma(u32 source,u16 dest,u16 bytes);
u16 *menu_results_scratch(void);
u16 *menu_results_control_maps(void);
u16 *menu_results_clip_map(void);
#endif
