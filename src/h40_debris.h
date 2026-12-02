#ifndef STUNTS_H40_DEBRIS_H
#define STUNTS_H40_DEBRIS_H

#include "engine/geometry.h"

enum { DEBRIS_PLAYER = 0, DEBRIS_OPPONENT = 1, DEBRIS_SIGN_BASE = 2,
       DEBRIS_OPPONENT_PAINT = 0x80 };

typedef struct {
    Vec3 position;
    u16 yaw;
    s16 pitch, roll;
    u8 shape;
} DebrisPose;

/* Returns the next cursor, or zero once this owner has no more fragments. */
u16 simulation_debris_next(u16 cursor, u16 owner, const Vec3 *sign, DebrisPose *pose);

#endif
