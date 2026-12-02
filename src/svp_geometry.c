#include "genesis.h"
#include "svp_geometry.h"
/* Legacy single-mesh probe entry. Production rendering uses bounded batches
   below; retained results remain live until CPU fallbacks have consumed them. */
void geometry_accelerate(const Mesh *mesh, const Transform *t, const Camera *c, RenderVertex *out) {
    static u16 counter;
    u16 i;
    u16 seq = 0x8000 | (++counter & 0x3fff);
    u32 source = (u32)mesh->vertices / 2;
    volatile u16 *config = (volatile u16 *)0x31f000;
    (void)c;
    (void)out;
    config[0] = seq;
    config[1] = mesh->vertex_dram ? mesh->vertex_dram : source;
    config[2] = mesh->vertex_dram ? 0x0818 : 0x0800 | (source >> 16);
    config[3] = mesh->vertex_count;
    config[4] = 0xe000;
    for (i = 0; i < 9; i++)
        config[5 + i] = t->matrix[i];
    config[14] = t->translation.x;
    config[15] = t->translation.y;
    config[16] = t->translation.z;
    (void)STATUS;
    XST = seq;
    svp_wait(seq);
}

u16 svp_draw_cursor, svp_record_count, svp_error;
void (*svp_geometry_service)(void);
static void add_spans(RenderStats *stats, u16 count) {
    if ((u32)stats->spans + count > MAX_SPANS)
        stats->overflow = 1;
    else
        stats->spans += count;
}
static u16 active_vertices = 0xe000;
static u16 batch_start, batch_depth, batch_order, batch_commands, batch_tag, batch_flags;
#define BATCH_MAX 32
#define BATCH_WORDS 48
typedef struct { const Mesh *mesh; u16 scratch; } DescriptorCache;
static DescriptorCache descriptor_cache[BATCH_MAX];
static u16 next_command(u16 operation) {
    static u16 count;
    return operation | (++count & 0xfff);
}
void svp_frame_begin(void) {
    svp_draw_cursor = 0x6006;
    svp_record_count = 0;
    svp_error = 0;
}
void svp_submit(const u16 *words, u16 n, void *ctx) {
    volatile u16 *dest = (volatile u16 *)(0x300000 + (u32)svp_draw_cursor * 2);
    (void)ctx;
    if (svp_draw_cursor + n > 0x9000) {
        svp_error = 1;
        return;
    }
    svp_draw_cursor += n;
#ifdef __m68k__
    /* Preserve word-sized DRAM transactions and source order. Four copies
       amortize the loop branch without introducing a long-write bus path. */
    while (n >= 4) {
        __asm__ volatile(".rept 4\n move.w (%0)+,(%1)+\n .endr"
                         : "+a"(words), "+a"(dest) :: "memory", "cc");
        n -= 4;
    }
#endif
    while (n--)
        *dest++ = *words++;
}
void svp_record_begin(u16 depth, u16 order, u16 tag, u16 unsorted, u16 commands) {
    batch_start = svp_draw_cursor;
    batch_depth = depth;
    batch_order = order;
    batch_commands = commands;
    batch_tag = tag;
    batch_flags = unsorted ? 0x8000 : 0;
}
void svp_record_end(u16 commands) {
    volatile u16 *record = (volatile u16 *)(0x318000 + (u32)svp_record_count * 10);
    u16 count = commands - batch_commands, words = svp_draw_cursor - batch_start;
    if (svp_record_count >= 512 || words >= 0x800 || count > 16 || (!count != !words)) {
        svp_error = 1;
        return;
    }
    record[0] = batch_depth;
    record[1] = batch_order;
    record[2] = batch_start;
    /* Four spare length bits carry the additional commands in a wheel batch.
       Visibility-only and ordinary one-command records retain their old form. */
    record[3] = words | (count ? (count - 1) << 11 : 0) | batch_flags;
    record[4] = batch_tag;
    svp_record_count++;
}
u16 svp_frame_finish(u16 sequence, u16 base, u16 commands, u16 horizon) {
    volatile u16 *config = (volatile u16 *)0x31f000;
    u16 request = next_command(0x2000);
    /* Flattened jobs start at 9000 and contain no more words than the source
       stream (including its six-word header). Long streams can overwrite the
       BA00..BFFF descriptor arena. Invalidate before handing it to the sorter. */
    if (svp_draw_cursor > 0x8a00)
        for (u16 i = 0; i < BATCH_MAX; i++)
            descriptor_cache[i].mesh = 0;
    config[0] = request;
    config[1] = svp_record_count;
    config[2] = sequence;
    config[3] = base / 2;
    config[4] = commands;
    config[5] = 0; /* Plane B supplies sky/ground through transparent pixels. */
    config[6] = 0;
    config[7] = horizon;
    (void)STATUS;
    XST = request;
    svp_wait(request);
    return config[4];
}
u16 svp_faces(const Mesh *mesh, u16 order, u16 flags, RenderStats *stats, u16 *fallback) {
    volatile u16 *config = (volatile u16 *)0x31f000;
    const volatile u16 *indices = (const volatile u16 *)0x31a800;
    u16 request = next_command(0x4000), i, n;
    u32 source = (u32)mesh->svp_faces / 2;
    config[0] = request;
    config[1] = source;
    config[2] = 0x0800 | (source >> 16);
    config[3] = mesh->face_count;
    config[4] = 0xe000;
    config[5] = svp_draw_cursor;
    config[6] = 0xc000 + svp_record_count * 5;
    config[7] = order;
    config[8] = 0xd400;
    config[9] = 0xca00;
    config[10] = 0x9000;
    config[11] = flags;
    (void)STATUS;
    XST = request;
    svp_wait(request);
    svp_draw_cursor = config[1];
    svp_record_count += config[3];
    stats->commands += config[3];
    n = config[4];
    stats->rejected += config[5];
    stats->backfaces += config[6];
    stats->polygons += config[7];
    add_spans(stats, config[8]);
    svp_error |= config[9];
    for (i = 0; i < n; i++) {
        u16 index = *indices++;
        if (index >= mesh->face_count) {
            svp_error = 1;
            return 0;
        }
        fallback[i] = index;
    }
    return n;
}

