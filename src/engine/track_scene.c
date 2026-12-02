/* Classic Stunts tile/object painter hierarchy; see renderer-ordering.md. */
#include "scene.h"
#include "play_camera.h"
#ifdef SVP_GEOMETRY
#include "svp_geometry.h"
#endif
#ifdef ROAD_MODELS_HEADER
#include ROAD_MODELS_HEADER
#else
#include "models.h"
#endif
#include "track.h"
#include "wheel_rig.h"
#ifdef SCENE_TRACE
#include <stdio.h>
#define TRACE(...) fprintf(stderr, __VA_ARGS__)
static const Mesh *trace_road;
static s16 trace_c, trace_s;
#else
#define TRACE(...) ((void)0)
#endif
#ifdef LIVE_SIMULATION
#include "simulation/simulation.h"
#endif
static Instance objects[MAX_INSTANCES];
static Mesh posed_meshes[2];
static Vec3 posed_high[TRACK_HIGH_VERTEX_COUNT], posed_chase[TRACK_CHASE_VERTEX_COUNT];
static WheelPoseCache pose_cache[2];
static WheelPose current_wheel_pose;
static __attribute__((noinline)) const Mesh *posed_car(u16 id) {
    u16 slot = id == TRACK_CAR_HIGH ? 0 : 1;
    const WheelRig *rig = slot ? &track_chase_rig : &track_high_rig;
    Vec3 *vertices = slot ? posed_chase : posed_high;
    Mesh *mesh = posed_meshes + slot;
    u16 fresh = mesh->vertex_count == 0, changed;
    if (fresh) {
        *mesh = *track_meshes[id];
        for (u16 i = 0; i < mesh->vertex_count; i++)
            vertices[i] = mesh->vertices[i];
        mesh->vertices = vertices;
        mesh->vertex_dram = rig->dram;
    }
    changed = wheel_pose_update(vertices, rig, &current_wheel_pose, pose_cache + slot);
#ifdef SVP_GEOMETRY
    if (fresh) {
        volatile u16 *target = (volatile u16 *)(0x300000UL + (u32)rig->dram * 2);
        for (u16 i = 0; i < mesh->vertex_count; i++) {
            *target++ = vertices[i].x;
            *target++ = vertices[i].y;
            *target++ = vertices[i].z;
        }
    } else if (changed) {
        for (u16 w = 0; w < CAR_WHEELS; w++)
            if (changed & (1 << w))
                for (u16 j = 0; j < WHEEL_CONTROLS; j++) {
                    u16 index = rig->index[w * WHEEL_CONTROLS + j];
                    volatile u16 *target =
                        (volatile u16 *)(0x300000UL + (u32)(rig->dram + index * 3) * 2);
                    *target++ = vertices[index].x;
                    *target++ = vertices[index].y;
                    *target = vertices[index].z;
                }
    }
#else
    (void)changed;
#endif
    return mesh;
}
static u16 car_mesh(const Mesh *mesh) {
    return mesh == track_meshes[TRACK_CAR_HIGH] || mesh == track_meshes[TRACK_CAR_LOW] ||
           mesh == track_meshes[TRACK_CAR_CHASE] || mesh == posed_meshes ||
           mesh == posed_meshes + 1;
}
static u16 object_count, scene_overflow;
u16 scene_lod, scene_attempts;
static u8 object_tile[MAX_INSTANCES], current_tile;
u16 scene_plan, scene_requested_faces, scene_admitted_faces;
u16 scene_requested_instances, scene_retained_instances, scene_reduced_instances, scene_omitted_instances;
static Camera camera;
#ifdef PLAY_CAMERA
u16 scene_first_person, scene_camera_snapshot;
#endif
static s16 cy, sy, cp, sp;
static u16 rolled_view;
static s16 cull_width, cull_height;
/* Bounding rectangle of the rolled screen in the unrolled camera axes.
   This conservative cone costs four multiplies once per camera, not four
   per attempted instance. Level cameras retain the original constant bounds. */
static void culling_prepare(void) {
    rolled_view = (camera.roll & 1023) != 0;
    if (rolled_view) {
        s16 cr = scene_sine[(camera.roll + 256) & 1023];
        s16 sr = scene_sine[camera.roll & 1023];
        if (cr < 0)
            cr = -cr;
        if (sr < 0)
            sr = -sr;
        cull_width = ((s32)cr * 128 + (s32)sr * 80 + 16383) >> 14;
        cull_height = ((s32)sr * 128 + (s32)cr * 80 + 16383) >> 14;
    }
}
typedef struct {
    s16 column, row;
    u16 element, terrain, marker, detail;
} Tile;
static Tile tiles[23];
/* PERIMETER_FENCE_BEGIN */
#if defined(TRACK_FENCE_METADATA) && !defined(PERIMETER_FENCE_REFERENCE)
/* Cache only footprint bits. Opaque duplicate (0,0) fence submissions in
   DOS's column-offset table do not need a second transform/raster pass. */
static u8 fence_masks[23];
static u16 fence_tile_mask(s16 c, s16 r, u16 multi) {
    u16 mask = 0;
    for (u16 k = 0; k < 4; k++) {
        if (((k & 1) && !(multi & 2)) || ((k & 2) && !(multi & 1)))
            continue;
        s16 x = c + (k & 1), z = r - (k >> 1);
        if (x >= 0 && x < 30 && z >= 0 && z < 30 &&
            (x == 0 || x == 29 || z == 0 || z == 29))
            mask |= 1 << k;
    }
    return mask;
}
#endif /* PERIMETER_FENCE */
/* PERIMETER_FENCE_END */
#ifndef SCENE_NO_GRID_CACHE
/* The selected grid footprint changes only at a cell/heading-sector boundary.
   Keep immutable world instances for low/high detail and both animation phases.
   Admission and painter insertion always copy from these templates. */
