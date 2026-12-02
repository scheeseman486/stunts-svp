#include "geometry.h"
#ifdef SVP_GEOMETRY
#include "svp_geometry.h"
#endif
#ifdef GEOMETRY_PROFILE
#define PROFILE(n) (*(volatile u16 *)0xc00004 = 0x9c00 | (n))
#else
#define PROFILE(n) ((void)0)
#endif
/* Bounded, allocation-free reference pipeline shared by host and 68000. */
typedef Vec3 Wide;
/* The scene domain is camera-relative signed 16-bit coordinates. Explicit
   operands let GCC use the 68000's 16x16 multiply instead of libgcc long multiply. */
static s32 mul16(s16 a, s16 b) {
    return (s32)a * b;
}
static s16 div16(s32 numerator, s16 denominator) {
#ifdef __m68k__
    __asm__("divs.w %1,%0" : "+d"(numerator) : "dm"(denominator) : "cc");
    return (s16)numerator;
#else
    return (s16)(numerator / denominator);
#endif
}
static s32 interpolate(s16 a, s16 b, s16 t, s16 d) {
    /* Canonical edge direction makes intersections identical for adjacent
       triangles that traverse their shared edge in opposite directions. */
    if (d < 0) {
        s16 swap = a;
        a = b;
        b = swap;
        t -= d;
        d = -d;
    }
    return a + div16(mul16(b - a, t), d);
}
static s16 project(s16 coordinate, u16 focal, s16 z) {
    /* The pipeline contract fixes focal=168 and z>=64, so this quotient
       is at most 21504 and fits the 68000's hardware DIVS result. */
    s16 reciprocal = div16((s32)focal * 8192, z);
    s32 projected = mul16(coordinate, reciprocal) >> 13;
    if (projected < -16000)
        return -16000;
    if (projected > 16000)
        return 16000;
    return projected;
}
static s16 q14(s32 value) {
    return value >> 14;
}
/* General view/object composition; flat track objects retain the shorter path. */
#ifndef SVP_GEOMETRY
static void matrix_product(s16 *out, const s16 *a, const s16 *b) {
    u16 row, col;
    for (row = 0; row < 3; row++)
        for (col = 0; col < 3; col++)
            out[row * 3 + col] = q14(mul16(a[row * 3], b[col]) + mul16(a[row * 3 + 1], b[3 + col]) +
                                     mul16(a[row * 3 + 2], b[6 + col]));
}
#endif
void geometry_rotation(s16 *out, u16 yaw, u16 pitch, u16 roll) {
    s16 cx = scene_sine[(pitch + 256) & 1023], sx = scene_sine[pitch & 1023];
    s16 cr = scene_sine[(roll + 256) & 1023], sr = scene_sine[roll & 1023];
    s16 cy = scene_sine[(yaw + 256) & 1023], sy = scene_sine[yaw & 1023];
    /* Expand Ry * (Rx * Rz) using the known zero/identity entries. Keep
       every original Q14 truncation, including products with negative inputs. */
    s16 xs = q14(mul16(sx, sr)), xc = q14(mul16(sx, cr));
    out[0] = q14(mul16(cy, cr)) + q14(mul16(sy, xs));
    out[1] = q14(mul16(cy, -sr)) + q14(mul16(sy, xc));
    out[2] = q14(mul16(sy, cx));
    out[3] = q14(mul16(cx, sr));
    out[4] = q14(mul16(cx, cr));
    out[5] = -sx;
    out[6] = q14(mul16(-sy, cr)) + q14(mul16(cy, xs));
    out[7] = q14(mul16(-sy, -sr)) + q14(mul16(cy, xc));
    out[8] = q14(mul16(cy, cx));
}
#ifndef SVP_GEOMETRY
void geometry_accelerate(const Mesh *mesh, const Transform *t, const Camera *c, RenderVertex *out) {
    u16 i, row;
    for (i = 0; i < mesh->vertex_count; i++) {
        const Vec3 *v = mesh->vertices + i;
        s16 *dest = &out[i].camera.x;
        const s16 *offset = &t->translation.x;
        for (row = 0; row < 3; row++)
            dest[row] = q14(mul16(v->x, t->matrix[row * 3]) + mul16(v->y, t->matrix[row * 3 + 1]) +
                            mul16(v->z, t->matrix[row * 3 + 2])) +
                        offset[row];
        if (dest[2] >= c->near_z && dest[2] < 8192) {
            out[i].screen.x = VIEW_W / 2 + project(dest[0], c->focal, dest[2]);
            out[i].screen.y = VIEW_H / 2 - project(dest[1], c->focal, dest[2]);
        } else {
            out[i].screen.x = out[i].screen.y = (-32767 - 1);
        }
        if (dest[2] < c->near_z)
            out[i].clip = 16;
        else if (dest[2] >= 8192)
            out[i].clip = 32;
        else if (dest[0] < -8191 || dest[0] > 8191 || dest[1] < -8191 || dest[1] > 8191)
            out[i].clip = 64;
        else
            out[i].clip = (out[i].screen.x < 0 ? 1 : 0) | (out[i].screen.x > VIEW_W ? 2 : 0) |
                          (out[i].screen.y < 0 ? 4 : 0) | (out[i].screen.y > VIEW_H ? 8 : 0);
    }
}
#endif
typedef struct {
    Point p[9];
    u16 depth, order, queue_tag, wheel_colors;
    u8 unsorted;
    u8 count, color, flags;
} Polygon;

static s16 wheel_scale(s16 a, s16 b) {
    /* multiply_and_scale rounds at bit 13, including negative products. */
    return (mul16(a, b) + 8192) >> 14;
}
/* Recovered wheel_build_perimeter: Q14 constants, signed half steps and
   mirrored second half. These screen-space points never pass through 3D. */
