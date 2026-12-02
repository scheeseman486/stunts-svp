#include "h40_debris.h"

static u16 visible_debris(const Vec3 *p, s16 radius) {
    s16 dx = p->x - camera.position.x, dy = p->y - camera.position.y;
    s16 dz = p->z - camera.position.z;
    s16 forward = product(dx, sy) + product(dz, cy);
    s16 depth = product(forward, cp) - product(dy, sp);
    if (depth + radius < 12 || depth - radius > 2560)
        return 0;

    /* Fragment centres are unique. Keep the same frustum and truncation
       as the world culler without looking them up in the tile-centre cache. */
    radius += rolled_view ? 4 : 0;
    s16 far = depth + radius;
    s16 x = product(dx, cy) - product(dz, sy);
    s16 side = (x < 0 ? -x : x) - radius;
    if ((side > 0 || far < 0) && (s32)side * 168 > (s32)far * (rolled_view ? cull_width : 128))
        return 0;
    s16 y = product(dy, cp) + product(forward, sp);
    side = (y < 0 ? -y : y) - radius;
    return (side <= 0 && far >= 0) || (s32)side * 168 <= (s32)far * (rolled_view ? cull_height : 80);
}

static void scene_debris(u16 owner, const Vec3 *sign) {
    const u8 *meshes = sign ? sign_debris_meshes : car_debris_meshes[
        owner == DEBRIS_PLAYER ? menu_car_index : menu_state.opponent_car];
    u16 flags = 1;
    if (owner == DEBRIS_OPPONENT)
        flags |= DEBRIS_OPPONENT_PAINT;

    u16 cursor = 0;
    DebrisPose pose;
    while (object_count < MAX_INSTANCES &&
           (cursor = simulation_debris_next(cursor, owner, sign, &pose))) {
        u16 id = meshes[pose.shape];
        if (!visible_debris(&pose.position, track_radii[id]))
            continue;
        object_tile[object_count] = current_tile;
        objects[object_count++] = (Instance){
            track_meshes[id], pose.position, pose.yaw, 256, pose.pitch, pose.roll,
            (u16)((id << 8) | flags)
        };
    }
}