typedef struct {
    Instance terrain, road[4], overlay[4];
    u16 multi;
} TileGeometry;
static TileGeometry tile_geometry[23];
static u16 grid_valid, grid_sector;
static s16 grid_column, grid_row;
static const u8 *grid_elements, *grid_terrain;
void scene_invalidate_grid(void) { grid_valid = 0; }
static void build_tile_templates(void);
typedef struct {
    Vec3 position;
    s16 forward, depth, x, y;
    u16 valid;
} ViewCenter;
static ViewCenter view_centers[3];
static u16 view_center_count;
/* Terrain heights repeat across the grid. These exact camera-relative products
   are refreshed once per snapshot; other heights use the original arithmetic. */
static s16 ground_sp, ground_cp, hill_sp, hill_cp;
#else
void scene_invalidate_grid(void) {}
#endif
static Instance local_objects[4];
static s16 local_depth[4];
static u16 local_count;
static s16 product(s16 a, s16 b) {
#ifdef __m68k__
/* SCENE_CPU_BEGIN */
#ifndef SCENE_CPU_REFERENCE
    /* Exact zero/unit Q14 coefficients are common in camera and car axes.
       Every other signed word retains the general MULS path below. */
    if (!(b & 16383)) {
        if (!b) return 0;
        if (b == 16384) return a;
        if (b == -16384) return (s16)-a;
    }
#else /* SCENE_CPU_REFERENCE */

#endif /* SCENE_CPU_REFERENCE */
/* SCENE_CPU_END */
    s32 value;
    /* Only Q14 bits 14..29 survive the signed-word result. Two shifts toward
       SWAP are cheaper than fourteen arithmetic shifts on a plain 68000. */
    __asm__("muls.w %2,%0\n add.l %0,%0\n add.l %0,%0\n swap %0"
            : "=&d"(value) : "0"((s32)a), "dm"(b) : "cc");
    return (s16)value;
#else
    return ((s32)a * b) >> 14;
#endif
}
#ifndef SCENE_NO_GRID_CACHE
static ViewCenter *view_center(const Vec3 *p) {
    u16 i;
    for (i = 0; i < view_center_count; i++) {
        ViewCenter *v = view_centers + i;
        if (v->position.x == p->x && v->position.y == p->y && v->position.z == p->z)
            return v;
    }
    /* A cell has terrain, a shared road/overlay centre and the player. The
       bounded replacement also supports the later LOD-recovery depth walk. */
    if (i == 3)
        i = 0;
    else
        view_center_count++;
    ViewCenter *v = view_centers + i;
    v->position = *p;
    s16 dx = p->x - camera.position.x, dz = p->z - camera.position.z;
    s16 vertical_sp;
    v->forward = product(dx, sy) + product(dz, cy);
    v->x = product(dx, cy) - product(dz, sy);
    if (!p->y) {
        vertical_sp = ground_sp;
        v->y = ground_cp;
    } else if (p->y == 450) {
        vertical_sp = hill_sp;
        v->y = hill_cp;
    } else {
        s16 dy = p->y - camera.position.y;
        vertical_sp = product(dy, sp);
        v->y = product(dy, cp);
    }
    v->depth = -vertical_sp + product(v->forward, cp);
    v->valid = 1;
    return v;
}
#endif
static s16 view_depth(const Vec3 *p) {
#ifndef SCENE_NO_GRID_CACHE
    return view_center(p)->depth;
#else
    s16 forward = product(p->x - camera.position.x, sy) + product(p->z - camera.position.z, cy);
    return -product(p->y - camera.position.y, sp) + product(forward, cp);
#endif
}
static __attribute__((noinline)) u16 visible_instance(const Instance *o, s16 radius) {
    s16 x, y, z;
#ifndef SCENE_NO_GRID_CACHE
    ViewCenter *v = view_center(&o->position);
    z = v->depth;
#else
    s16 dx = o->position.x - camera.position.x, dy = o->position.y - camera.position.y,
        dz = o->position.z - camera.position.z;
    s16 forward = product(dx, sy) + product(dz, cy);
    z = -product(dy, sp) + product(forward, cp);
#endif
    if (z + radius < 64 || z - radius > 2560)
        return 0;
#ifndef SCENE_NO_GRID_CACHE
    x = v->x;
#else
    x = product(dx, cy) - product(dz, sy);
#endif
    if (rolled_view) {
        /* Preserve the original margin and exact separately truncated centre. */
        radius += 4;
        if ((s32)((x < 0 ? -x : x) - radius) * 168 > (s32)(z + radius) * cull_width)
            return 0;
    } else if ((s32)((x < 0 ? -x : x) - radius) * 168 > (s32)(z + radius) * 128)
        return 0;
#ifndef SCENE_NO_GRID_CACHE
    if (!(v->valid & 2)) {
        v->y += product(v->forward, sp);
        v->valid |= 2;
    }
    y = v->y;
#else
    y = product(dy, cp) + product(forward, sp);
#endif
    if (rolled_view) {
        if ((s32)((y < 0 ? -y : y) - radius) * 168 > (s32)(z + radius) * cull_height)
            return 0;
    } else if ((s32)((y < 0 ? -y : y) - radius) * 168 > (s32)(z + radius) * 80)
        return 0;
    return 1;
}
static void submit(const Instance *o) {
    u16 id;
    if (!o->mesh)
        return;
#ifdef SCENE_TRACE
    u16 car = car_mesh(o->mesh);
    if (car || o->mesh == trace_road)
        TRACE("ordered %d %d %u\n", trace_c, trace_s, car);
#endif
#ifdef SCENE_CAR_ONLY
    if (!car_mesh(o->mesh))
        return;
#endif
#ifdef SCENE_WORLD_ONLY
    if (car_mesh(o->mesh))
        return;
#endif
#ifdef PLAY_CAMERA
    if (scene_camera_snapshot && car_mesh(o->mesh))
        return;
#endif
    /* Keep the existing bounded view volume; sorting is independent of culling. */
    /* model() carries the already-known index in its track-private flag byte.
       Avoid a ROM pointer-table walk for every attempted object submission. */
    id = o->flags >> 8;
    if (id >= sizeof(track_meshes) / sizeof(track_meshes[0]) ||
        (track_meshes[id] != o->mesh && !(id == TRACK_CAR_HIGH && o->mesh == posed_meshes) &&
         !(id == TRACK_CAR_CHASE && o->mesh == posed_meshes + 1))) {
        scene_overflow = 1;
        return;
    }
    s16 radius = track_radii[id];
    if (id == TRACK_CAR_HIGH || id == TRACK_CAR_CHASE)
        radius += 520; /* Covers signed 16-bit suspension inputs, including -32768. */
    if (!visible_instance(o, radius))
        return;
    if (object_count == MAX_INSTANCES) {
        scene_overflow = 1;
        return;
    }
    object_tile[object_count] = current_tile;
    objects[object_count++] = *o;
}
/* Write into caller-owned storage. This avoids repeatedly passing and
   returning twenty-byte objects through the 68000 stack on the hot tile walk. */
