"""Phase the H40 particle integrator away from the opponent's 10 Hz tick."""


HALF_RATE_UPDATE = '''void update_crash_particles(void)
{
    legacy_u8 any_active = PARTICLE_SYSTEM_INACTIVE;
    /* The opponent takes its expensive physics step on even ticks. */
    legacy_u16 defer = !((legacy_u16)state.game_frame & 1U);
    legacy_s32 ground = state.playerstate.car_position.ly;
    for (legacy_u16 slot = 0; slot < GAMESTATE_PARTICLE_SLOT_COUNT; ++slot) {
        legacy_s16 speed = state.game_particle_forward_speed[slot];
        if (speed == PARTICLE_TIMER_INACTIVE)
            continue;

        legacy_u8 shape = state.game_particle_shape_index[slot];
        legacy_u8 *vertical = (legacy_u8 *)state.game_particle_vertical_speed + slot * LEGACY_WORD_BYTES;
        legacy_s16 velocity = (legacy_s16)(LEGACY_READ_U16_LE(vertical) - PARTICLE_GRAVITY_STEP);
        legacy_s32 y = state.game_particle_y[slot] + velocity;
        /* An even tick normally publishes only a pending pose. Check contact
           now so the next impact sees the original free slots and RNG use. */
        if (defer && y + ground >= 0) {
            state.game_particle_shape_index[slot] = shape | PARTICLE_PENDING_STEP;
            any_active = PARTICLE_SYSTEM_ACTIVE;
            continue;
        }

        legacy_u16 heading = state.game_particle_heading[slot];
        legacy_s32 dx = particle_drift_product(speed, sin_fast(heading));
        legacy_s32 dz = particle_drift_product(speed, cos_fast(heading));
        legacy_s16 spin = 0;
        /* A newly emitted particle has a clean shape byte and takes one
           step. A surviving deferred particle takes both steps here. */
        if (shape & PARTICLE_PENDING_STEP) {
            dx += dx;
            dz += dz;
            velocity -= PARTICLE_GRAVITY_STEP;
            y += velocity;
            spin = PARTICLE_ROTATION_STEP;
            state.game_particle_shape_index[slot] = shape & ~PARTICLE_PENDING_STEP;
        }
        state.game_particle_x[slot] += dx;
        state.game_particle_y[slot] = y;
        state.game_particle_z[slot] += dz;
        LEGACY_WRITE_U16_LE(vertical, velocity);
        if (y + ground < 0) {
            state.game_particle_forward_speed[slot] = PARTICLE_TIMER_INACTIVE;
        } else {
            any_active = PARTICLE_SYSTEM_ACTIVE;
            spin += PARTICLE_ROTATION_STEP;
        }
        state.game_particle_rotation_x[slot] += spin;
        state.game_particle_rotation_y[slot] += spin;
    }
    state.game_particles_active = any_active;
}
'''


def overlay(source):
    start = source.index('void update_crash_particles(void)\n')
    end = source.index('\nstatic void finish_crash_event(', start)
    for define in ('#define PARTICLE_GRAVITY_STEP 19\n', '#define PARTICLE_ROTATION_STEP 16\n'):
        assert source[:start].count(define) == 1, define
    head = source[:start]
    head = head.replace('#define PARTICLE_GRAVITY_STEP 19\n', '')
    head = head.replace('#define PARTICLE_ROTATION_STEP 16\n', '')
    return '#include "particle_motion.h"\n' + head + HALF_RATE_UPDATE + source[end:]
