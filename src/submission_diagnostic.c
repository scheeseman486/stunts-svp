/* Compare cached submission with the original uncached backend on real cores.
   Mesh records and geometry live at fixed ROM addresses in every variant. */
#include "genesis.h"
#include "svp_geometry.h"
#define ROM_A ((const Mesh *)0x40000)
#define ROM_B ((const Mesh *)0x40020)
static Instance objects[32];
static Mesh mutable_mesh;
static u16 output;
void *memcpy(void *destination, const void *source, __SIZE_TYPE__ n) {
    u8 *d = destination;
    const u8 *s = source;
    while (n--) *d++ = *s++;
    return destination;
}
void video_vblank(void) {}
void svp_wait(u16 expected) {
    u32 timeout = 10000000;
    while (!(STATUS & 1) && --timeout) {}
    if (!timeout || XST != expected) {
        RESULT = 0x4641494c;
        for (;;) {}
    }
}
void svp_wait_serviced(u16 expected, void (*service)(void)) {
    (void)service;
    svp_wait(expected);
}
static void capture(u16 word) { W(0x300200UL + (u32)output++ * 2) = word; }
void main(void) {
    Camera camera = {{0,0,0},0,0,168,64,0,1};
    u16 errors = 0;
    CTRL = 0x8004; CTRL = 0x8104; CTRL = 0x8c00;
    svp_wait(0xb007);
    for (u16 round = 0; round < 12; round++) {
        camera.yaw = round * 3;
        camera.pitch = round;
        camera.roll = round * 2;
        for (u16 i = 0; i < 32; i++) {
            const Mesh *mesh = (round == 2 || round == 3) && (i & 1) ? ROM_B : ROM_A;
            objects[i] = (Instance){mesh,{i * 8,0,2000},i,256,0,0,(i + round) & 1};
        }
        if (round == 4 || round == 5) {
            mutable_mesh = *(round == 4 ? ROM_A : ROM_B);
            objects[31].mesh = &mutable_mesh; /* Same address, different contents. */
        }
        if (round == 9) {
            /* Simulate descriptor reuse by a long flattened job stream. The
               next submission must restore this source even when keys match. */
            W(0x317400) += 3;
            svp_frame_begin();
            svp_draw_cursor = 0x8a01;
            (void)svp_frame_finish(100,0,0,80);
        }
        svp_frame_begin();
        u16 first = round == 6 ? 3 : 0;
        u16 end = svp_batch(objects,32,first,&camera);
        errors += end != 32 || svp_error;
        capture(end); capture(svp_error);
        for (u16 i = 0; i < end - first; i++) {
            const volatile u16 *d = (const volatile u16 *)(0x317400UL + (u32)i * 96);
            for (u16 j = 0; j < 20; j++) capture(d[j]);
            for (u16 j = 34; j <= 40; j++) capture(d[j]);
            const volatile u16 *vertices = (const volatile u16 *)(0x300000UL + (u32)d[3] * 2);
            for (u16 j = 0; j < objects[first+i].mesh->vertex_count * 6; j++)
                capture(vertices[j]);
        }
    }
    /* Exercise every remainder in the unrolled CPU word-copy path and both
       surrounding guards, independently of the geometry batch machinery. */
    u16 words[32];
    for (u16 n = 0; n < 32; n++) {
        svp_frame_begin();
        for (u16 i = 0; i < n; i++) words[i] = 0xa000 | (n << 5) | i;
        W(0x30c00a) = 0x1357;
        W(0x30c00cUL + (u32)n * 2) = 0x2468;
        svp_submit(words,n,0);
        errors += svp_draw_cursor != 0x6006+n || svp_error;
        errors += W(0x30c00a) != 0x1357 || W(0x30c00cUL + (u32)n * 2) != 0x2468;
        for (u16 i = 0; i < n; i++) errors += W(0x30c00cUL + (u32)i * 2) != words[i];
    }
    capture(errors);
    META[0] = output; META[1] = 0x100;
    MARK(40); RESULT = 0x53565021;
    for (;;) {}
}