void svp_vertex(u16 index, RenderVertex *out) {
    const volatile u16 *result =
        (const volatile u16 *)(0x300000 + (u32)active_vertices * 2 + (u32)index * 12);
    out->camera.x = *result++;
    out->camera.y = *result++;
    out->camera.z = *result++;
    out->screen.x = *result++;
    out->screen.y = *result++;
    out->clip = *result++;
}

/* Descriptors occupy BA00..BFFF; retained vertices/indices use 9000..B9FF.
   Sort reuses that arena only after all CPU fallback vertices were consumed. */
static u16 batch_first, batch_count;
u16 svp_batch(const Instance *objects, u16 count, u16 first, const Camera *camera) {
    volatile u16 *header = (volatile u16 *)0x31f200;
    u16 end = first, scratch = 0x9000;
    batch_first = first;
    for (; end < count && end - first < BATCH_MAX; end++) {
        const Instance *o = objects + end;
        const Mesh *m = o->mesh;
        u16 words = m->vertex_count * 6 + m->face_count;
        volatile u16 *d = (volatile u16 *)(0x317400 + (u32)(end - first) * BATCH_WORDS * 2);
        if (!m->vertex_count || !m->face_count || m->vertex_count > MAX_MESH_VERTICES ||
            m->face_count > MAX_INSTANCE_FACES || !o->scale_q8 || o->scale_q8 > 256) {
            svp_error = 1;
            return first;
        }
        if (scratch + words > 0xba00)
            break;
        DescriptorCache *cached = descriptor_cache + (end - first);
        /* Cache only ROM-resident Mesh structures. Posed meshes and mutable
           caller-owned descriptors always refresh, even if their address stays
           the same across a car/menu change. Order/flags and transforms remain
           per-submission writes. The DSP leaves these eight input words intact. */
        if (cached->mesh != m || cached->scratch != scratch) {
            u32 source = (u32)m->vertices / 2, faces = (u32)m->svp_faces / 2;
            d[0] = m->vertex_dram ? m->vertex_dram : source;
            d[1] = m->vertex_dram ? 0x0818 : 0x0800 | (source >> 16);
            d[2] = m->vertex_count;
            d[3] = scratch;
            d[4] = faces;
            d[5] = 0x0800 | (faces >> 16);
            d[6] = m->face_count;
            d[9] = scratch + m->vertex_count * 6;
            cached->mesh = (u32)m < 0x200000UL ? m : 0;
            cached->scratch = scratch;
        }
        d[7] = end << FACE_ORDER_BITS;
        d[8] = o->flags;
        d[10] = o->position.x - camera->position.x;
        d[11] = o->position.y - camera->position.y;
        d[12] = o->position.z - camera->position.z;
        d[13] = o->yaw;
        d[14] = o->pitch;
        d[15] = o->roll;
        d[16] = o->scale_q8;
        d[17] = camera->yaw;
        d[18] = camera->pitch;
        d[19] = camera->roll;
        scratch += words;
    }
    batch_count = end - first;
    if (!batch_count) {
        svp_error = 1;
        return first;
    }
    header[3] = 0;
    header[0] = batch_count;
    header[1] = svp_draw_cursor;
    header[2] = 0xc000 + svp_record_count * 5;
    u16 request = next_command(0x1000);
    (void)STATUS;
    META[10] = batch_count;
    META[11] = first;
    MARK(43);
    XST = request;
    if (svp_geometry_service)
        svp_wait_serviced(request, svp_geometry_service);
    else
        svp_wait(request);
    MARK(44);
    svp_draw_cursor = header[1];
    if (header[2] < 0xc000 || header[2] > 0xca00 || (header[2] - 0xc000) % 5)
        svp_error = 1;
    svp_record_count = (header[2] - 0xc000) / 5;
    return end;
}
u16 svp_batch_select(u16 index, RenderStats *stats, u16 *fallback) {
    if (index < batch_first || index - batch_first >= batch_count) {
        svp_error = 1;
        return 0;
    }
    const volatile u16 *d =
        (const volatile u16 *)(0x317400 + (u32)(index - batch_first) * BATCH_WORDS * 2);
    active_vertices = d[3];
    u16 n = d[35];
    if (n > d[6]) {
        svp_error = 1;
        return 0;
    }
    stats->input_faces += d[6];
    stats->commands += d[34];
    stats->rejected += d[36];
    stats->backfaces += d[37];
    stats->polygons += d[38];
    add_spans(stats, d[39]);
    svp_error |= d[40];
    const volatile u16 *indices = (const volatile u16 *)(0x300000 + (u32)d[9] * 2);
    for (u16 i = 0; i < n; i++) {
        fallback[i] = indices[i];
        if (fallback[i] >= d[6])
            svp_error = 1;
    }
    return n;
}
