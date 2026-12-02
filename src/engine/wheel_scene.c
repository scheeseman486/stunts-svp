/* Wheel fast-command, clipped-batch, near-plane and degenerate controls. */
#include "scene.h"
#include "models.h"
u16 scene_frame(u16 sample) {
    return sample % 12;
}
void scene_render(u16 frame, u16 detail, RasterSink sink, void *context, RenderStats *stats) {
    static const Vec3 positions[12] = {{0, 0, 350},   {0, 0, 350},   {0, 0, 220},    {-240, 0, 350},
                                       {240, 0, 350}, {0, 180, 350}, {0, -180, 350}, {0, 0, 50},
                                       {0, 0, -200},  {0, 0, 180},   {0, 0, 2500},   {0, 0, 500}};
    static const u16 yaws[12] = {64, 256, 0, 64, 64, 64, 64, 128, 0, 256, 64, 128};
    frame %= 12;
    Instance object = {wheel_meshes[frame],
                       positions[frame],
                       yaws[frame] + detail * 512,
                       256,
                       frame == 11 ? 90 : 0,
                       frame == 11 ? 90 : 0,
                       0};
    Camera camera = {{0, 0, 0}, 0, 0, 168, 64, 0, 0};
    geometry_render(&object, 1, &camera, sink, context, stats);
}
u16 scene_color(u16 index) {
    return scene_palette[index & 15];
}