static void wheel_perimeter(const Point *src, Point *out) {
    for (u16 axis = 0; axis < 2; axis++) {
        s16 center = axis ? src[0].y : src[0].x;
        s16 u = (axis ? src[1].y : src[1].x) - center;
        s16 v = (axis ? src[2].y : src[2].x) - center;
        s16 d[8];
        d[0] = u;
        d[1] = wheel_scale((s16)(u + (v >> 1)), 14654);
        d[2] = wheel_scale((s16)(u + v), 11585);
        d[3] = wheel_scale((s16)(v + (u >> 1)), 14654);
        d[4] = v;
        d[5] = wheel_scale((s16)(v - (u >> 1)), 14654);
        d[6] = wheel_scale((s16)(v - u), 11585);
        d[7] = wheel_scale((s16)((v >> 1) - u), 14654);
        for (u16 i = 0; i < 8; i++) {
            s16 *a = axis ? &out[i].y : &out[i].x;
            s16 *b = axis ? &out[i + 8].y : &out[i + 8].x;
            *a = center + d[i];
            *b = center - d[i];
        }
    }
}
void geometry_wheel_vertices(const Point source[4], Point out[48]) {
    Point inner[3];
    inner[0] = source[0];
    for (u16 i = 1; i < 3; i++) {
        inner[i].x = source[0].x + wheel_scale((s16)(source[i].x - source[0].x), 9472);
        inner[i].y = source[0].y + wheel_scale((s16)(source[i].y - source[0].y), 9472);
    }
    wheel_perimeter(source, out);
    wheel_perimeter(inner, out + 16);
    for (u16 i = 0; i < 16; i++) {
        out[i + 32].x = out[i].x + source[3].x - source[0].x;
        out[i + 32].y = out[i].y + source[3].y - source[0].y;
    }
}
#ifdef SVP_GEOMETRY
#define CPU_POLYGONS 128
#define VERTEX_OUTPUT ((RenderVertex *)0)
#else
#define CPU_POLYGONS MAX_POLYGONS
static RenderVertex vertices[MAX_MESH_VERTICES];
#define VERTEX_OUTPUT vertices
#endif
static Polygon polygons[CPU_POLYGONS];
#ifdef SVP_GEOMETRY
static u16 fallback_faces[1024];
#endif
static u16 indices[CPU_POLYGONS];
#ifndef SVP_GEOMETRY
static u16 polygon_next[MAX_POLYGONS + 1];
#endif
static void fetch_vertex(u16 index, RenderVertex *out) {
#ifdef SVP_GEOMETRY
    svp_vertex(index, out);
#else
    *out = vertices[index];
#endif
}
static s16 trig(u16 a) {
    return scene_sine[a & 1023];
}
static s16 cosine(u16 a) {
    return trig(a + 256);
}

static u16 pattern(u8 color, u8 flags, s16 y) {
    if (color < 16)
        return (u16)color * 0x1111;
    if ((flags & FACE_CHECKER) && !(y & 1))
        color = (color >> 4) | (color << 4);
    return (u16)color * 0x0101;
}
static void span_pattern(s16 y, s16 left, s16 right, u16 pattern, RasterSink sink, void *context,
                         RenderStats *s) {
    Span span;
    u16 first, last, i;
    if (y < 0 || y >= VIEW_H || right <= 0 || left >= VIEW_W || right <= left || !pattern)
        return;
    if (left < 0)
        left = 0;
    if (right > VIEW_W)
        right = VIEW_W;
    if (s->spans >= MAX_SPANS) {
        s->overflow = 1;
        return;
    }
    first = (u16)left / 4;
    last = ((u16)right - 1) / 4;
    span.address = ((u16)y / 16) * 1024 + ((u16)y % 16) * 2 + (first / 2) * 32 + (first & 1);
    span.count = last - first + 1;
    span.first = pattern;
    span.full = pattern;
    span.last = pattern;
    for (i = 0; i < 4; i++) {
        u16 mask = (u16)15 << (12 - 4 * i);
        if (first * 4 + i < (u16)left)
            span.first &= ~mask;
        if (last * 4 + i >= (u16)right)
            span.last &= ~mask;
    }
    if (first == last)
        span.first &= span.last;
    {
        u16 command[6] = {0, span.address, span.count, span.first, span.full, span.last};
        sink(command, 6, context);
        s->commands++;
    }
    s->spans++;
    s->point_pixels += (u16)(right - left);
}
void geometry_span(s16 y, s16 left, s16 right, u8 color, RasterSink sink, void *context,
                   RenderStats *s) {
    span_pattern(y, left, right, pattern(color, 0, y), sink, context, s);
}

