#include "externs.h"
#include "gamestate.h"
#include "simulation.h"
#include "audio.h"
#include "initial.h"
static u16 controls;
#ifdef PLAY_AUDIO
void simulation_audio_state(AudioCarState *sound) {
    sound->rpm = state.playerstate.car_currpm;
    sound->speed = state.playerstate.car_actual_speed;
    sound->flags = state.playerstate.car_sound_flags;
    sound->crash = state.playerstate.car_crashBmpFlag;
}
#endif
void simulation_input(u16 input) {
    controls = input;
}
#ifdef LIVE_INPUT
legacy_s16 extended_gamestep_input(legacy_s8 *input, legacy_s16 checkpoints) {
    (void)checkpoints;
    *input = (legacy_s8)controls;
    return 1;
}
#endif
void simulation_step(void) {
    update_gamestate_silent();
}
u16 simulation_frame(void) {
    return (u16)state.game_frame;
}
u16 simulation_rate(void) {
    return framespersec;
}
void simulation_pose(SimulationPose *pose) {
    u16 i;
    pose->x = (s16)(state.playerstate.car_position.lx >> 6);
    pose->y = (s16)(state.playerstate.car_position.ly >> 6);
    pose->z = (s16)(state.playerstate.car_position.lz >> 6);
    pose->yaw = state.playerstate.car_rotate.x;
    pose->pitch = state.playerstate.car_rotate.y;
    pose->roll = state.playerstate.car_rotate.z;
    pose->speed = state.playerstate.car_actual_speed;
    pose->gear = state.playerstate.car_current_gear;
    pose->crash = state.playerstate.car_crashBmpFlag;
    pose->fraction_x = state.playerstate.car_position.lx & 63;
    pose->fraction_z = state.playerstate.car_position.lz & 63;
    pose->surface = 0;
    pose->wheels.steering = state.playerstate.car_steeringAngle;
    for (i = 0; i < 4; i++) {
        pose->wheels.suspension[i] = state.playerstate.car_suspension_deflection[i];
        pose->surface |= state.playerstate.car_surfaceWhl[i] != CAR_SURFACE_GRASS;
        pose->wheel_coords[i * 3] = simd_player.wheel_coords[i].x;
        pose->wheel_coords[i * 3 + 1] = simd_player.wheel_coords[i].y;
        pose->wheel_coords[i * 3 + 2] = simd_player.wheel_coords[i].z;
    }
}
