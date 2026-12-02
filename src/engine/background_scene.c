/* Native scanline horizon, bounded scenery tilt and matching geometry roll. */
#include "scene.h"
#include "models.h"
u16 scene_frame(u16 sample) {
    return sample % 12;
}
void scene_render(u16 frame, u16 detail, RasterSink sink, void *ctx, RenderStats *stats) {
    static const u16 rolls[12] = {0, 16, 1008, 64, 960, 128, 256, 512, 768, 255, 257, 384};
    Camera camera = {{0, 145, -370}, 0, 48, 168, 64, rolls[frame % 12], detail};
    Instance objects[3] = {{&mesh_ramp, {0, 0, 1400}, 0, 256, 0, 0, 0},
                           {&mesh_road, {0, 0, 300}, 0, 256, 0, 0, 1},
                           {detail ? &mesh_pmin : &mesh_pmin_low, {0, 4, 80}, 0, 256, 0, 0, 0}};
    if (frame == 10)
        camera.pitch = 192;
    geometry_render(objects, 3, &camera, sink, ctx, stats);
}
u16 scene_color(u16 index) {
    return scene_palette[index & 15];
}
