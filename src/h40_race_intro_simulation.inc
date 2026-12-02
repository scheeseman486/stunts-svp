/* Set up the DOS waiting phase, then let gamestep own door movement,
   the acceleration limit, the braking point and the end of auto-drive. */
#include "math/math.h"
#include "replay/replay.h"

void simulation_race_intro_begin(void) {
    s16 x=sin_fast(track_angle), z=cos_fast(track_angle);
    s16 center_x=track_column_centers[start_finish_column];
    s16 center_z=track_row_centers[start_finish_row];
    race_intro_origin=(Vec3){
        center_x+multiply_and_scale(z,36)-multiply_and_scale(x,438),
        hillHeightConsts[hillFlag],
        center_z-multiply_and_scale(x,36)-multiply_and_scale(z,438)
    };
    state.game_inputmode=GAME_INPUT_MODE_WAITING;
    race_start_sequence_state=RACE_START_SEQUENCE_FLAG_ANIMATION;
    start_flag_animation=0;
    state.playerstate.car_position.lx+=(s32)multiply_and_scale(x,-240)*64;
    state.playerstate.car_position.lz+=(s32)multiply_and_scale(z,-240)*64;
    state.playerstate.car_position.ly+=1408;
    simulation_input(0);
}

u16 simulation_race_intro_step(void) {
    u8 mode=game_replay_mode;
    game_replay_mode=REPLAY_MODE_PAUSED;
    update_gamestate_silent();
    game_replay_mode=mode;
    /* Damaged or unusual start pieces can block the original auto-drive.
       Keep that failure local to the presentation. */
    return race_start_sequence_state==RACE_START_SEQUENCE_INACTIVE ||
        state.game_end_event || (u16)state.game_frame>=10*framespersec;
}

u16 simulation_race_intro_angle(void) {
    return (u16)start_flag_animation;
}
