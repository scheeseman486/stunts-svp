#ifndef STUNTS_COCKPIT_H
#define STUNTS_COCKPIT_H
#include "engine/types.h"
extern u16 cockpit_active, cockpit_screen_top;
void cockpit_select(void);
u16 cockpit_layout_changed(void);
void cockpit_frame_viewport(void);
void cockpit_steer(s16 angle);
/* A visual-only snapshot of original player fields; no simulation mutation. */
typedef struct {
    u16 speed,rpm;
    s16 gear,knob_x,knob_y;
    u16 show_gearbox,timer_seconds_plus_one;
#ifdef H40_OPTIONS
    u16 penalty_seconds_plus_one, player_indicator, opponent_indicator, race_message;
#endif
} CockpitInstruments;
void simulation_cockpit_state(CockpitInstruments *sample);
void cockpit_instruments(const CockpitInstruments *sample);
void cockpit_capture(void);
void cockpit_queue(void);
/* Called only by the display-disabled H32 video initializer. */
void cockpit_load(void);
/* Caller has drained both producers and masked interrupts. */
void cockpit_reload(void);
#endif
