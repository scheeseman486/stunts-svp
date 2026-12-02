/* Isolated original-renderer insertion/visibility controls. */
#include "scene.h"
#include "models.h"
u16 scene_frame(u16 sample) {
    return sample % 12;
}
void scene_render(u16 frame, u16 detail, RasterSink sink, void *ctx, RenderStats *stats) {
    const Mesh *mesh = primitive_meshes[frame % 12];
    Instance objects[2] = {{mesh, {0, 0, 0}, 0, 256, 0, 0, detail},
                           {mesh, {0, 0, 1000}, 0, 256, 0, 0, detail}};
    Camera camera = {{0, 0, 0}, 0, 0, 168, 64, 0, 0};
    geometry_render(objects, frame % 12 == 7 ? 2 : 1, &camera, sink, ctx, stats);
}
u16 scene_color(u16 index) {
    return scene_palette[index & 15];
}
