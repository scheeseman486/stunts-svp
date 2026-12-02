/* The studio scene uses the same transform, face clipping, sort, span raster
   and exact tile dictionary as a race. The stars precede the solid meshes
   regardless of world depth, as they do in the DOS intro. */
#include "h40_intro_studio.h"
#include "genesis.h"
#include "renderer_viewport.h"

u16 h40_studio_render(Instance *objects, u16 count, const Camera *camera, const Vec3 *stars,
                      const u8 *inks, u16 *star_ink, u16 sequence, u16 bank,
                      void (*service)(void))
{
    RenderStats stats;
    RendererViewport view = {0, VIEW_W};
    if (!renderer_viewport_publish_rows(&view, 0, VIEW_H))
        return 0;

    u16 paint = menu_state.player_paint;
    menu_state.player_paint = 1;
    svp_geometry_service = service;
    geometry_render(objects, count, camera, svp_submit, 0, &stats);
    menu_state.player_paint = paint;
    svp_geometry_service = 0;
    if (stats.overflow || svp_error) return 0;
    service();

    /* The sorter depth-orders faces within each shape and paints shapes in
       submission order. Reserve shape 0 for stars, then paint logo and car. */
    volatile u16 *record_order = (volatile u16 *)0x318002UL;
    for (u16 i = 0; i < svp_record_count; i++, record_order += 5)
        *record_order += 1 << FACE_ORDER_BITS;

    s16 cy = cosine(camera->yaw), sy = trig(camera->yaw);
    s16 cp = cosine(camera->pitch), sp = trig(camera->pitch);
    u16 first = stats.commands, order = 0, ink = *star_ink;
    svp_record_begin(0x7fff, order++, QUEUE_TAG_UNGROUPED, 0, first);
    for (u16 i = 0; i < 100; i++) {
        if (!(i & 7)) service();
        s16 x = stars[i].x - camera->position.x;
        s16 y = stars[i].y - camera->position.y;
        s16 z = stars[i].z - camera->position.z;
        s16 vx = q14(mul16(x, cy) - mul16(z, sy));
        vx = q14(mul16(vx, STUDIO_ASPECT_X_Q14));
        s16 vz = q14(mul16(x, sy) + mul16(z, cy));
        s16 depth = q14(mul16(vz, cp) - mul16(y, sp));
        if (depth <= 200) continue;
        s16 vy = q14(mul16(y, cp) + mul16(vz, sp));
        s16 px = VIEW_W/2 + project(vx, camera->focal, depth);
        s16 py = VIEW_H/2 - project(vy, camera->focal, depth);
        geometry_span(py, px, px+1, inks[ink], svp_submit, 0, &stats);
        if (++ink == 15) ink = 0;
        if (stats.commands - first == 16) {
            svp_record_end(stats.commands);
            first = stats.commands;
            svp_record_begin(0x7fff, order++, QUEUE_TAG_UNGROUPED, 0, first);
        }
    }
    if (stats.commands != first) svp_record_end(stats.commands);
    *star_ink = ink;

    if (stats.overflow || svp_error) return 0;
    svp_frame_finish(sequence, bank, stats.commands, stats.horizon);
    (void)STATUS;
    XST = sequence;
    svp_wait_serviced(sequence, service);
    u16 tiles = W(0x31f242);
    return tiles <= VIEW_W*VIEW_H/64 ? tiles*32 : 0;
}
