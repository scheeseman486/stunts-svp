#include "h40_race_intro.h"

u16 h40_race_intro_on, h40_race_intro_ready;

static u16 race_default_camera(void) {
    return h40_dashboard_layout(menu_car_index) ? PAUSE_DASHBOARD : PAUSE_HOOD;
}

static void race_intro_begin(void) {
    h40_race_intro_ready=0;
    h40_race_intro_on=1;
    simulation_race_intro_begin();
}

static void race_intro_end(const ReplaySnapshot *base) {
    replay_snapshot_restore(base);
    h40_race_intro_on=0;
}

/* Phase is in units of 20/refresh_rate. Render when a step has run, and
   catch up elapsed ticks if a frame takes more than one simulation step. */
typedef struct {
    u32 refresh;
    u16 phase;
} IntroClock;

static u16 race_intro_advance(IntroClock *clock) {
    u32 now=refresh_count();
    if(h40_race_intro_ready || now==clock->refresh)return 0;
    clock->phase+=(now-clock->refresh)*20;
    clock->refresh=now;
    u16 changed=0;
    while(clock->phase>=refresh_rate && !h40_race_intro_ready) {
        clock->phase-=refresh_rate;
        h40_race_intro_ready=simulation_race_intro_step();
        changed=1;
    }
    return changed;
}

static u16 prepare_race(u16 camera) {
    ReplaySnapshot base;
    replay_snapshot_capture(&base);
    race_intro_begin();
    menu_scene_reset();
    select_camera(camera);
    menu_video_start();
    menu_pipeline_start();
#ifdef PLAY_AUDIO
    reset_audio();
#endif
    u16 sequence=FRAME_SEQUENCE_START, held=pad_read();
    publish_still_frame(sequence);
    IntroClock clock={refresh_count(),0};
    for (;;) {
        u16 input=pad_read(), edge=input&~held;
        if ((edge&(PAD_A|PAD_B)) ||
            (h40_race_intro_ready && input&(PAD_A|PAD_B))) {
            race_start_input=controls(input&(PAD_A|PAD_B),0);
            break;
        }
        held=input;
        if ((edge&PAD_START) && !h40_race_intro_ready) {
            replay_snapshot_restore(&base);
            h40_race_intro_ready=1;
        } else if (!race_intro_advance(&clock)) {
            continue;
        }
#ifdef PLAY_AUDIO
        submit_car_audio();
#endif
        publish_still_frame(++sequence);
    }
    race_intro_end(&base);
#ifdef PLAY_AUDIO
    /* Tick zero restores the grid state. Update RPM on the same engine voice. */
    submit_car_audio();
#endif
    return refresh_camera(sequence);
}
