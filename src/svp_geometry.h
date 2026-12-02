#ifndef STUNTS_SVP_GEOMETRY_BACKEND_H
#define STUNTS_SVP_GEOMETRY_BACKEND_H
#include "engine/geometry.h"
extern u16 svp_draw_cursor, svp_record_count, svp_error;
extern void (*svp_geometry_service)(void);
void svp_frame_begin(void);
u16 svp_batch(const Instance *, u16, u16, const Camera *);
u16 svp_batch_select(u16, RenderStats *, u16 *);
u16 svp_faces(const Mesh *, u16, u16, RenderStats *, u16 *);
void svp_vertex(u16, RenderVertex *);
void svp_record_begin(u16, u16, u16, u16, u16);
void svp_record_end(u16);
void svp_submit(const u16 *, u16, void *);
u16 svp_frame_finish(u16, u16, u16, u16);
#endif
