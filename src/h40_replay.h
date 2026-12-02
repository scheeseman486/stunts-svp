#ifndef STUNTS_H40_REPLAY_H
#define STUNTS_H40_REPLAY_H
#include "h40_pause.h"
#include "h40_replay_camera.h"
#include "gamestate.h"
#include "residue.h"
#include "save_store.h"

typedef struct {
    u16 tick;
} ReplayReader;

/* Only state that crosses a physics tick. Track data, car definitions and
   renderer caches remain owned by their existing runtime paths. */
typedef struct {
    struct LEGACY_EXECUTION_RESIDUE residue;
    legacy_s8 seed[GAMESTATE_RANDOM_SEED_SIZE];
    s16 start_flag;
    u8 start_sequence, race_exit;
    u16 penalty_display_time;
    u8 penalty_display_ticks, reserved;
} ReplaySnapshotTail;

typedef struct {
    struct GAMESTATE state;
    ReplaySnapshotTail tail;
} ReplaySnapshot;

/* The legacy live record stays intact. Periodic bookmarks carry only the
   ranges needed to resume physics and the current H40 replay presentation. */
#define REPLAY_STATE_OFFSET(member) __builtin_offsetof(struct GAMESTATE, member)
#define REPLAY_STATE_SPAN(first, end) (REPLAY_STATE_OFFSET(end) - REPLAY_STATE_OFFSET(first))

/* Debris position on Y, lifetime, occupancy and pending-step flags affect
   when slots become free and how much RNG the next collision consumes.
   Keep those bytes, and drop the visual pose of debris already on screen. */
typedef struct {
    u16 debris_height[REPLAY_STATE_SPAN(game_particle_y, game_particle_z) / 2];
    u16 race[REPLAY_STATE_SPAN(game_follow_camera_position, game_particle_rotation_x) / 2];
    u8 status[REPLAY_STATE_SPAN(game_particle_forward_speed, game_particle_owner)];
    u8 route[sizeof(struct GAMESTATE) - REPLAY_STATE_OFFSET(game_player_route_status)];
    ReplaySnapshotTail tail;
} ReplayPracticeSnapshot;

static __inline__ u16 replay_practice_snapshot_tick(const ReplayPracticeSnapshot *snapshot) {
    return snapshot->race[REPLAY_STATE_SPAN(game_follow_camera_position, game_frame) / 2];
}

enum {
    REPLAY_PLAY, REPLAY_START, REPLAY_BOOKMARK, REPLAY_CAMERA, REPLAY_MENU,
    REPLAY_SAVE, REPLAY_BACK, REPLAY_ADJUST_CAMERA, REPLAY_IDLE,
    REPLAY_PREVIOUS, REPLAY_STOP, REPLAY_NEXT, REPLAY_PLUS, REPLAY_MINUS,
    REPLAY_UP, REPLAY_RIGHT, REPLAY_DOWN, REPLAY_LEFT, REPLAY_EXIT,
    REPLAY_BOOKMARK_OLDER, REPLAY_BOOKMARK_THIRD, REPLAY_BOOKMARK_FOURTH,
    REPLAY_ACTION_COUNT, REPLAY_EVALUATE, REPLAY_PRACTICE, REPLAY_MAIN
};
enum { REPLAY_CHECKPOINT_SLOTS = 4, REPLAY_CHECKPOINT_TICKS = 30 * 20 };

static __inline__ u16 replay_bookmark_slot(u16 action) {
    if (action == REPLAY_BOOKMARK) return 0;
    if (action >= REPLAY_BOOKMARK_OLDER)
        return action - REPLAY_BOOKMARK_OLDER + 1;
    return REPLAY_CHECKPOINT_SLOTS;
}

static __inline__ u16 replay_bookmark_action(u16 slot) {
    return slot ? REPLAY_BOOKMARK_OLDER + slot - 1 : REPLAY_BOOKMARK;
}
enum { REPLAY_LIVE, REPLAY_FROM_EVALUATION, REPLAY_FROM_OPTIONS };
enum {
    REPLAY_SAVE_READY, REPLAY_SAVE_REPLACE, REPLAY_SAVE_OK,
    REPLAY_SAVE_TRACK_FIRST, REPLAY_SAVE_FAILED
};

typedef struct {
    UiInput *input;
    u16 at, total, focus, playing, save_status, camera_buttons, origin;
    u16 bookmarks[REPLAY_CHECKPOINT_SLOTS];
    u8 bookmark_x[REPLAY_CHECKPOINT_SLOTS];
    u16 pressed_art, pressed_until, clock_tick;
    u16 shown_focus, shown_blink, shown_thumb, shown_camera;
    ReplayCamera camera;
    volatile u16 pending;
} ReplayView;

enum { REPLAY_TRANSPORT_ROWS = 3, REPLAY_CAMERA_ROWS = 0x3c,
       REPLAY_ALL_ROWS = 0x7f };
extern u16 h40_replaying;
extern volatile u16 replay_freeze;
void replay_snapshot_capture(ReplaySnapshot *);
void replay_snapshot_restore(const ReplaySnapshot *);
void replay_practice_snapshot_capture(ReplayPracticeSnapshot *);
void replay_practice_snapshot_restore(const ReplayPracticeSnapshot *);
void replay_record_begin(void);
void replay_record_tick(u16 input);
void replay_record_checkpoint(void);
void replay_bookmark_ticks(u16 *);
u16 replay_restore_checkpoint(ReplayReader *, u16 slot);
u16 replay_record_count(void);
u8 replay_next_input(ReplayReader *);
u16 replay_save(u16 replace);
u16 replay_saved_available(void);
u16 replay_saved_initialize(SaveReplay *);
u16 replay_read_saved_checkpoint(const SaveReplay *,u16 slot,ReplayPracticeSnapshot *);
u16 replay_current_saved(void);
void replay_record_practice(u16 from_save);
void replay_practice_restart(void);
u16 replay_practice_active(void);
u32 replay_video_stage(void);
void replay_video_open(ReplayView *, u32);
u16 replay_video_input(ReplayView *);
u16 replay_video_menu(ReplayView *);
void replay_video_read_cursor(u16 cursor[4]);
u16 replay_video_handoff_pad(UiInput *);
u16 replay_video_handoff_input(ReplayView *, u16 cursor[4], u16 pressed);
void replay_handoff_vblank(void);
void replay_video_freeze_blank(void);
void replay_video_draw(ReplayView *, u16 rows);
void replay_video_refresh(ReplayView *);
void replay_reset_physics(void);
#endif
