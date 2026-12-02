#include "scene.h"
#include "models.h"
u16 scene_frame(u16 sample) {
    return sample % 12;
}
void scene_render(u16 frame, u16 detail, RasterSink sink, void *ctx, RenderStats *stats) {
    s16 x = (frame % 4) - 2, y = (frame / 4) - 1;
    Instance objects[2] = {{shade_grids[detail & 1], {x, y, 0}, 0, 256, 0, 0, 1},
                           {shade_probes[detail & 1], {x, y, 0}, 0, 256, 0, 0, 1}};
    Camera camera = {{0, 0, 0}, 0, 0, 168, 64, 0, 0};
    geometry_render(objects, 2, &camera, sink, ctx, stats);
}
u16 scene_color(u16 index) {
    return scene_palette[index & 15];
}
