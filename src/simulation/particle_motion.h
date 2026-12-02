#ifndef STUNTS_PARTICLE_MOTION_H
#define STUNTS_PARTICLE_MOTION_H

#include "math/math.h"

enum { PARTICLE_PENDING_STEP = 0x10, PARTICLE_GRAVITY_STEP = 19,
       PARTICLE_ROTATION_STEP = 16 };

static inline legacy_s16 particle_drift_product(legacy_s16 speed, legacy_s16 trig)
{
    /* The original matrix multiply keeps product bits 14..29. */
    legacy_s32 value;
    __asm__("muls.w %2,%0\n add.l %0,%0\n add.l %0,%0\n swap %0"
            : "=&d"(value) : "0"((legacy_s32)speed), "dm"(trig) : "cc");
    return (legacy_s16)value;
}

#endif