static void line(Point a, Point b, u8 color, u8 flags, RasterSink sink, void *ctx, RenderStats *s) {
    u16 dx = b.x > a.x ? b.x - a.x : a.x - b.x, dy = b.y > a.y ? b.y - a.y : a.y - b.y,
        n = (dx > dy ? dx : dy) + 1;
    u16 command[6] = {flags & FACE_CHECKER ? 5 : 3, pattern(color, flags, 0), a.x, a.y, b.x, b.y};
    if ((u32)s->spans + n > MAX_SPANS) {
        s->overflow = 1;
        return;
    }
    sink(command, 6, ctx);
    s->commands++;
    s->spans += n;
}
static void wheel_fill(const Polygon *, RasterSink, void *, RenderStats *);
static void fill(const Polygon *p, RasterSink sink, void *ctx, RenderStats *s) {
    u16 i;
    if (p->count == FACE_WHEEL) {
        wheel_fill(p, sink, ctx, s);
        return;
    }
    if (p->count == 1) {
        span_pattern(p->p[0].y, p->p[0].x, p->p[0].x + 1, pattern(p->color, p->flags, p->p[0].y),
                     sink, ctx, s);
        return;
    }
    if (p->count == 2) {
        line(p->p[0], p->p[1], p->color, p->flags, sink, ctx, s);
        return;
    }
    /* A convex quad can gain one near-plane and four viewport intersections.
       Keep the raster protocol's eight-vertex bound; both convex pieces stay
       in the same primitive record and retain the original paint/order. */
    if (p->count == 9) {
        Polygon part = *p;
        part.count = 8;
        fill(&part, sink, ctx, s);
        part.count = 3;
        part.p[1] = p->p[7];
        part.p[2] = p->p[8];
        fill(&part, sink, ctx, s);
        return;
    }
    {
        u16 command[19];
        s16 ymin = VIEW_H, ymax = 0;
        command[0] = p->flags & FACE_CHECKER ? 4 : 2;
        command[1] = p->count;
        command[2] = pattern(p->color, p->flags, 0);
        for (i = 0; i < p->count; i++) {
            command[3 + i * 2] = p->p[i].x;
            command[4 + i * 2] = p->p[i].y;
            if (p->p[i].y < ymin)
                ymin = p->p[i].y;
            if (p->p[i].y > ymax)
                ymax = p->p[i].y;
        }
        if (ymin == ymax)
            return;
        if ((u32)s->spans + (ymax - ymin) > MAX_SPANS) {
            s->overflow = 1;
            return;
        }
        sink(command, 3 + p->count * 2, ctx);
        s->commands++;
        s->spans += ymax - ymin;
    }
}
static u16 clip_near(const Wide *in, u16 n, Wide *out, s32 near) {
    u16 i, m = 0;
    for (i = 0; i < n; i++) {
        Wide a = in[i], b = in[i + 1 == n ? 0 : i + 1];
        u16 ai = a.z >= near, bi = b.z >= near;
        if (ai)
            out[m++] = a;
        if (ai != bi) {
            Wide q;
            q.x = interpolate(a.x, b.x, near - a.z, b.z - a.z);
            q.y = interpolate(a.y, b.y, near - a.z, b.z - a.z);
            q.z = near;
            out[m++] = q;
        }
    }
    return m;
}
static s32 coord(Point p, u16 axis) {
    return axis ? p.y : p.x;
}
static u16 clip_screen(const Point *in, u16 n, Point *out, u16 axis, s16 bound, u16 greater) {
    u16 i, m = 0;
    for (i = 0; i < n; i++) {
        Point a = in[i], b = in[i + 1 == n ? 0 : i + 1];
        s32 av = coord(a, axis), bv = coord(b, axis);
        u16 ai = greater ? av >= bound : av <= bound, bi = greater ? bv >= bound : bv <= bound;
        if (ai)
            out[m++] = a;
        if (ai != bi) {
            Point q;
            if (axis) {
                q.y = bound;
                q.x = interpolate(a.x, b.x, bound - av, bv - av);
            } else {
                q.x = bound;
                q.y = interpolate(a.y, b.y, bound - av, bv - av);
            }
            out[m++] = q;
        }
    }
    return m;
}

