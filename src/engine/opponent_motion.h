#ifndef STUNTS_OPPONENT_MOTION_H
#define STUNTS_OPPONENT_MOTION_H
#include "types.h"

/* A read-only view of the original car_previous_position, with render gates. */
typedef struct {
    s32 x, y, z;
    u16 crash, valid;
} OpponentMotion;

static __inline__ u16 opponent_motion_near(s32 a, s32 b) {
    /* Unsigned distance also rejects signed-coordinate overflow/teleports.
       One tile per 100 ms is well beyond ordinary car movement. */
    u32 distance = a > b ? (u32)a - (u32)b : (u32)b - (u32)a;
    return distance <= 65536UL;
}

static __inline__ void opponent_motion_position(const OpponentMotion *history, u16 tick,
                                                 u16 crash, s32 *x, s32 *y, s32 *z) {
    if ((tick & 1) || !history->valid || crash != history->crash)
        return;
    if (!opponent_motion_near(*x, history->x) || !opponent_motion_near(*y, history->y) ||
        !opponent_motion_near(*z, history->z))
        return;
    /* The distance checks make these differences safe signed longs. On even
       ticks show the midpoint; on odd ticks show the current 10 Hz sample.
       Both phases therefore present the opponent at a fixed 50 ms delay. */
    *x = history->x + ((*x - history->x) >> 1);
    *y = history->y + ((*y - history->y) >> 1);
    *z = history->z + ((*z - history->z) >> 1);
}
#endif
