/* On H40 the SVP consumes the posed mesh from cartridge RAM. Only the
   mutable wheel controls need a 68000 copy, indexed in wheel order. */
typedef struct {
    WheelPoseCache cache;
    Vec3 controls[CAR_WHEELS * WHEEL_CONTROLS];
} VehiclePose;

static __attribute__((noinline)) void vehicle_pose(Mesh *mesh, VehiclePose *vehicle,
    const WheelRig *rig, const WheelPose *pose, u16 fresh) {
    volatile u16 *dst = (volatile u16 *)(0x300000UL + (u32)mesh->vertex_dram * 2);
    if (fresh) {
        vehicle->cache.valid = 0;
        volatile u16 *out = dst;
        const Vec3 *vertex = mesh->vertices;
        for (u16 i = 0; i < mesh->vertex_count; ++i, ++vertex) {
            *out++ = vertex->x;
            *out++ = vertex->y;
            *out++ = vertex->z;
        }
        for (u16 i = 0; i < CAR_WHEELS * WHEEL_CONTROLS; ++i)
            vehicle->controls[i] = mesh->vertices[rig->index[i]];
    }
    u16 changed = wheel_pose_update(vehicle->controls, rig, pose, &vehicle->cache);
    const Vec3 *control = vehicle->controls;
    const u16 *index = rig->index;
    for (; changed; changed >>= 1) {
        if (changed & 1) {
            for (u16 j = 0; j < WHEEL_CONTROLS; ++j) {
                volatile u16 *out = dst + index[j] * 3;
                *out++ = control[j].x;
                *out++ = control[j].y;
                *out = control[j].z;
            }
        }
        control += WHEEL_CONTROLS;
        index += WHEEL_CONTROLS;
    }
}