static s32 wheel_cross(Point a, Point b, Point c) {
    return mul16(b.x - a.x, c.y - a.y) - mul16(b.y - a.y, c.x - a.x);
}
/* SCENE_CPU_BEGIN */
#ifndef SCENE_CPU_REFERENCE
static void wheel_sort(Point *p, u16 n) {
    /* Shell-sort the exact lexicographic point order. Equal keys are equal
       points, so changing their relative order cannot change the hull. */
    for (u16 gap = n > 13 ? 13 : 4; gap; gap = gap == 13 ? 4 : gap == 4 ? 1 : 0) {
        for (Point *source = p + (gap < n ? gap : n), *limit = p + n;
             source < limit; source++) {
#ifdef __m68k__
            Point *q = source, *previous;
            u32 value, key;
            /* Big-endian x:y is signed lexicographic after flipping y's sign
               bit. Shift whole four-byte points, avoiding indexed copies. */
            __asm__ volatile(
                "move.l (%[source]),%[value]\n eori.w #0x8000,%[value]\n"
                "1: move.l %[q],%[previous]\n suba.w %[step],%[previous]\n"
                "move.l (%[previous]),%[key]\n eori.w #0x8000,%[key]\n"
                "cmp.l %[value],%[key]\n ble.s 2f\n"
                "move.l (%[previous]),(%[q])\n move.l %[previous],%[q]\n"
                "cmpa.l %[minimum],%[q]\n bcc.s 1b\n"
                "2: eori.w #0x8000,%[value]\n move.l %[value],(%[q])"
                : [q] "+&a"(q), [previous] "=&a"(previous),
                  [value] "=&d"(value), [key] "=&d"(key)
                : [source] "a"(source), [minimum] "a"(p + gap), [step] "d"((u16)(gap * 4))
                : "cc", "memory");
#else
            Point value = *source, *q = source;
            while (q >= p + gap && (q[-gap].x > value.x ||
                   (q[-gap].x == value.x && q[-gap].y > value.y))) {
                *q = q[-gap];
                q -= gap;
            }
            *q = value;
#endif
        }
    }
}
static u16 wheel_hull_sorted(Point *p, u16 n, Point *out) {
    /* Walk the hull with pointers, retaining the original cross-product tests
       and sorted point sequence without repeated index/address expansion. */
    if (!n)
        return 0;
    Point *end = out;
    const Point *source = p, *limit = p + n;
    while (source < limit) {
        while (end >= out + 2 && wheel_cross(end[-2], end[-1], *source) <= 0)
            end--;
        *end++ = *source++;
    }
    Point *lower = end + 1;
    source = p + n - 1;
    u16 remaining = n - 1;
    while (remaining--) {
        --source;
        while (end >= lower && wheel_cross(end[-2], end[-1], *source) <= 0)
            end--;
        *end++ = *source;
    }
    return end > out + 1 ? (u16)(end - out) - 1 : 0;
}
static u16 wheel_hull(Point *p, u16 n, Point *out) {
    wheel_sort(p,n);
    return wheel_hull_sorted(p,n,out);
}
#else /* SCENE_CPU_REFERENCE */
static u16 wheel_hull(Point *p, u16 n, Point *out) {
    u16 i;
    for (i = 1; i < n; i++) {
        Point v = p[i];
        s16 j = i;
        while (j && (p[j - 1].x > v.x || (p[j - 1].x == v.x && p[j - 1].y > v.y))) {
            p[j] = p[j - 1];
            j--;
        }
        p[j] = v;
    }
    /* Walk the hull with pointers, retaining the original cross-product tests
       and sorted point sequence without repeated index/address expansion. */
    if (!n)
        return 0;
    Point *end = out;
    const Point *source = p, *limit = p + n;
    while (source < limit) {
        while (end >= out + 2 && wheel_cross(end[-2], end[-1], *source) <= 0)
            end--;
        *end++ = *source++;
    }
    Point *lower = end + 1;
    source = p + n - 1;
    u16 remaining = n - 1;
    while (remaining--) {
        --source;
        while (end >= lower && wheel_cross(end[-2], end[-1], *source) <= 0)
            end--;
        *end++ = *source;
    }
    return end > out + 1 ? (u16)(end - out) - 1 : 0;
}
#endif /* SCENE_CPU_REFERENCE */
/* SCENE_CPU_END */
static void wheel_polygon(const Point *points, u16 n, u8 color, RasterSink sink, void *ctx,
                          RenderStats *stats) {
    Point a[40], b[40];
    Polygon part;
    if (n < 3)
        return;
    u16 outside = 0, shared = 15;
    s16 xmin = points[0].x, xmax = xmin, ymin = points[0].y, ymax = ymin;
    for (u16 i = 0; i < n; i++) {
        s16 x = points[i].x, y = points[i].y;
        u16 code = (x < 0 ? 1 : 0) | (x > VIEW_W ? 2 : 0) |
                   (y < 0 ? 4 : 0) | (y > VIEW_H ? 8 : 0);
        outside |= code;
        shared &= code;
        if (x < xmin) xmin = x;
        if (x > xmax) xmax = x;
        if (y < ymin) ymin = y;
        if (y > ymax) ymax = y;
    }
    /* Intersections stay within the original bounds when both differences
       fit signed words. Preserve the legacy wrapped interpolation path for
       wider diagnostic inputs; otherwise skip only identity clipping planes. */
    if ((s32)xmax - xmin > 32767 || (s32)ymax - ymin > 32767) {
        outside = 15;
        shared = 0;
    }
    if (shared)
        return;
    const Point *clipped = points;
    Point *destination = a;
    for (u16 plane = 0; plane < 4 && n; plane++)
        if (outside & (1 << plane)) {
            n = clip_screen(clipped, n, destination, plane >> 1,
                            plane == 1 ? VIEW_W : plane == 3 ? VIEW_H : 0, !(plane & 1));
            clipped = destination;
            destination = destination == a ? b : a;
        }
    /* Raster edge scratch shares IRAM with the point array: at most eight
       vertices per command. Convex fans need only a second piece for a hull. */
    part.color = color;
    part.flags = color > 15 ? FACE_CHECKER : 0;
    for (u16 first = 1; first + 1 < n; first += 6) {
        u16 end = first + 6 < n ? first + 6 : n - 1;
        part.p[0] = clipped[0];
        part.count = 1;
        for (u16 i = first; i <= end; i++)
            part.p[part.count++] = clipped[i];
        fill(&part, sink, ctx, stats);
    }
}
/* SCENE_CPU_BEGIN */
#ifndef SCENE_CPU_REFERENCE
/* The fallback used to construct three hulls even if their complete source
   cloud lay beyond the same viewport plane. Every hull is a subset of this
   cloud. Keep the legacy path when either coordinate span can wrap a signed
   subtraction: wheel_polygon deliberately retains that diagnostic behaviour. */
/* Each rounded perimeter offset is bounded by |u|+|v|+2. Inner-ring
   coefficients have magnitude below one, so the same bound covers the hub.
   Require nonwrapping source differences, coordinates and union spans on BOTH
   axes before using it: the legacy clipping guard also inspects both axes. */
static u16 wheel_bounds_outside(const Point *points) {
    u16 outside = 0;
    for (u16 axis = 0; axis < 2; axis++) {
        s32 center = axis ? points[0].y : points[0].x;
        s32 rear = axis ? points[3].y : points[3].x;
        s32 u = (axis ? points[1].y : points[1].x) - center;
        s32 v = (axis ? points[2].y : points[2].x) - center;
        s32 radius = (u < 0 ? -u : u) + (v < 0 ? -v : v) + 2;
        s32 low = (center < rear ? center : rear) - radius;
        s32 high = (center > rear ? center : rear) + radius;
        if (low < -32768L || high > 32767 || high-low > 32767)
            return 0;
        if (high < 0 || low > (axis ? VIEW_H : VIEW_W))
            outside = 1;
    }
    return outside;
}
static u16 wheel_outside(const Point *points) {
    u16 shared = 15;
    s16 xmin = points[0].x, xmax = xmin, ymin = points[0].y, ymax = ymin;
    for (u16 i = 0; i < 48; i++) {
        s16 x = points[i].x, y = points[i].y;
        shared &= (x < 0 ? 1 : 0) | (x > VIEW_W ? 2 : 0) |
                  (y < 0 ? 4 : 0) | (y > VIEW_H ? 8 : 0);
        if (!shared) return 0;
        if (x < xmin) xmin = x;
        if (x > xmax) xmax = x;
        if (y < ymin) ymin = y;
        if (y > ymax) ymax = y;
    }
    return (s32)xmax-xmin <= 32767 && (s32)ymax-ymin <= 32767;
}
#else /* SCENE_CPU_REFERENCE */

