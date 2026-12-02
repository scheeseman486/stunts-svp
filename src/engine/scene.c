#include "scene.h"
#include "models.h"
void scene_render(u16 frame, u16 detail, RasterSink sink, void *ctx, RenderStats *stats) {
    Instance objects[5];
    Camera camera = {{260, 145, -370}, (u16)(-78 + (frame & 63)), 48, 168, 64, 0, 0};
    /* This hand-built showcase supplies its own far-to-near shape order. */
    objects[0] = (Instance){&mesh_ramp, {0, 0, 2376}, 0, 256, 0, 0, 0};
    objects[1] = (Instance){&mesh_loop, {850, 0, 1800}, 0, 256, 0, 0, 0};
    objects[2] = (Instance){&mesh_road, {0, 0, 1338}, 0, 256, 0, 0, 1};
    objects[3] = (Instance){&mesh_road, {0, 0, 300}, 0, 256, 0, 0, 1};
    objects[4] = (Instance){
        detail ? &mesh_pmin : &mesh_pmin_low, {0, 4, 80}, (u16)(frame * 2), 256, 0, 0, 0};
    geometry_render(objects, 5, &camera, sink, ctx, stats);
}
u16 scene_color(u16 index) {
    return scene_palette[index & 15];
}

u16 scene_frame(u16 sample) {
    return sample * 4;
}
