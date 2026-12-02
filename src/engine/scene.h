#ifndef STUNTS_SVP_SCENE_H
#define STUNTS_SVP_SCENE_H
#include "geometry.h"
/* Deterministic model showcase, before track instancing and simulation integration. */
u16 scene_frame(u16 sample);
void scene_render(u16 frame, u16 detail, RasterSink sink, void *context, RenderStats *stats);
/* Track scenes may prepare CPU-owned instances while the preceding immutable
   command stream is rasterized. Finish alone submits geometry to the SVP. */
void scene_prepare(u16 frame, u16 detail);
/* Invalidate cached grid templates after editing a track in place. Track
   pointer, camera cell and heading-sector changes invalidate automatically. */
void scene_invalidate_grid(void);
/* A bounded tile walk may service completion of the preceding image. The
   callback must leave the camera, instances and raster command stream alone. */
void scene_prepare_serviced(u16 frame, u16 detail, void (*service)(void));
void scene_finish(RasterSink sink, void *context, RenderStats *stats);
/* Last completed submission: 0 normal, 1 low meshes, 2..5 shorter range,
   6 player only, 7 background only. Failed attempts never publish jobs. */
extern u16 scene_lod, scene_attempts;
/* Admission decisions, measured before any geometry pass. */
extern u16 scene_plan, scene_requested_faces, scene_admitted_faces;
extern u16 scene_requested_instances, scene_retained_instances, scene_reduced_instances, scene_omitted_instances;
u16 scene_color(u16 index);
#endif