static __inline__ __attribute__((always_inline)) void model(Instance *o, u16 id, const Vec3 *p,
                                                          u16 yaw, u16 flags) {
    *o = (Instance){0, *p, yaw, 256, 0, 0, flags};
    if (id == 65535)
        return;
    if (id >= sizeof(track_meshes) / sizeof(track_meshes[0]) || id >= 256 || flags >= 256) {
        scene_overflow = 1;
        return;
    }
    o->mesh = id == TRACK_CAR_HIGH || id == TRACK_CAR_CHASE ? posed_car(id) : track_meshes[id];
    o->flags |= id << 8;
}
static void local_add(const Instance *o, s16 bias) {
    if (!o->mesh)
        return;
    if (local_count == 4) {
        scene_overflow = 1;
        return;
    }
    local_depth[local_count] = view_depth(&o->position) + bias;
    local_objects[local_count++] = *o;
}
/* PERIMETER_FENCE_BEGIN */
#if defined(TRACK_FENCE_METADATA) && !defined(PERIMETER_FENCE_REFERENCE)
static void fence_submit(const Tile *tile, u16 mask) {
    /* Original frame.c/seg003: straight shapes at even indices, L-shaped
       corners at odd indices. Our world row is 29 minus DOS's south index. */
    static const s8 edge[3][3] = {{7,5,6},{1,3,2},{0,4,-1}};
    for (u16 k = 0; mask; k++, mask >>= 1) {
        if (!(mask & 1)) continue;
        s16 c = tile->column + (k & 1), r = tile->row - (k >> 1);
        u16 east = c == 0 ? 0 : c == 29 ? 1 : 2;
        u16 south = r == 29 ? 0 : r == 0 ? 1 : 2;
        s16 index = edge[east][south];
        if (index < 0) continue;
        Vec3 p = {c * 1024 + 512, 0, r * 1024 + 512};
        Instance fence;
        model(&fence, track_fence_meshes[index & 1][tile->detail != 0], &p,
              (index >> 1) << 8, 5);
        submit(&fence);
    }
}
#endif /* PERIMETER_FENCE */
/* PERIMETER_FENCE_END */
static void local_draw(void) {
    /* Sort only indices: keep the same gap sequence, strict comparison and
       source order without repeatedly copying twenty-byte instances. */
    u16 order[4];
    s16 gap, index, counter;
    for (counter = 0; counter < (s16)local_count; counter++)
        order[counter] = counter;
    for (gap = local_count / 2; gap > 0; gap /= 2)
        for (counter = gap; counter < (s16)local_count; counter++)
            for (index = counter - gap;
                 index >= 0 && local_depth[order[index + gap]] > local_depth[order[index]];
                 index -= gap) {
                u16 swap = order[index];
                order[index] = order[index + gap];
                order[index + gap] = swap;
            }
    for (counter = 0; counter < (s16)local_count; counter++)
        submit(local_objects + order[counter]);
}
/* Continuation cells are suppressed with their owning road. The raised fill
   must therefore cover the complete footprint before its road/overlay/car.
   Converted variants preserve the coplanar footprint as one convex quad. */
