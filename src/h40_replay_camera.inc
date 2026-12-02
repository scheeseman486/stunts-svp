/* DOS frame/frame_camera.c and replay/replay_viewer.c, using the native
   simulation's car and camera states with the SVP renderer's angle signs. */
#include "h40_replay_camera.h"
#include "camera.h"
#include "pad.h"
#include "track/track_collision.h"
#include "track/track_objects.h"
#include "wheel_transform.h"

enum {
    CAMERA_EYE_CLEARANCE = 6, CAMERA_DIRECTION_LENGTH = 16384,
    CAMERA_TRACKSIDE_HEIGHT = 90, CAMERA_PLANE_CLEARANCE = 12,
    CAMERA_TARGET_HEIGHT = 50, CAMERA_MIN_DISTANCE = 120,
    CAMERA_MAX_DISTANCE = 1500, CAMERA_MAX_TRACK_HEIGHT = 900
};

const ReplayCamera *active_replay_camera;

void replay_camera_reset(ReplayCamera *camera) {
    *camera = (ReplayCamera){REPLAY_VIEW_CAR, CUSTOM_CAMERA_INITIAL_DISTANCE,
        CUSTOM_CAMERA_INITIAL_ELEVATION_ANGLE, CUSTOM_CAMERA_INITIAL_AZIMUTH_ANGLE, 0};
}

u16 replay_camera_adjust(ReplayCamera *camera, u16 buttons) {
    s16 azimuth = camera->azimuth, elevation = camera->elevation;
    s16 distance = camera->distance, height = camera->track_height;
    if (camera->mode == REPLAY_VIEW_CUSTOM) {
        if (buttons & PAD_LEFT) azimuth = (azimuth-CAMERA_ANGLE_STEP)&ANGLE_MASK;
        if (buttons & PAD_RIGHT) azimuth = (azimuth+CAMERA_ANGLE_STEP)&ANGLE_MASK;
        if ((buttons & PAD_UP) && elevation+CAMERA_ANGLE_STEP < CUSTOM_CAMERA_ELEVATION_LIMIT)
            elevation += CAMERA_ANGLE_STEP;
        if ((buttons & PAD_DOWN) && elevation-CAMERA_ANGLE_STEP > -CUSTOM_CAMERA_ELEVATION_LIMIT)
            elevation -= CAMERA_ANGLE_STEP;
        if ((buttons & PAD_A) && distance > CAMERA_MIN_DISTANCE) distance -= CAMERA_ZOOM_STEP;
        if ((buttons & PAD_B) && distance < CAMERA_MAX_DISTANCE) distance += CAMERA_ZOOM_STEP;
    } else if (camera->mode == REPLAY_VIEW_TRACKSIDE) {
        if ((buttons & PAD_A) && height < CAMERA_MAX_TRACK_HEIGHT) height += CAMERA_ZOOM_STEP;
        if ((buttons & PAD_B) && height > 0) height -= CAMERA_ZOOM_STEP;
    }
    if (azimuth == camera->azimuth && elevation == camera->elevation &&
        distance == camera->distance && height == camera->track_height) return 0;
    camera->azimuth = azimuth;
    camera->elevation = elevation;
    camera->distance = distance;
    camera->track_height = height;
    return 1;
}

static struct VECTOR camera_above_track(struct VECTOR position) {
    struct TRACK_COLLISION_SNAPSHOT collision;
    track_collision_capture(&collision);
    build_track_object(&position, &position);
    if (position.y < terrainHeight) position.y = terrainHeight;
    if (track_wall_collision_enabled) {
        s16 distance = plane_signed_distance(planindex, position.x, position.y, position.z);
        if (distance < CAMERA_PLANE_CLEARANCE) {
            /* The DOS camera passes a purely vertical motion to the wheel
               transform. Its intermediate heading cannot affect that motion. */
            struct VECTOR clearance = {0, CAMERA_PLANE_CLEARANCE-distance, 0};
            struct VECTOR shift;
            if (planindex == -1) {
                mat_mul_vector(&clearance, &car_to_world_rotation, &shift);
            } else {
                mat_mul_vector2(&clearance, &planptr[planindex].plane_rotation, &shift);
            }
            position.x += shift.x;
            position.y += shift.y;
            position.z += shift.z;
        }
    }
    track_collision_restore(&collision);
    return position;
}

void simulation_replay_camera(Camera *camera) {
    const ReplayCamera *replay = active_replay_camera;
    const struct CARSTATE *car = &state.playerstate;
    struct VECTOR at = {
        position_to_word(car->car_position.lx), position_to_word(car->car_position.ly),
        position_to_word(car->car_position.lz)
    };
    struct VECTOR position, offset;
    s16 roll = car->car_rotate.z & ANGLE_MASK;
    if (replay->mode == REPLAY_VIEW_CAR || replay->mode == REPLAY_VIEW_CUSTOM) {
        struct MATRIX *rotation = mat_rot_zxy(-car->car_rotate.z, -car->car_rotate.y,
                                             -car->car_rotate.x, MATRIX_ROTATION_ORDER_ZXY);
        if (replay->mode == REPLAY_VIEW_CAR) {
            offset = (struct VECTOR){0, simd_player.car_height-CAMERA_EYE_CLEARANCE, 0};
            mat_mul_vector(&offset, rotation, &position);
            camera->position = (Vec3){at.x+position.x, at.y+position.y, at.z+position.z};
            camera->yaw = -car->car_rotate.x;
            camera->pitch = -car->car_rotate.y;
            camera->roll = roll > 1 && roll < ANGLE_MASK ? -roll : 0;
            return;
        }
        offset = (struct VECTOR){0, 0, CAMERA_DIRECTION_LENGTH};
        mat_mul_vector(&offset, rotation, &position);
        rotation = mat_rot_zxy(0, -replay->elevation,
            polarAngle(position.x,position.z)-replay->azimuth, MATRIX_ROTATION_ORDER_ZXY);
        offset.z = replay->distance;
        mat_mul_vector(&offset, rotation, &position);
        position.x += at.x;
        position.y += at.y;
        position.z += at.z;
    } else {
        u16 index = (u8)state.game_trackside_camera_index[PLAYER_CAR_INDEX];
        position = state.game_follow_camera_position[PLAYER_CAR_INDEX];
        if (replay->mode == REPLAY_VIEW_TRACKSIDE && index < trackside_camera_count) {
            position = trackside_camera_positions[index];
            position.y += CAMERA_TRACKSIDE_HEIGHT+replay->track_height;
        }
    }
    position = camera_above_track(position);
    s16 dx = at.x-position.x, dz = at.z-position.z;
    camera->position = (Vec3){position.x, position.y, position.z};
    camera->yaw = polarAngle(dx,dz);
    camera->pitch = -polarAngle(at.y-position.y+CAMERA_TARGET_HEIGHT,polarRadius2D(dx,dz));
    camera->roll = 0;
}
