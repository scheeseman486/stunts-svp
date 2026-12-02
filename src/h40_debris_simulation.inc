#include "h40_debris.h"
#include "simulation/particle_motion.h"

u16 simulation_debris_next(u16 cursor, u16 owner, const Vec3 *sign, DebrisPose *pose) {
    if (!state.game_particles_active)
        return 0;
    for (u16 i = cursor; i < GAMESTATE_PARTICLE_SLOT_COUNT; ++i) {
        s16 speed = state.game_particle_forward_speed[i];
        if (!speed || state.game_particle_owner[i] != owner)
            continue;
        s32 x = state.game_particle_x[i], y = state.game_particle_y[i], z = state.game_particle_z[i];
        s16 heading = state.game_particle_heading[i], spin = 0;
        u8 shape = state.game_particle_shape_index[i];
        if (shape & PARTICLE_PENDING_STEP) {
            /* Recreate the intervening pose from the last committed sample.
               Contact was checked at this same tick by the simulation. */
            const legacy_u8 *vertical = (const legacy_u8 *)state.game_particle_vertical_speed + i * LEGACY_WORD_BYTES;
            x += particle_drift_product(speed, scene_sine[heading & 1023]);
            z += particle_drift_product(speed, scene_sine[(heading + 256) & 1023]);
            y += (s16)(LEGACY_READ_U16_LE(vertical) - PARTICLE_GRAVITY_STEP);
            spin = PARTICLE_ROTATION_STEP;
        }
        if (sign) {
            pose->position.x = sign->x + (x >> 6);
            pose->position.y = sign->y + (y >> 6);
            pose->position.z = sign->z + (z >> 6);
        } else {
            const struct CARSTATE *car = owner == DEBRIS_PLAYER ? &state.playerstate : &state.opponentstate;
            /* The target compiler uses ASR for signed right shifts. Keep
               the 32-bit wrapped sum before converting to world units. */
            pose->position.x = (s32)((u32)car->car_position.lx + (u32)x) >> 6;
            pose->position.y = (s32)((u32)car->car_position.ly + (u32)y) >> 6;
            pose->position.z = (s32)((u32)car->car_position.lz + (u32)z) >> 6;
        }
        pose->yaw = -heading;
        pose->pitch = -(state.game_particle_rotation_y[i] + spin);
        pose->roll = -(state.game_particle_rotation_x[i] + spin);
        pose->shape = shape & 3;
        return i + 1;
    }
    return 0;
}