static void terrain_model(Instance *out, const Tile *tile) {
    const TerrainType *t = terrain_types + tile->terrain;
    Vec3 p = {tile->column * 1024 + 512, t->height, tile->row * 1024 + 512};
    u16 id = t->mesh;
#ifdef TRACK_HILL_FILL_METADATA
    if (tile->terrain == 6 && tile->element && tile->element < 215) {
        u16 multi = track_types[tile->element].multi;
        id = track_hill_fills[multi];
        if (multi & 2) p.x += 512;
        if (multi & 1) p.z -= 512;
    }
#endif
    model(out, id, &p, t->yaw, t->flags);
}
static void terrain_submit(const Instance *o, const Tile *tile) {
    if (tile->terrain == 6 && o->mesh->face_count == 1 && camera.position.y <= o->position.y)
        return; /* The quad's upward plane is back-facing below its height. */
    submit(o);
}
static void select_tiles(u16 sector) {
    s16 i, j, origin_c = camera.position.x >> 10, origin_r = camera.position.z >> 10;
#ifndef SCENE_NO_GRID_CACHE
    if (grid_valid && grid_column == origin_c && grid_row == origin_r && grid_sector == sector &&
        grid_elements == track_elements && grid_terrain == track_terrain)
        return;
    grid_valid = 1;
    grid_column = origin_c;
    grid_row = origin_r;
    grid_sector = sector;
    grid_elements = track_elements;
    grid_terrain = track_terrain;
#endif
    for (i = 0; i < 23; i++)
        tiles[i].marker = 0;
    for (i = 22; i >= 0; i--) {
        Tile *t = tiles + i;
        s16 c = origin_c + track_lookahead[sector][i][0];
        s16 r = origin_r - track_lookahead[sector][i][1];
        if (t->marker)
            continue;
        if (c < 0 || c >= 30 || r < 0 || r >= 30) {
            t->marker = 2;
            continue;
        }
        u16 element = track_elements[r * 30 + c];
        if (element == 253) {
            c--;
            r++;
        } else if (element == 254)
            r++;
        else if (element == 255)
            c--;
        if (c < 0 || c >= 30 || r < 0 || r >= 30) {
            t->marker = 2;
            continue;
        }
        t->column = c;
        t->row = r;
        t->element = track_elements[r * 30 + c];
        t->terrain = track_terrain[r * 30 + c];
        /* Hill-road substitution removes the supporting terrain in Stunts. */
        if (t->element && t->terrain >= 7 && t->terrain <= 10)
            t->terrain = 0;
        t->detail = track_lookahead[sector][i][2];
/* PERIMETER_FENCE_BEGIN */
#if defined(TRACK_FENCE_METADATA) && !defined(PERIMETER_FENCE_REFERENCE)
        fence_masks[i] = fence_tile_mask(c, r,
            t->element && t->element < 215 ? track_types[t->element].multi : 0);
#endif /* PERIMETER_FENCE */
/* PERIMETER_FENCE_END */
        if (t->element && t->element < 215) {
            u16 multi = track_types[t->element].multi;
            if (multi)
                for (j = 0; j < i; j++) {
                    s16 cc = origin_c + track_lookahead[sector][j][0];
                    s16 rr = origin_r - track_lookahead[sector][j][1];
                    if ((cc == c || ((multi & 2) && cc == c + 1)) &&
                        (rr == r || ((multi & 1) && rr == r - 1)))
                        tiles[j].marker = 1;
                }
        }
    }
#ifndef SCENE_NO_GRID_CACHE
    build_tile_templates();
#endif
}
static u16 mesh_id(const TrackType *t, u16 detail, u16 tick) {
    return detail ? ((tick & 8) ? t->high_alt : t->high) : ((tick & 8) ? t->low_alt : t->low);
}
#ifndef SCENE_NO_GRID_CACHE
static void build_tile_templates(void) {
    for (u16 i = 0; i < 23; i++) {
        const Tile *tile = tiles + i;
        TileGeometry *g = tile_geometry + i;
        g->terrain.mesh = 0;
        g->multi = 0;
        for (u16 k = 0; k < 4; k++)
            g->road[k].mesh = g->overlay[k].mesh = 0;
        if (tile->marker)
            continue;
        Vec3 p = {tile->column * 1024 + 512, 0, tile->row * 1024 + 512};
        if (tile->terrain) {
            terrain_model(&g->terrain, tile);
        }
        if (!tile->element || tile->element >= 215)
            continue;
        const TrackType *t = track_types + tile->element;
        g->multi = t->multi;
        p.x = (tile->column + ((t->multi & 2) ? 1 : 0)) * 1024 + ((t->multi & 2) ? 0 : 512);
        p.z = tile->row * 1024 + ((t->multi & 1) ? 0 : 512);
        p.y = tile->terrain == 6 ? 450 : 0;
        for (u16 k = 0; k < 4; k++) {
            model(g->road + k, mesh_id(t, k >> 1, (k & 1) << 3), &p, t->yaw, t->flags);
            if (t->overlay && t->overlay < 215) {
                const TrackType *o = track_types + t->overlay;
                model(g->overlay + k, mesh_id(o, k >> 1, (k & 1) << 3), &p, o->yaw, o->flags);
            } else if (t->overlay) {
                const TerrainType *o = terrain_types + t->overlay - 215;
                model(g->overlay + k, o->mesh, &p, o->yaw, o->flags);
            }
        }
    }
}
#endif
u16 scene_frame(u16 sample) {
    static const u16 ticks[12] = {1, 80, 160, 240, 320, 400, 480, 560, 640, 720, 959, 960};
    return ticks[sample % 12];
}
/* SCENE_CPU_BEGIN */
#ifndef SCENE_CPU_REFERENCE
static __attribute__((noinline)) void wheel_ownership(const TrackPose *pose,
    const Vec3 *wheel_coords, u16 sector, s16 *out_c, s16 *out_r, s16 *out_bias) {
    s16 rotation[9], car_c = -1, car_r = -1, best = -1, bias = 0;
    geometry_rotation(rotation, -pose->angles.x, -pose->angles.y, -pose->angles.z);
    for (u16 w = 0; w < 4; w++) {
        const Vec3 *p = wheel_coords + w;
        s16 wx =
            product(p->x, rotation[0]) + product(p->y, rotation[1]) + product(p->z, rotation[2]);
        s16 wz =
            product(p->x, rotation[6]) + product(p->y, rotation[7]) + product(p->z, rotation[8]);
        s16 c = ((s32)pose->position.x * 64 + pose->fraction_x + wx) >> 16;
        s16 r = ((s32)pose->position.z * 64 + pose->fraction_z + wz) >> 16;
        for (s16 i = 22; i > best; i--)
            if (tiles[i].marker != 2 &&
                c == (camera.position.x >> 10) + track_lookahead[sector][i][0] &&
                r == (camera.position.z >> 10) - track_lookahead[sector][i][1]) {
                best = i;
                car_c = c;
                car_r = r;
            }
    }
    if (pose->surface && best >= 0) {
        s16 ux = product(rotation[1], 30000), uy = product(rotation[4], 30000),
            uz = product(rotation[7], 30000);
        s16 forward = product(ux, sy) + product(uz, cy);
        bias = (-product(uy, sp) + product(forward, cp)) <= 0 ? -2048 : 2048;
    }
    if (pose->crash == 2) {
        car_c = -1;
        car_r = -1;
        bias = 0;
    }
    *out_c = car_c; *out_r = car_r; *out_bias = bias;
}
#else /* SCENE_CPU_REFERENCE */

