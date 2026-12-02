#ifndef STUNTS_H40_REPLAY_CAMERA_H
#define STUNTS_H40_REPLAY_CAMERA_H

#include "engine/geometry.h"

enum {
    REPLAY_VIEW_CAR, REPLAY_VIEW_FOLLOW, REPLAY_VIEW_CUSTOM, REPLAY_VIEW_TRACKSIDE,
    REPLAY_VIEW_BEHIND, REPLAY_VIEW_COUNT
};

typedef struct {
    u16 mode;
    s16 distance, elevation, azimuth, track_height;
} ReplayCamera;

extern const ReplayCamera *active_replay_camera;
void replay_camera_reset(ReplayCamera *camera);
u16 replay_camera_adjust(ReplayCamera *camera, u16 buttons);
void simulation_replay_camera(Camera *camera);

#endif
