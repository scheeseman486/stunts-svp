#ifndef STUNTS_SVP_GEOMETRY_H
#define STUNTS_SVP_GEOMETRY_H
#include "types.h"
#include "background.h"
#define VIEW_W 256
#define VIEW_H 160
#define MAX_MESH_VERTICES 768
#define MAX_POLYGONS 512
/* Span counts are accounting, not an allocated span array. Accelerated
   primitives can exceed 4096 safely; bound the shared 16-bit counter instead. */
#define MAX_SPANS 65535
#define MAX_INSTANCES 96
#define FACE_ORDER_BITS 9
#define MAX_INSTANCE_FACES (1 << FACE_ORDER_BITS)
#define QUEUE_TAG_UNGROUPED 65535
#define FACE_CHECKER 4 /* Port fill flag; original primitive flags occupy bits 0/1. */
#define FACE_WHEEL 12  /* Six original control vertices; one queue primitive. */
typedef struct {
    s16 x, y, z;
} Vec3;
typedef struct {
    s16 x, y;
} Point;
typedef struct {
    u16 v[6];
    u8 count, flags, color, material;
    u16 depth_vertex;
    u16 queue_tag;    /* Low byte: source primitive; high byte: normal parent. */
    u16 wheel_colors; /* Sidewall in high byte, hub in low byte; packed paint codes. */
} Face;
typedef struct {
    const Vec3 *vertices;
    const Face *faces;
    u16 vertex_count, face_count;
    const u16 *svp_faces;
    u16 vertex_dram; /* Zero: immutable ROM source; otherwise persistent DRAM word address. */
} Mesh;
typedef struct {
    const Mesh *mesh;
    Vec3 position;
    u16 yaw;
    u16 scale_q8;
    u16 pitch, roll;
    u16 flags; /* Bit 0: retain source order. Track instances carry mesh ID in high byte. */
} Instance;
typedef struct {
    Vec3 position;
    u16 yaw, pitch;
    u16 focal;
    s16 near_z;
    u16 roll, background_detail;
} Camera;
typedef struct {
    s16 matrix[9];
    Vec3 translation;
} Transform;
typedef struct {
    Vec3 camera;
    Point screen;
    u16 clip;
} RenderVertex;
void geometry_accelerate(const Mesh *, const Transform *, const Camera *, RenderVertex *);
void geometry_rotation(s16 *, u16, u16, u16);
typedef struct {
    u16 address, count, first, full, last;
} Span;
typedef struct {
    u16 input_faces, polygons, backfaces, rejected, spans, commands, overflow, horizon;
    u32 point_pixels;
    const Background *background;
} RenderStats;
typedef void (*RasterSink)(const u16 *, u16, void *);
void geometry_render(const Instance *, u16, const Camera *, RasterSink, void *, RenderStats *);
void geometry_span(s16 y, s16 left, s16 right, u8 color, RasterSink, void *, RenderStats *);
/* Original 16-point wheel perimeter, inner rim and translated rear perimeter. */
void geometry_wheel_vertices(const Point source[4], Point out[48]);
extern const s16 scene_sine[1024];
#endif
