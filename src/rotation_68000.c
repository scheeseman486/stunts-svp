/* Integer rotation shortcuts. Removing identity factors preserves each original
   matrix product's word truncation; the non-identity multiplication order stays
   Z*X*Y or Y*X*Z exactly as recovered. */
#include "math/math.h"
#include "rotation_sine.h"
legacy_s16 sin_fast(legacy_u16 angle) {
    return rotation_sine[angle & 1023];
}
legacy_s16 cos_fast(legacy_u16 angle) {
    return rotation_sine[(angle + 256) & 1023];
}
void mat_rot_x(struct MATRIX *matrix, legacy_s16 angle) {
    legacy_s16 c = cos_fast(angle), s = sin_fast(angle), *m = (legacy_s16 *)matrix;
    m[0] = 16384;
    m[1] = m[2] = m[3] = m[6] = 0;
    m[4] = m[8] = c;
    m[5] = s;
    m[7] = -s;
}
void mat_rot_y(struct MATRIX *matrix, legacy_s16 angle) {
    legacy_s16 c = cos_fast(angle), s = sin_fast(angle), *m = (legacy_s16 *)matrix;
    m[0] = m[8] = c;
    m[1] = m[3] = m[5] = m[7] = 0;
    m[2] = -s;
    m[4] = 16384;
    m[6] = s;
}
void mat_rot_z(struct MATRIX *matrix, legacy_s16 angle) {
    legacy_s16 c = cos_fast(angle), s = sin_fast(angle), *m = (legacy_s16 *)matrix;
    m[0] = m[4] = c;
    m[1] = s;
    m[3] = -s;
    m[2] = m[5] = m[6] = m[7] = 0;
    m[8] = 16384;
}
struct MATRIX *mat_rot_zxy(legacy_s16 z, legacy_s16 x, legacy_s16 y, legacy_s16 order) {
    static struct MATRIX axis[3], temp, result;
    legacy_s16 angles[3] = {z, x, y}, i, n = 0;
    if (order & 1) {
        angles[0] = y;
        angles[2] = z;
    }
    for (i = 0; i < 3; i++) {
        if (!(angles[i] & 1023))
            continue;
        if (i == 1)
            mat_rot_x(&axis[n], angles[i]);
        else if ((i == 0) == ((order & 1) == 0))
            mat_rot_z(&axis[n], angles[i]);
        else
            mat_rot_y(&axis[n], angles[i]);
        n++;
    }
    if (!n) {
        legacy_s16 *m = (legacy_s16 *)&result;
        for (i = 0; i < 9; i++)
            m[i] = (i % 4) == 0 ? 16384 : 0;
        return &result;
    }
    if (n == 1)
        return &axis[0];
    if (n == 2) {
        mat_multiply(&axis[0], &axis[1], &result);
        return &result;
    }
    mat_multiply(&axis[0], &axis[1], &temp);
    mat_multiply(&temp, &axis[2], &result);
    return &result;
}
