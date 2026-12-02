/* DOS SDGAME2 fire, composited after geometry and before the SVP tile pack. */
#include "race_fire_assets.h"

typedef struct { s16 left, right, top, bottom; } FireBounds;
/* Two rectangles after the actor mailbox. Only the current batch writes. */
#define crash_fire_bounds ((volatile FireBounds *)0x31f2a0)

static s16 fire_camera_axis(const s16 *row, s16 x, s16 y, s16 z, s16 translation) {
    return q14(mul16(row[0], x) + mul16(row[1], y) + mul16(row[2], z)) + translation;
}

void h40_crash_fire_project(u16 actor, u16 mesh, const volatile s16 *descriptor) {
    const Vec3 *hull = fire_car_bounds[mesh];
    s16 matrix[12];
    for (u16 i = 0; i < 12; ++i)
        matrix[i] = descriptor[i];

    FireBounds box = {VIEW_W, 0, VIEW_H, 0};
    u16 front = 0;
    for (u16 i = 0; i < 8; ++i) {
        s16 x = hull[i & 1].x, y = hull[(i >> 1) & 1].y, z = hull[i >> 2].z;
        s16 depth = fire_camera_axis(matrix + 6, x, y, z, matrix[11]);
        if (depth >= 12) front = 1;
        else depth = 12;
        s16 sx = VIEW_W / 2 + project(fire_camera_axis(matrix, x, y, z, matrix[9]), 168, depth);
        s16 sy = VIEW_H / 2 - project(fire_camera_axis(matrix + 3, x, y, z, matrix[10]), 168, depth);
        if (sx < box.left) box.left = sx;
        if (sx >= box.right) box.right = sx + 1;
        if (sy < box.top) box.top = sy;
        if (sy >= box.bottom) box.bottom = sy + 1;
    }
    volatile FireBounds *out = crash_fire_bounds + actor;
    out->left = box.left;
    out->right = front ? box.right : 0;
    out->top = box.top;
    out->bottom = box.bottom;
}

static u16 fire_piece(FireBounds box, s16 x, s16 y, const RaceFireFrame *art, volatile u16 **tail) {
    if(box.left>=box.right || box.top>=box.bottom)return 0;
    u16 first = box.left >> 2;
    u16 words = ((box.right + 3) >> 2) - first;
    u16 offset = (box.left - x) >> 2;
    static const u16 left_masks[] = {0xffff, 0x0fff, 0x00ff, 0x000f};
    static const u16 right_masks[] = {0xffff, 0xf000, 0xff00, 0xfff0};
    volatile u16 *out = *tail;
    const volatile u16 *limit = (const volatile u16 *)0x317400;
    if (limit - out < 11)
        return 0;
    u32 row_offsets = (u32)(art->rows + box.top - y) >> 1;
    u32 pixels = (u32)(art->patterns + offset) >> 1;
    *out++ = 0;
    *out++ = box.top;
    *out++ = 0x8000 | words;
    *out++ = first;
    *out++ = box.bottom - box.top;
    *out++ = left_masks[box.left & 3];
    *out++ = right_masks[box.right & 3];
    *out++ = row_offsets;
    *out++ = 0x0800 | (row_offsets >> 16);
    *out++ = pixels;
    *out++ = 0x0800 | (pixels >> 16);
    *tail = out;
    return 1;
}

static u16 crash_fire_stamp(FireBounds box, u16 phase, volatile u16 **tail) {
    const volatile u16 *view = (const volatile u16 *)0x31f260;
    if (box.left < (s16)view[1]) box.left = view[1];
    if (box.right > (s16)view[2]) box.right = view[2];
    if (box.top < (s16)view[3]) box.top = view[3];
    if (box.bottom > (s16)view[4]) box.bottom = view[4];
    s16 width = box.right - box.left, height = box.bottom - box.top;
    if (width <= 0 || height <= 0)
        return 0;

    u16 extent = width > height ? width : height;
    u16 size = 0;
    while (size + 1 < sizeof(fire_widths) &&
           2 * extent >= fire_widths[size] + fire_widths[size + 1])
        ++size;
    u16 scaled_width = fire_widths[size];
    const RaceFireFrame *art = &race_fire_frames[size][phase];
    s16 x = (((box.left + box.right) / 2 - art->anchor_x) + 2) & ~3;
    s16 y = (box.top + box.bottom) / 2 - art->anchor_y;
    if (box.left < x) box.left = x;
    if (box.right > x + scaled_width) box.right = x + scaled_width;
    if (box.top < y) box.top = y;
    if (box.bottom > y + art->height) box.bottom = y + art->height;
    if (box.left >= box.right || box.top >= box.bottom)
        return 0;

    s16 mask_left=view[13]*8, mask_right=256-mask_left, mask_top=view[4]-8;
    if(mask_left && box.bottom>mask_top && box.right>mask_left && box.left<mask_right){
        FireBounds piece=box;
        u16 count=0;
        if(box.top<mask_top){
            piece.bottom=mask_top; count=fire_piece(piece,x,y,art,tail);
            box.top=mask_top;
        }
        piece=box;piece.right=mask_left;
        count+=fire_piece(piece,x,y,art,tail);
        box.left=mask_right;
        return count+fire_piece(box,x,y,art,tail);
    }
    return fire_piece(box,x,y,art,tail);
}

u16 h40_crash_fire_append(u16 commands, u16 tick) {
    u16 actors = CRASH_FIRE_ACTORS;
    if (!actors)
        return commands;

    /* The sorter drops hidden child packets and returns the exact end.
       Keep extra jobs below the resident geometry descriptor cache. */
    u16 end = *(volatile u16 *)0x31f29a;
    if (end < 0x9006 || end >= 0xba00)
        return commands;
    volatile u16 *tail = (volatile u16 *)(0x300000UL + (u32)end * 2);
    u16 phase = (tick >> 2) % 3;
    for (u16 car = 0; car < 2; ++car) {
        if (actors & (1 << car)) {
            const volatile FireBounds *source = crash_fire_bounds + car;
            FireBounds box = {source->left, source->right, source->top, source->bottom};
            commands += crash_fire_stamp(box, phase, &tail);
        }
    }
    ((volatile u16 *)0x312000)[2] = commands;
    return commands;
}
