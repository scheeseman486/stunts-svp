#ifndef STUNTS_WHEEL_POSE_H
#define STUNTS_WHEEL_POSE_H
#include "geometry.h"
#define CAR_WHEELS 4
#define WHEEL_CONTROLS 6
typedef struct {
    s16 steering, suspension[CAR_WHEELS];
} WheelPose;
typedef struct {
    Vec3 centers[2], base[24];
    u16 index[24];
    const s16 *sine_quarter;
    u16 dram;
} WheelRig;
typedef struct {
    s16 steering, height[CAR_WHEELS];
    u16 valid;
} WheelPoseCache;
static __inline__ s16 wheel_pose_sine(const s16 *table, u16 angle) {
    u16 a = angle & 255;
    switch ((angle >> 8) & 3) {
    case 0:
        return table[a];
    case 1:
        return table[256 - a];
    case 2:
        return -table[a];
    default:
        return -table[256 - a];
    }
}
static __inline__ s16 wheel_pose_scale(s16 a, s16 b) {
    return (s16)(((s32)a * b + 8192) >> 14);
}
static __inline__ s16 wheel_pose_height(s16 value) {
    s16 magnitude = value < 0 ? (s16)-value : value;
    s16 height = magnitude >> 6;
    return value < 0 ? (s16)-height : height;
}
/* Recovered shape3d_update_car_wheel_vertices. A cold cache deliberately builds
   a canonical pose, including zero steer, so captures need no render history.
   Subsequent calls preserve the original changed-steer/quantized-height cache. */
static __inline__ u16 wheel_pose_update(Vec3 *vertices, const WheelRig *rig, const WheelPose *pose,
                                        WheelPoseCache *cache) {
    u16 dirty = 0;
    if (!cache->valid || cache->steering != pose->steering) {
        u16 angle = (u16)(pose->steering >> 1);
        s16 sine = wheel_pose_sine(rig->sine_quarter, angle);
        s16 cosine = wheel_pose_sine(rig->sine_quarter, angle + 256);
        for (u16 i = 0; i < 12; i++) {
            const Vec3 *b = rig->base + i, *c = rig->centers + i / 6;
            Vec3 *v = vertices + rig->index[i];
            v->x =
                (s16)((s16)(c->x + wheel_pose_scale(b->z, sine)) + wheel_pose_scale(b->x, cosine));
            v->z =
                (s16)((s16)(c->z + wheel_pose_scale(b->x, sine)) + wheel_pose_scale(b->z, cosine));
        }
        cache->steering = pose->steering;
        dirty = 3;
    }
    for (u16 w = 0; w < CAR_WHEELS; w++) {
        s16 height = wheel_pose_height(pose->suspension[w]);
        if (!cache->valid || cache->height[w] != height) {
            for (u16 j = 0; j < WHEEL_CONTROLS; j++) {
                u16 i = w * WHEEL_CONTROLS + j;
                vertices[rig->index[i]].y = (s16)(rig->base[i].y - height);
            }
            cache->height[w] = height;
            dirty |= 1 << w;
        }
    }
    cache->valid = 1;
    return dirty;
}
#endif
