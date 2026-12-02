/* Descriptor limits, scratch-boundary splits and retained CPU fallback vertices. */
#include "scene.h"
#include "models.h"
static const Vec3 small_vertices[] ASSET = {{-20, -20, 0}, {20, -20, 0}, {0, 20, 0}, {0, 0, 0}};
static const Vec3 large_vertices[768] ASSET = {{-20, -20, 0}, {20, -20, 0}, {0, 20, 0}, {0, 0, 0}};
static const Face triangle[] ASSET = {{{0, 1, 2, 0, 0, 0}, 3, 1, 12, 0, 3, 65535, 0}};
static const Face line[] ASSET = {{{0, 1, 0, 0, 0, 0}, 2, 1, 14, 0, 3, 65535, 0}};
static const u16 triangle_svp[] ASSET = {3, 1, 0xcccc, 0, 6, 12, 18, 65535};
static const u16 line_svp[] ASSET = {2, 1, 0xeeee, 0, 6, 0, 18, 65535};
static const Mesh meshes[] ASSET = {{small_vertices, triangle, 4, 1, triangle_svp, 0},
                                    {large_vertices, triangle, 768, 1, triangle_svp, 0},
                                    {small_vertices, line, 4, 1, line_svp, 0}};
u16 scene_frame(u16 n) {
    return n % 12;
}
void scene_render(u16 frame, u16 detail, RasterSink sink, void *ctx, RenderStats *stats) {
    static const u16 counts[12] = {1, 31, 32, 33, 64, 96, 3, 5, 96, 0, 96, 32};
    static Instance objects[96];
    Camera camera = {{0, 0, 0}, 0, 0, 168, 64, 0, 0};
    u16 count = counts[frame % 12];
    for (u16 i = 0; i < count; i++) {
        Instance o = {
            &meshes[0], {(s16)((i % 12) * 24 - 132), (s16)((i / 12) * 20 - 70), (s16)(240 + i * 3)},
            0,          256,
            0,          0,
            0};
        if (frame == 6 || frame == 7 || (frame == 8 && !(i % 16)) || (frame == 11 && !(i % 4)))
            o.mesh = &meshes[1];
        if (frame == 10 || (frame == 11 && (i % 4)))
            o.mesh = &meshes[2];
        if (detail) {
            o.yaw = (i * 37) & 1023;
            o.pitch = (i * 11) & 1023;
            o.roll = (i * 7) & 1023;
            o.scale_q8 = 64 + (i % 193);
        }
        objects[i] = o;
    }
    geometry_render(objects, count, &camera, sink, ctx, stats);
}
u16 scene_color(u16 n) {
    return scene_palette[n & 15];
}
