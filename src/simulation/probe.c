/* The ROM contains initialization and replay controls, never future states. */
#include "externs.h"
#include "gamestate.h"
#ifdef SIMULATION_INITIALIZED
#include "initial.h"
static legacy_u8 serialized[GAMESTATE_SERIALIZED_SIZE];
#endif
void video_vblank(void) {}
void main(void) {
#ifdef SIMULATION_INITIALIZED
    simulation_initialize();
    *(volatile legacy_u32 *)0xff0010 = (legacy_u32)serialized;
    *(volatile legacy_u16 *)0xff0016 = GAMESTATE_SERIALIZED_SIZE;
    gamestate_serialize(serialized, &state);
    *(volatile legacy_u16 *)0xff0014 = state.game_frame;
    *(volatile legacy_u16 *)0xc00004 = 0x9c01;
    while (state.game_frame < gameconfig.game_recordedframes) {
        *(volatile legacy_u16 *)0xc00004 = 0x9c02;
        update_gamestate_silent();
        *(volatile legacy_u16 *)0xc00004 = 0x9c03;
        gamestate_serialize(serialized, &state);
        *(volatile legacy_u16 *)0xff0014 = state.game_frame;
        *(volatile legacy_u16 *)0xc00004 = 0x9c01;
    }
#else
    update_gamestate_silent();
#endif
    *(volatile legacy_u32 *)0xff0000 = 0x53565021;
    for (;;) {
    }
}