#endif /* SCENE_CPU_REFERENCE */
/* SCENE_CPU_END */
static void wheel_fill(const Polygon *p, RasterSink sink, void *ctx, RenderStats *stats) {
    Point vertices[48], candidates[32], hull[64];
    u16 step = 2, n = 0;
    s16 rx = (p->p[1].x > p->p[0].x ? p->p[1].x - p->p[0].x : p->p[0].x - p->p[1].x) +
             (p->p[2].x > p->p[0].x ? p->p[2].x - p->p[0].x : p->p[0].x - p->p[2].x) + 2;
    s16 ry = (p->p[1].y > p->p[0].y ? p->p[1].y - p->p[0].y : p->p[0].y - p->p[1].y) +
             (p->p[2].y > p->p[0].y ? p->p[2].y - p->p[0].y : p->p[0].y - p->p[2].y) + 2;
    if (p->p[0].x >= rx && p->p[0].x <= VIEW_W - rx && p->p[3].x >= rx &&
        p->p[3].x <= VIEW_W - rx && p->p[0].y >= ry && p->p[0].y <= VIEW_H - ry &&
        p->p[3].y >= ry && p->p[3].y <= VIEW_H - ry) {
        u8 side = p->wheel_colors >> 8, hub = p->wheel_colors & 255;
        u16 command[12] = {6, pattern(p->color, FACE_CHECKER, 0), pattern(side, FACE_CHECKER, 0),
                           pattern(hub, FACE_CHECKER, 0)};
        for (u16 i = 0; i < 4; i++) {
            command[4 + i * 2] = p->p[i].x;
            command[5 + i * 2] = p->p[i].y;
        }
        if ((u32)stats->spans + (u16)ry * 8 > MAX_SPANS) {
            stats->overflow = 1;
            return;
        }
        sink(command, 12, ctx);
        stats->commands++;
        stats->spans += ry * 8;
        return;
    }
/* SCENE_CPU_BEGIN */
#ifndef SCENE_CPU_REFERENCE
#ifndef __m68k__
    /* Seed the output for compilers that cannot infer nonempty rings. */
    hull[0] = (Point){0, 0};
#endif
    /* An on-screen centre proves that a whole-cloud rejection cannot help. */
    u16 outside_centers =
        (p->p[0].x < 0 || p->p[0].x > VIEW_W || p->p[0].y < 0 || p->p[0].y > VIEW_H) &&
        (p->p[3].x < 0 || p->p[3].x > VIEW_W || p->p[3].y < 0 || p->p[3].y > VIEW_H);
    if (outside_centers && wheel_bounds_outside(p->p))
        return;
    geometry_wheel_vertices(p->p, vertices);
    if (outside_centers && wheel_outside(vertices))
        return;
    for (u16 i = 0; i < 16; i++)
        if (vertices[i].x - p->p[0].x > 8 || p->p[0].x - vertices[i].x > 8 ||
            vertices[i].y - p->p[0].y > 8 || p->p[0].y - vertices[i].y > 8)
            step = 1;
    /* The tread is the union of a ring and its translation. Sort the front
       once, derive the translated ring and merge the two sorted sequences.
       Wrapped translation is checked and re-sorted if it changes ordering.
       The resulting exact point sequence feeds the original hull walk. */
    for (u16 i = 0; i < 16; i += step) vertices[n++] = vertices[i];
    wheel_sort(vertices,n);
    s16 dx = p->p[3].x-p->p[0].x, dy = p->p[3].y-p->p[0].y;
    u16 ordered = 1;
    for (u16 i = 0; i < n; i++) {
        vertices[32+i] = (Point){vertices[i].x+dx,vertices[i].y+dy};
        if (i && (vertices[31+i].x > vertices[32+i].x ||
            (vertices[31+i].x == vertices[32+i].x && vertices[31+i].y > vertices[32+i].y)))
            ordered = 0;
    }
    if (!ordered) wheel_sort(vertices+32,n);
    u16 front = 0, back = 0, merged = 0;
    while (front < n && back < n) {
        Point a = vertices[front], b = vertices[32+back];
        if (a.x < b.x || (a.x == b.x && a.y <= b.y)) {
            candidates[merged++] = a; front++;
        } else {
            candidates[merged++] = b; back++;
        }
    }
    while (front < n) candidates[merged++] = vertices[front++];
    while (back < n) candidates[merged++] = vertices[32+back++];
    u16 h = wheel_hull_sorted(candidates,merged,hull);
    wheel_polygon(hull,h,p->color,sink,ctx,stats);
    h = wheel_hull_sorted(vertices,n,hull);
    wheel_polygon(hull,h,p->wheel_colors>>8,sink,ctx,stats);
    for (u16 i = 0,j = 0; i < 16; i += step,j++) candidates[j] = vertices[16+i];
    h = wheel_hull(candidates,n,hull);
    wheel_polygon(hull,h,p->wheel_colors&255,sink,ctx,stats);
#else /* SCENE_CPU_REFERENCE */
    geometry_wheel_vertices(p->p, vertices);
    for (u16 i = 0; i < 16; i++)
        if (vertices[i].x - p->p[0].x > 8 || p->p[0].x - vertices[i].x > 8 ||
            vertices[i].y - p->p[0].y > 8 || p->p[0].y - vertices[i].y > 8)
            step = 1;
    for (u16 i = 0; i < 16; i += step) {
        candidates[n++] = vertices[i];
        candidates[n++] = vertices[i + 32];
    }
    u16 h = wheel_hull(candidates, n, hull);
    wheel_polygon(hull, h, p->color, sink, ctx, stats);
    /* Filled outer disk plus hub is the opaque equivalent of Stunts' two
       half-annulus side polygons, with fewer edge setups and no overdraw seam. */
    for (u16 layer = 0; layer < 2; layer++) {
        n = 0;
        for (u16 i = 0; i < 16; i += step)
            candidates[n++] = vertices[layer * 16 + i];
        h = wheel_hull(candidates, n, hull);
        wheel_polygon(hull, h, layer ? p->wheel_colors & 255 : p->wheel_colors >> 8, sink, ctx,
                      stats);
    }
#endif /* SCENE_CPU_REFERENCE */
/* SCENE_CPU_END */
}
#ifndef SVP_GEOMETRY
/* Original polygon_insert_newest: normal primitives search from the current
   shape's predecessor; children append at the insertion cursor. An invisible
   normal primitive suppresses its children. Tessellation stays one primitive. */