#endif /* SCENE_CPU_REFERENCE */
/* SCENE_CPU_END */
void scene_prepare_serviced(u16 tick, u16 detail, void (*service)(void)) {
#ifdef LIVE_SIMULATION
    SimulationPose live;
    TrackPose current;
    Vec3 wheel_coords[4];
    const TrackPose *pose = &current;
    simulation_pose(&live);
    current.position = (Vec3){live.x, live.y, live.z};
    current.angles = (Vec3){live.yaw, live.pitch, live.roll};
    current.speed = live.speed;
    current.gear = live.gear;
    current.crash = live.crash;
    current.fraction_x = live.fraction_x;
    current.fraction_z = live.fraction_z;
    current.surface = live.surface;
    current.wheels = live.wheels;
    for (u16 w = 0; w < 4; w++)
        wheel_coords[w] = (Vec3){live.wheel_coords[w * 3], live.wheel_coords[w * 3 + 1],
                                 live.wheel_coords[w * 3 + 2]};
#else
    const TrackPose *pose = tick ? track_poses + ((tick - 1) % 960) : &track_initial_pose;
    const Vec3 *wheel_coords = track_wheel_coords;
#endif
    current_wheel_pose = pose->wheels;
    s16 rotation[9], car_c = -1, car_r = -1, best = -1, bias = 0;
    u16 sector = (-pose->angles.x & 1023) >> 7;
    object_count = scene_overflow = 0;
#ifndef SCENE_NO_GRID_CACHE
    view_center_count = 0;
#endif
    camera.yaw = -pose->angles.x;
    camera.pitch = 48;
    camera.roll = 0;
    camera.background_detail = 1; /* Original external/follow cameras remain level. */
    camera.focal = 168;
    camera.near_z = 64;
#ifdef PLAY_CAMERA
    scene_camera_snapshot = scene_first_person;
    if (scene_camera_snapshot) {
        camera.pitch = -pose->angles.y;
        camera.roll = -pose->angles.z;
    }
#endif
    cy = scene_sine[(camera.yaw + 256) & 1023];
    sy = scene_sine[camera.yaw & 1023];
    cp = scene_sine[(camera.pitch + 256) & 1023];
    sp = scene_sine[camera.pitch & 1023];
    culling_prepare();
    /* Inverted pitch points the view's horizontal projection backwards.
       Match Stunts' inverse-view forward-vector heading for tile selection. */
    if (cp < 0)
        sector = (sector + 4) & 7;
    camera.position = pose->position;
    camera.position.x -= product(sy, 300);
    camera.position.z -= product(cy, 300);
    camera.position.y += 150;
#ifdef PLAY_CAMERA
    if (scene_camera_snapshot) {
        /* Original in-car camera convention, with the reviewed 24-unit eye
           height for the fixed 64-unit near plane. Local up follows banking. */
        geometry_rotation(rotation, -pose->angles.x, -pose->angles.y, -pose->angles.z);
        camera.position = pose->position;
        camera.position.x += product(rotation[1], 24);
        camera.position.y += product(rotation[4], 24);
        camera.position.z += product(rotation[7], 24);
    }
#endif
#ifndef SCENE_NO_GRID_CACHE
    ground_sp = product(-camera.position.y, sp);
    ground_cp = product(-camera.position.y, cp);
    hill_sp = product(450 - camera.position.y, sp);
    hill_cp = product(450 - camera.position.y, cp);
#endif
    select_tiles(sector);
/* SCENE_CPU_BEGIN */
#ifndef SCENE_CPU_REFERENCE
    (void)rotation; (void)best;
    wheel_ownership(pose, wheel_coords, sector, &car_c, &car_r, &bias);
#else /* SCENE_CPU_REFERENCE */
    geometry_rotation(rotation, -pose->angles.x, -pose->angles.y, -pose->angles.z);
    for (u16 w = 0; w < 4; w++) {
        const Vec3 *p = wheel_coords + w;
        s16 wx =
            product(p->x, rotation[0]) + product(p->y, rotation[1]) + product(p->z, rotation[2]);
        s16 wz =
            product(p->x, rotation[6]) + product(p->y, rotation[7]) + product(p->z, rotation[8]);
        s16 c = ((s32)pose->position.x * 64 + pose->fraction_x + wx) >> 16;
        s16 r = ((s32)pose->position.z * 64 + pose->fraction_z + wz) >> 16;
        for (s16 i = 22; i > best; i--)
            if (tiles[i].marker != 2 &&
                c == (camera.position.x >> 10) + track_lookahead[sector][i][0] &&
                r == (camera.position.z >> 10) - track_lookahead[sector][i][1]) {
                best = i;
                car_c = c;
                car_r = r;
            }
    }
    if (pose->surface && best >= 0) {
        s16 ux = product(rotation[1], 30000), uy = product(rotation[4], 30000),
            uz = product(rotation[7], 30000);
        s16 forward = product(ux, sy) + product(uz, cy);
        bias = (-product(uy, sp) + product(forward, cp)) <= 0 ? -2048 : 2048;
    }
    if (pose->crash == 2) {
        car_c = -1;
        car_r = -1;
        bias = 0;
    }
#endif /* SCENE_CPU_REFERENCE */
/* SCENE_CPU_END */
    TRACE("heading %u car %d %d bias %d\n", camera.yaw & 1023, car_c, 29 - car_r, bias);
    for (u16 i = 0; i < 23; i++)
        TRACE("tile %u %u %d %d %u %u %u\n", i, tiles[i].marker, tiles[i].column, 29 - tiles[i].row,
              tiles[i].detail, tiles[i].element, tiles[i].terrain);
    for (u16 i = 0; i < 23; i++) {
        /* Keep the previous image's upload moving while constructing this
           CPU-owned snapshot. Four grid cells bound the polling interval. */
/* SCENE_CPU_BEGIN */
#ifndef SCENE_CPU_REFERENCE
        if (service)
            service();
#else /* SCENE_CPU_REFERENCE */
        if (service && !(i & 3))
            service();
#endif /* SCENE_CPU_REFERENCE */
/* SCENE_CPU_END */
        Tile *tile = tiles + i;
        if (tile->marker)
            continue;
        current_tile = i;
#ifndef SCENE_NO_GRID_CACHE
        view_center_count = 0;
#endif
        s16 r = tile->row, c = tile->column;
        u16 multi = 0, sorted_overlay = 0, depth_mask = 0;
        u16 high = detail && tile->detail == 0;
#ifdef NEAR_ROAD_DETAIL
        /* Normal play keeps the cheaper chase body, but nearby world tiles
           need their authored high meshes, including scenery. The original
           far-lookahead flags and admission budgets still limit detail.
           The optional all-road mode also upgrades distant drivable tiles. */
        if (!detail && tile->detail == 0)
            high = 1;
#if NEAR_ROAD_DETAIL == 2
        if (!detail && (tile->element == 1 ||
                        (tile->element >= 4 && tile->element <= 150) ||
                        tile->element >= 179))
            high = 1;
#endif
#endif
        local_count = 0;
/* PERIMETER_FENCE_BEGIN */
#if defined(TRACK_FENCE_METADATA) && !defined(PERIMETER_FENCE_REFERENCE)
        /* DOS emits the boundary before this tile's terrain and local objects.
           Fences join the existing per-tile admission budget and stable order. */
        if (fence_masks[i])
            fence_submit(tile, fence_masks[i]);
#endif /* PERIMETER_FENCE */
/* PERIMETER_FENCE_END */
#ifdef SCENE_TRACE
        trace_road = 0;
#endif
#ifdef SCENE_NO_GRID_CACHE
        Vec3 position = {c * 1024 + 512, 0, r * 1024 + 512};
        if (tile->terrain) {
            Instance terrain;
            terrain_model(&terrain, tile);
            terrain_submit(&terrain, tile);
        }
#else
        const TileGeometry *g = tile_geometry + i;
        if (g->terrain.mesh)
            terrain_submit(&g->terrain, tile);
#endif
        TRACE("objects %d %d %u\n", c, 29 - r, tile->element);
#ifdef SCENE_TRACE
        trace_c = c;
        trace_s = 29 - r;
#endif
#ifdef SCENE_NO_GRID_CACHE
        if (tile->element && tile->element < 215) {
            const TrackType *t = track_types + tile->element;
#ifdef SCENE_TRACE
            u16 road_id = mesh_id(t, high, tick);
            trace_road = road_id == 65535 ? 0 : track_meshes[road_id];
#endif
            multi = t->multi;
            position.x = (c + ((multi & 2) ? 1 : 0)) * 1024 + ((multi & 2) ? 0 : 512);
            position.z = r * 1024 + ((multi & 1) ? 0 : 512);
            position.y = tile->terrain == 6 ? 450 : 0;
            Instance overlay = {0};
            if (t->overlay) {
                if (t->overlay < 215) {
                    const TrackType *o = track_types + t->overlay;
                    model(&overlay, mesh_id(o, high, tick), &position, o->yaw, o->flags);
                } else {
                    const TerrainType *o = terrain_types + t->overlay - 215;
                    model(&overlay, o->mesh, &position, o->yaw, o->flags);
                }
                if (overlay.flags & 1)
                    submit(&overlay);
                else
                    sorted_overlay = overlay.mesh != 0;
            }
            Instance road;
            model(&road, mesh_id(t, high, tick), &position, t->yaw, t->flags);
            if (t->flags & 1)
                submit(&road);
            else {
                local_add(&road, 0);
                if (sorted_overlay) {
                    local_add(&overlay, -2048);
                    if (bias)
                        bias = -1024;
                }
                /* The start line masks the car bias, as in frame_track_sort_state. */
                depth_mask = c != TRACK_START_COLUMN || r != TRACK_START_ROW;
            }
        }
#else
        u16 variant = (high ? 2 : 0) | ((tick >> 3) & 1);
        const Instance *road = g->road + variant, *overlay = g->overlay + variant;
        multi = g->multi;
#ifdef SCENE_TRACE
        trace_road = road->mesh;
#endif
        if (overlay->mesh && (overlay->flags & 1))
            submit(overlay);
        else
            sorted_overlay = overlay->mesh != 0;
        if (tile->element && tile->element < 215) {
            if (road->flags & 1)
                submit(road);
            else {
                local_add(road, 0);
                if (sorted_overlay) {
                    local_add(overlay, -2048);
                    if (bias)
                        bias = -1024;
                }
                depth_mask = c != TRACK_START_COLUMN || r != TRACK_START_ROW;
            }
        }
#endif
#ifndef SCENE_CAR_ONLY
        if (car_c >= 0 && (car_c == c || ((multi & 2) && car_c == c + 1)) &&
            (car_r == r || ((multi & 1) && car_r == r - 1)) && pose->crash != 2) {
#else
        if (i == 22) {
#endif
            /* Keep original wheels at both detail levels; normal play uses
               a compact body LOD appropriate to the small chase viewport. */
            Instance car;
            model(&car, detail ? TRACK_CAR_HIGH : TRACK_CAR_CHASE, &pose->position,
                  -pose->angles.x, 0);
            car.pitch = -pose->angles.y;
            car.roll = -pose->angles.z;
            local_add(&car, depth_mask ? bias : 0);
        }
        local_draw();
    }
}
void scene_prepare(u16 tick, u16 detail) {
    scene_prepare_serviced(tick, detail, 0);
}
/* A failed geometry pass has not started rasterization. Each target retry
   resets its private command/record cursors in geometry_render(). Work from
   the prepared instances and camera: simulation may have advanced since
   scene_prepare(), so rebuilding a scene here would mix two snapshots. */
static u16 coarse_id(u16 id) {
#ifdef TRACK_LOD_METADATA
    return track_lod_cost[id].low;
#else
    /* Compatibility with older diagnostic asset headers. Current converters
       export the direct ROM table, so production never scans these mappings. */
    for (u16 j = 1; j < 215; j++) {
        const TrackType *t = track_types + j;
        if (id == t->high && t->low != 65535)
            return t->low;
        if (id == t->high_alt && t->low_alt != 65535)
            return t->low_alt;
    }
    return id;
#endif
}
static void use_mesh(Instance *o, u16 id) {
    o->mesh = track_meshes[id];
    o->flags = (o->flags & 255) | (id << 8);
}
static void lower_meshes(void) {
    for (u16 i = 0; i < object_count; i++) {
        Instance *o = objects + i;
        if (car_mesh(o->mesh))
            continue;
        u16 id = o->flags >> 8, low = coarse_id(id);
        if (low != id)
            use_mesh(o, low);
    }
}
typedef struct { u16 faces, words, fallback; } LodBudget;
typedef struct { LodBudget high, low; u16 score, choice; } TileBudget;
static LodBudget mesh_budget(u16 id, const Mesh *mesh) {
    LodBudget b = {mesh->face_count, 0, 0};
#ifdef TRACK_LOD_METADATA
    b.words = track_lod_cost[id].words;
    b.fallback = track_lod_cost[id].fallback;
#else
    (void)id;
    for (u16 i = 0; i < mesh->face_count; i++) {
        u16 n = mesh->faces[i].count;
        b.words += n == FACE_WHEEL ? 228 : n < 3 ? 6 : 19;
        b.fallback += n != 3;
    }
#endif
    return b;
}
static void add_budget(LodBudget *total, LodBudget b) {
    total->faces += b.faces;
    total->words += b.words;
    total->fallback += b.fallback;
}
static u16 reserve_budget(LodBudget *remaining, LodBudget b) {
    if (b.faces > remaining->faces || b.words > remaining->words || b.fallback > remaining->fallback)
        return 0;
    remaining->faces -= b.faces;
    remaining->words -= b.words;
    remaining->fallback -= b.fallback;
    return 1;
}
/* Grid cells already identify terrain, road and overlay bundles. Reserve
   each bundle as a unit, using the same 23 selected cells as the painter.
   Priority affects detail allocation only; emission order never changes. */
static void admit_scene(void) {
    u32 words = 0;
    u16 faces = 0, fallback = 0;
    scene_plan = scene_reduced_instances = scene_omitted_instances = 0;
    scene_requested_instances = scene_retained_instances = object_count;
    for (u16 i = 0; i < object_count; i++) {
        LodBudget b = mesh_budget(objects[i].flags >> 8, objects[i].mesh);
        faces += b.faces;
        words += b.words;
        fallback += b.fallback;
    }
    scene_requested_faces = scene_admitted_faces = faces;
    if (faces <= MAX_POLYGONS && words <= 0x9000 - 0x6006 && fallback <= 128)
        return;
    scene_plan = 1;
    TileBudget budget[23] = {0};
    u8 order[23];
    u16 groups = 0;
    LodBudget remaining = {MAX_POLYGONS, 0x9000 - 0x6006, 128};
    for (u16 i = 0; i < object_count; i++) {
        Instance *o = objects + i;
        u16 id = o->flags >> 8;
        LodBudget high = mesh_budget(id, o->mesh);
        if (car_mesh(o->mesh)) {
            /* Player geometry is reserved before any world tile. */
            if (!reserve_budget(&remaining, high))
                scene_overflow = 1;
            continue;
        }
        u16 low = coarse_id(id);
        add_budget(&budget[object_tile[i]].high, high);
        add_budget(&budget[object_tile[i]].low, mesh_budget(low, track_meshes[low]));
    }
    for (u16 i = 0; i < 23; i++) {
        if (!budget[i].high.faces)
            continue;
        const Tile *t = tiles + i;
        s16 dx = t->column - (camera.position.x >> 10);
        s16 dz = t->row - (camera.position.z >> 10);
        if (dx < 0) dx = -dx;
        if (dz < 0) dz = -dz;
        u16 road = t->element == 1 || (t->element >= 4 && t->element <= 150) || t->element >= 179;
        budget[i].score = (dx > dz ? dx : dz) * 4 + (road ? 0 : 2) + (t->detail != 0);
        u16 j = groups;
        while (j && budget[order[j - 1]].score > budget[i].score) {
            order[j] = order[j - 1];
            j--;
        }
        order[j] = i;
        groups++;
    }
    /* Reserve coarse versions first, so distant expensive tiles cannot crowd
       out nearby road bundles. A group that cannot fit is omitted as a unit. */
    for (u16 i = 0; i < groups; i++) {
        TileBudget *b = budget + order[i];
        if (reserve_budget(&remaining, b->low))
            b->choice = 1;
    }
    for (u16 i = 0; i < groups; i++) {
        TileBudget *b = budget + order[i];
        if (!b->choice)
            continue;
        LodBudget available = remaining;
        add_budget(&available, b->low);
        if (reserve_budget(&available, b->high)) {
            remaining = available;
            b->choice = 2;
        }
    }
    u16 kept = 0;
    scene_retained_instances = scene_admitted_faces = 0;
    for (u16 i = 0; i < object_count; i++) {
        Instance o = objects[i];
        if (!car_mesh(o.mesh)) {
            u16 choice = budget[object_tile[i]].choice;
            if (!choice) {
                scene_omitted_instances++;
                continue;
            }
            u16 id = o.flags >> 8, low = coarse_id(id);
            if (choice == 1 && low != id) {
                use_mesh(&o, low);
                scene_reduced_instances++;
            } else
                scene_retained_instances++;
        } else
            scene_retained_instances++;
        scene_admitted_faces += o.mesh->face_count;
        object_tile[kept] = object_tile[i];
        objects[kept++] = o;
    }
    object_count = kept;
}
static void shorten_view(s16 range, u16 player_only) {
    u16 kept = 0;
    for (u16 i = 0; i < object_count; i++)
        if (car_mesh(objects[i].mesh) ||
            (!player_only && view_depth(&objects[i].position) <= range))
            objects[kept++] = objects[i];
    object_count = kept; /* Stable compaction preserves the authored painter hierarchy. */
}
#ifndef SVP_GEOMETRY
/* Host reference sinks may write straight to a file. Stage their commands so
   failed passes cannot leak a partial stream into a successful retry. The
   target writes directly into its unpublished cartridge job arena instead. */
#define SCENE_COMMAND_WORDS (0x9000 - 0x6006)
static u16 scene_commands[SCENE_COMMAND_WORDS], scene_words, scene_command_overflow;
static void collect_scene(const u16 *words, u16 count, void *ctx) {
    (void)ctx;
    if ((u32)scene_words + count > SCENE_COMMAND_WORDS) {
        scene_command_overflow = 1;
        return;
    }
    for (u16 i = 0; i < count; i++)
        scene_commands[scene_words++] = words[i];
}
#endif
void scene_finish(RasterSink sink, void *ctx, RenderStats *stats) {
    static const s16 ranges[4] = {2048, 1536, 1024, 512};
#ifdef GEOMETRY_PROFILE
    (*(volatile u16 *)0xc00004) = 0x9c39;
#endif
    admit_scene();
#ifdef GEOMETRY_PROFILE
    (*(volatile u16 *)0xc00004) = 0x9c3a;
#endif
    scene_attempts = 0;
    for (scene_lod = 0; scene_lod <= 7; scene_lod++) {
        if (scene_lod == 1)
            lower_meshes();
        else if (scene_lod >= 2 && scene_lod <= 5)
            shorten_view(ranges[scene_lod - 2], 0);
        else if (scene_lod == 6)
            shorten_view(0, 1);
        else if (scene_lod == 7)
            object_count = 0;
        scene_attempts++;
        if (!scene_lod && scene_overflow) {
            RenderStats zero = {0};
            *stats = zero;
            stats->overflow = 1;
            continue;
        }
#ifdef SVP_GEOMETRY
        geometry_render(objects, object_count, &camera, sink, ctx, stats);
        if (svp_error)
            continue;
#else
        scene_words = scene_command_overflow = 0;
        geometry_render(objects, object_count, &camera, collect_scene, 0, stats);
        if (scene_command_overflow)
            continue;
#endif
        if (stats->overflow)
            continue;
#ifndef SVP_GEOMETRY
        for (u16 cursor = 0; cursor < scene_words;) {
            const u16 *w = scene_commands + cursor;
            u16 count = (w[0] == 2 || w[0] == 4) ? 3 + w[1] * 2
                       : (w[0] == 1 || w[0] == 6) ? 12 : 6;
            sink(w, count, ctx);
            cursor += count;
        }
#endif
        return;
    }
}
void scene_render(u16 tick, u16 detail, RasterSink sink, void *ctx, RenderStats *stats) {
    scene_prepare(tick, detail);
    scene_finish(sink, ctx, stats);
}
u16 scene_color(u16 index) {
    return scene_palette[index & 15];
}
