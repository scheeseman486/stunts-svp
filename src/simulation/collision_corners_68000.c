/* Exact four-corner transform for the nonaliasing local array in
   car_collision_boxes_overlap. Matrix construction and collision tests remain
   in the recovered source. The four vectors are (+/-extent,0,+/-radius).
   Reuse each of the six products, with the original per-product Q14 floor. */
#include "math/math.h"

static inline legacy_s16 product_pair(legacy_s16 coefficient, legacy_s16 extent,
                                       legacy_s16 *negative) {
    legacy_s32 p;
#ifdef __m68k__
    __asm__("muls.w %2,%0" : "=&d"(p) : "0"((legacy_s32)coefficient), "dm"(extent) : "cc");
    legacy_u16 fraction = (legacy_u16)p & 0x3fff;
    __asm__("add.l %0,%0\n add.l %0,%0\n swap %0" : "+d"(p) :: "cc");
    legacy_s16 positive = (legacy_s16)p;
#else
    p = (legacy_s32)coefficient * extent;
    legacy_u16 fraction = (legacy_u16)p & 0x3fff;
    legacy_s16 positive = (legacy_s16)(p >> 14);
#endif
    /* Negating -32768 wraps to itself in the original local vector. Otherwise
       floor(-p/16384) = -floor(p/16384) - (remainder != 0). */
    *negative = extent == (legacy_s16)-32768 ? positive :
        (legacy_s16)(-(legacy_u16)positive - (fraction != 0));
    return positive;
}

void collision_transform_corners(const struct MATRIX *matrix,
                                  const struct VECTOR *position,
                                  legacy_s16 extent, legacy_s16 radius,
                                  struct VECTOR *corners) {
    const legacy_s16 *m = (const legacy_s16 *)matrix;
    const legacy_s16 *p = (const legacy_s16 *)position;
    legacy_s16 *d = (legacy_s16 *)corners;
    for (legacy_u16 row = 0; row < 3; row++) {
        legacy_s16 nx, nz;
        legacy_s16 px = product_pair(m[row], extent, &nx);
        legacy_s16 pz = product_pair(m[row + 6], radius, &nz);
        d[row] = (legacy_s16)((legacy_u16)p[row] + nx + pz);
        d[row + 3] = (legacy_s16)((legacy_u16)p[row] + px + pz);
        d[row + 6] = (legacy_s16)((legacy_u16)p[row] + px + nz);
        d[row + 9] = (legacy_s16)((legacy_u16)p[row] + nx + nz);
    }
}