static u16 primitive_order(u16 n) {
    u16 i, shape = 65535, tail = MAX_POLYGONS, predecessor = tail, cursor = tail;
    u16 normal = 255, primitive = 65535, next, count = 0;
    polygon_next[tail] = 65535;
    for (i = 0; i < n; i++) {
        const Polygon *p = polygons + i;
        u16 object = p->order >> FACE_ORDER_BITS;
        u16 own = p->queue_tag & 255, parent = p->queue_tag >> 8;
        if (p->queue_tag == QUEUE_TAG_UNGROUPED)
            own = parent = 256 + (p->order & (MAX_INSTANCE_FACES - 1));
        if (object != shape) {
            shape = object;
            predecessor = cursor = tail;
            normal = 255;
            primitive = 65535;
        }
        if (own == parent)
            normal = own;
        else if (parent != normal)
            continue;
        if (!p->unsorted && own == parent && own != primitive) {
            cursor = predecessor;
            next = polygon_next[cursor];
            while (next != 65535 && (s16)polygons[next].depth >= (s16)p->depth) {
                cursor = next;
                next = polygon_next[cursor];
            }
        } else
            next = polygon_next[cursor];
        polygon_next[i] = next;
        polygon_next[cursor] = i;
        if (next == 65535)
            tail = i;
        cursor = i;
        primitive = own;
    }
    for (next = polygon_next[MAX_POLYGONS]; next != 65535; next = polygon_next[next])
        indices[count++] = next;
    return count;
}
#endif
void geometry_render(const Instance *objects, u16 count, const Camera *camera, RasterSink sink,
                     void *ctx, RenderStats *stats) {
    u16 k, i, j, npoly = 0, order_base = 0, face_loop, face_count;
    RenderStats zero = {0};
    /* Track objects repeatedly use four quarter-turn headings. Cache exact
       flat matrices for this camera only; arbitrary angles safely replace a slot. */
#ifndef SVP_GEOMETRY
    s16 flat_matrix[4][9];
    u16 flat_yaw[4], flat_valid = 0;
    s16 cy = cosine(camera->yaw), sy = trig(camera->yaw);
#else
    u16 chunk_end = 0;
#endif
    s16 cp = cosine(camera->pitch), sp = trig(camera->pitch);
    static Background cached_background;
    static u16 cached_pitch, cached_roll, cached_focal, cached_yaw, cached_detail, background_valid;
    u16 roll = camera->roll & 1023;
    s16 cr = cosine(roll), sr = trig(roll);
    *stats = zero;
    if (count > MAX_INSTANCES || camera->near_z != 64 || camera->focal != 168) {
        stats->overflow = 1;
        return;
    }
    {
        /* Legacy split metadata has no finite crossing at vertical pitch.
           Saturate before division: even one angle away from a pole must
           remain inside the 68000 DIVS quotient range. Plane B independently
           evaluates the full sky/ground normal, including inverted views. */
        s16 denominator = cp;
        s32 numerator = mul16(sp, camera->focal);
        if (denominator < 0) {
            denominator = -denominator;
            numerator = -numerator;
        }
        if (!denominator)
            stats->horizon = sp < 0 ? VIEW_H : 0;
        else if (numerator >= (s32)denominator * (VIEW_H / 2))
            stats->horizon = 0;
        else if (numerator <= -(s32)denominator * (VIEW_H / 2))
            stats->horizon = VIEW_H;
        else
            stats->horizon = VIEW_H / 2 - div16(numerator, denominator);
    }
    if (!background_valid || cached_pitch != camera->pitch || cached_roll != roll ||
        cached_focal != camera->focal || cached_yaw != camera->yaw ||
        cached_detail != camera->background_detail) {
        background_update(&cached_background, camera->background_detail, camera->yaw, cp, sp, cr,
                          sr, camera->focal);
        cached_yaw = camera->yaw;
        cached_detail = camera->background_detail;
        cached_pitch = camera->pitch;
        cached_roll = roll;
        cached_focal = camera->focal;
        background_valid = 1;
    }
    stats->background = &cached_background;
#ifdef SVP_GEOMETRY
    svp_frame_begin();
#endif
    for (k = 0; k < count; k++) {
        const Instance *o = objects + k;
        const Mesh *m = o->mesh;
        order_base = k << FACE_ORDER_BITS;
        if (m->vertex_count > MAX_MESH_VERTICES || m->face_count > MAX_INSTANCE_FACES ||
            !o->scale_q8 || o->scale_q8 > 256) {
            stats->overflow = 1;
            return;
        }
#ifdef SVP_GEOMETRY
        if (k == chunk_end) {
            PROFILE(20);
            chunk_end = svp_batch(objects, count, k, camera);
            PROFILE(21);
        }
        face_count = svp_batch_select(k, stats, fallback_faces);
        if (svp_error) {
            stats->overflow = 1;
            return;
        }
#else
        PROFILE(20);
        {
            Transform t;
            s16 wx = o->position.x - camera->position.x, wy = o->position.y - camera->position.y,
                wz = o->position.z - camera->position.z;
            s16 vz = q14(mul16(wx, sy) + mul16(wz, cy));
            if (o->pitch || o->roll) {
                s16 view[9] = {cy,
                               0,
                               -sy,
                               q14(mul16(sp, sy)),
                               cp,
                               q14(mul16(sp, cy)),
                               q14(mul16(cp, sy)),
                               -sp,
                               q14(mul16(cp, cy))};
                s16 local[9];
                geometry_rotation(local, o->yaw, o->pitch, o->roll);
                matrix_product(t.matrix, view, local);
            } else {
                u16 yaw = (o->yaw - camera->yaw) & 1023, slot = yaw >> 8;
                if (!(flat_valid & (1 << slot)) || flat_yaw[slot] != yaw) {
                    s16 co = cosine(yaw), si = trig(yaw), *m = flat_matrix[slot];
                    m[0] = co;
                    m[1] = 0;
                    m[2] = si;
                    m[3] = q14(-mul16(sp, si));
                    m[4] = cp;
                    m[5] = q14(mul16(sp, co));
                    m[6] = q14(-mul16(cp, si));
                    m[7] = -sp;
                    m[8] = q14(mul16(cp, co));
                    flat_yaw[slot] = yaw;
                    flat_valid |= 1 << slot;
                }
                for (i = 0; i < 9; i++)
                    t.matrix[i] = flat_matrix[slot][i];
            }
            if (o->scale_q8 != 256)
                for (i = 0; i < 9; i++)
                    t.matrix[i] = mul16(t.matrix[i], o->scale_q8) / 256;
            t.translation.x = q14(mul16(wx, cy) - mul16(wz, sy));
            t.translation.y = q14(mul16(wy, cp) + mul16(vz, sp));
            t.translation.z = q14(-mul16(wy, sp) + mul16(vz, cp));
            if (roll) {
                for (i = 0; i < 3; i++) {
                    s16 x = t.matrix[i], y = t.matrix[3 + i];
                    t.matrix[i] = q14(mul16(cr, x) + mul16(sr, y));
                    t.matrix[3 + i] = q14(-mul16(sr, x) + mul16(cr, y));
                }
                s16 x = t.translation.x, y = t.translation.y;
                t.translation.x = q14(mul16(cr, x) + mul16(sr, y));
                t.translation.y = q14(-mul16(sr, x) + mul16(cr, y));
            }
            geometry_accelerate(m, &t, camera, VERTEX_OUTPUT);
        }
        PROFILE(21);
#endif
        PROFILE(25);
#ifndef SVP_GEOMETRY
        face_count = m->face_count;
#endif
        for (face_loop = 0; face_loop < face_count; face_loop++) {
#ifdef SVP_GEOMETRY
            i = fallback_faces[face_loop];
#else
            i = face_loop;
#endif
            const Face *f = m->faces + i;
            Wide a[5], b[5];
            RenderVertex face_vertices[4], anchor;
            Point p[9], q[9];
            u16 n = f->count, unclipped = 1, clip_or = 0, clip_and = 65535;
            s32 depth = 0, area = 0;
#ifndef SVP_GEOMETRY
            stats->input_faces++;
#endif
            if (f->count == FACE_WHEEL) {
                RenderVertex v[6];
                u16 invalid = 0, side;
                for (j = 0; j < 6; j++) {
                    fetch_vertex(f->v[j], v + j);
                    invalid |= v[j].clip & (16 | 32 | 64);
                }
                if (invalid) {
                    stats->rejected++;
                    continue;
                }
                side = wheel_cross(v[0].screen, v[1].screen, v[2].screen) > 0 ? 0 : 3;
                if (npoly == CPU_POLYGONS) {
                    stats->overflow = 1;
                    return;
                }
                Polygon *wheel = polygons + npoly;
                wheel->count = FACE_WHEEL;
                wheel->color = f->color;
                wheel->flags = f->flags;
                wheel->wheel_colors = f->wheel_colors;
                wheel->depth = v[side].camera.z;
                wheel->order = order_base + i;
                wheel->queue_tag = f->queue_tag;
                wheel->unsorted = o->flags & 1;
                for (j = 0; j < 3; j++)
                    wheel->p[j] = v[side + j].screen;
                wheel->p[3] = v[3 - side].screen;
                indices[npoly] = npoly;
                npoly++;
                continue;
            }
            if (n > 4) {
                stats->overflow = 1;
                return;
            }
            for (j = 0; j < n; j++) {
                fetch_vertex(f->v[j], face_vertices + j);
                a[j] = face_vertices[j].camera;
                depth += a[j].z;
                if (a[j].z < camera->near_z)
                    unclipped = 0;
                clip_or |= face_vertices[j].clip;
                clip_and &= face_vertices[j].clip;
            }
            if (clip_or & 64) {
                stats->overflow = 1;
                return;
            }
            if (clip_and || (clip_or & 32)) {
                stats->rejected++;
                continue;
            }
            if (f->depth_vertex < m->vertex_count) {
                fetch_vertex(f->depth_vertex, &anchor);
                depth = anchor.camera.z;
            } else
                depth /= n;
            if (unclipped) {
                for (j = 0; j < n; j++)
                    b[j] = a[j];
            } else if (n == 1) {
                if (a[0].z < camera->near_z)
                    n = 0;
                else
                    b[0] = a[0];
            } else if (n == 2) {
                if (a[0].z < camera->near_z && a[1].z < camera->near_z)
                    n = 0;
                else {
                    for (j = 0; j < 2; j++) {
                        b[j] = a[j];
                        if (a[j].z < camera->near_z) {
                            Wide t = a[1 - j];
                            b[j].x =
                                interpolate(a[j].x, t.x, camera->near_z - a[j].z, t.z - a[j].z);
                            b[j].y =
                                interpolate(a[j].y, t.y, camera->near_z - a[j].z, t.z - a[j].z);
                            b[j].z = camera->near_z;
                        }
                    }
                }
            } else
                n = clip_near(a, n, b, camera->near_z);
            if (!n) {
                stats->rejected++;
                continue;
            }
            for (j = 0; j < n; j++) {
                s32 x;
                s32 y;
                if (unclipped) {
                    p[j] = face_vertices[j].screen;
                    continue;
                }
                x = VIEW_W / 2 + project(b[j].x, camera->focal, b[j].z);
                y = VIEW_H / 2 - project(b[j].y, camera->focal, b[j].z);
                /* Bound projected coordinates to avoid 16-bit wrap before clipping. */
                if (x < -16384)
                    x = -16384;
                if (x > 16383)
                    x = 16383;
                if (y < -16384)
                    y = -16384;
                if (y > 16383)
                    y = 16383;
                p[j].x = x;
                p[j].y = y;
            }
            if (n >= 3) {
                for (j = 0; j < n; j++)
                    area += (s32)p[j].x * p[j + 1 == n ? 0 : j + 1].y -
                            (s32)p[j + 1 == n ? 0 : j + 1].x * p[j].y;
                if (!(f->flags & 1) && area <= 0) {
                    stats->backfaces++;
                    continue;
                }
                {
                    u16 inside = 1;
                    for (j = 0; j < n; j++)
                        if (p[j].x < 0 || p[j].x > VIEW_W || p[j].y < 0 || p[j].y > VIEW_H)
                            inside = 0;
                    if (!inside) {
                        n = clip_screen(p, n, q, 0, 0, 1);
                        n = clip_screen(q, n, p, 0, VIEW_W, 0);
                        n = clip_screen(p, n, q, 1, 0, 1);
                        n = clip_screen(q, n, p, 1, VIEW_H, 0);
                    }
                }
            } else if (n == 1) {
                if (p[0].x < 0 || p[0].x >= VIEW_W || p[0].y < 0 || p[0].y >= VIEW_H)
                    n = 0;
            } else { /* Liang-Barsky-style endpoint clipping, four half planes. */
                u16 axis, side;
                for (axis = 0; axis < 2 && n; axis++)
                    for (side = 0; side < 2 && n; side++) {
                        s32 bound = side ? (axis ? VIEW_H - 1 : VIEW_W - 1) : 0,
                            av = coord(p[0], axis), bv = coord(p[1], axis);
                        u16 ai = side ? av <= bound : av >= bound,
                            bi = side ? bv <= bound : bv >= bound;
                        if (!ai && !bi)
                            n = 0;
                        else if (ai != bi) {
                            u16 v = ai ? 1 : 0;
                            Point a0 = p[0], b0 = p[1];
                            if (axis) {
                                p[v].y = bound;
                                p[v].x = interpolate(a0.x, b0.x, bound - av, bv - av);
                            } else {
                                p[v].x = bound;
                                p[v].y = interpolate(a0.y, b0.y, bound - av, bv - av);
                            }
                        }
                    }
            }
            if (!n) {
                stats->rejected++;
                continue;
            }
            if (npoly == CPU_POLYGONS) {
                stats->overflow = 1;
                return;
            }
            polygons[npoly].count = n;
            polygons[npoly].color = f->color;
            polygons[npoly].flags = f->flags;
            polygons[npoly].depth = depth;
            polygons[npoly].order = order_base + i;
            polygons[npoly].queue_tag = f->queue_tag;
            polygons[npoly].unsorted = o->flags & 1;
            for (j = 0; j < n; j++)
                polygons[npoly].p[j] = p[j];
            indices[npoly] = npoly;
            npoly++;
        }
    }
    PROFILE(22);
    stats->polygons += npoly;
#ifndef SVP_GEOMETRY
    npoly = primitive_order(npoly);
#else
    for (i = 0; i < npoly; i++)
        indices[i] = i;
#endif
    PROFILE(23);
    for (i = 0; i < npoly; i++) {
        const Polygon *p = polygons + indices[i];
#ifdef GEOMETRY_QUEUE_TRACE
        extern void geometry_queue_trace(u16, u16);
        geometry_queue_trace(p->order, p->queue_tag);
#endif
#ifdef SVP_GEOMETRY
        svp_record_begin(p->depth, p->order, p->queue_tag, p->unsorted, stats->commands);
#endif
        fill(p, sink, ctx, stats);
#ifdef SVP_GEOMETRY
        svp_record_end(stats->commands);
#endif
    }
    PROFILE(24);
}
