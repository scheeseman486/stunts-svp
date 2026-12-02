#ifndef STUNTS_H40_PAUSE_H
#define STUNTS_H40_PAUSE_H

#include "ui_input.h"

enum { DASH_NONE, DASH_COUN, DASH_PMIN, DASH_VETT, DASH_ANSX, DASH_AUDI, DASH_FGTO, DASH_JAGU, DASH_LANC, DASH_LM02, DASH_P962, DASH_PC04 };
static inline u16 h40_dashboard_layout(u16 car) {
    switch (car) {
    case 0: return DASH_ANSX;
    case 1: return DASH_AUDI;
    case 2: return DASH_COUN;
    case 3: return DASH_FGTO;
    case 4: return DASH_JAGU;
    case 5: return DASH_LANC;
    case 6: return DASH_LM02;
    case 7: return DASH_P962;
    case 8: return DASH_PC04;
    case 9: return DASH_PMIN;
    case 10: return DASH_VETT;
    default: return DASH_NONE;
    }
}

static inline u16 h40_masked_raised_dashboard(u16 layout) {
    return layout==DASH_JAGU || layout==DASH_P962;
}

static inline u16 h40_dashboard_120px(u16 layout) {
    return layout!=DASH_NONE && layout!=DASH_PMIN && !h40_masked_raised_dashboard(layout);
}

static inline u16 h40_raised_dashboard(u16 layout) {
    return layout!=DASH_NONE && layout!=DASH_PMIN;
}

enum { PAUSE_BEHIND, PAUSE_HOOD, PAUSE_DASHBOARD };
enum { PAUSE_CONTINUE, PAUSE_RESTART, PAUSE_MAIN, PAUSE_CAMERA, PAUSE_REPLAY, PAUSE_PRACTICE };
typedef struct {
    UiInput input;
    u16 camera_page, focus;
} PauseInput;

/* The cartridge linker fills this bridge from the existing H40 cursor.
   Gameplay and menu code link separately, but use one ROM copy. */
#define H40_PAUSE_CURSOR_LINK 0x6080
typedef struct {
    const u16 *patterns;
    void (*poll)(MouseSample *, UiInput *, u16 *, u32);
    void (*update)(UiInput *, MouseSample *);
    u16 blue;
} PauseCursorLink;

/* Allocate diagnostics in the linked work RAM, outside the legacy physics
   globals. The ROM bridge exports their address to the pinned observers. */
typedef struct {
    u16 active, tick, page, focus, camera, x, y, resumed, bank, connected;
    u16 bookmark, at, replay_focus, replay_menu, save_status, replay_camera;
    u16 total, replay_active, back_tick, playing, draw;
    u16 frame_tick, frame_sequence;
    u16 replay_dialog, practice_tick;
} H40UiDebug;
extern volatile H40UiDebug h40_ui_debug;
extern u16 h40_camera;
u16 h40_pause_menu(PauseInput *menu);

#endif
