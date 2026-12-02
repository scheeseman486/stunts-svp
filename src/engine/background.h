#ifndef STUNTS_BACKGROUND_H
#define STUNTS_BACKGROUND_H
#include "types.h"
#include "../../generated/background-assets/assets.h"
#define BACKGROUND_LINES 160
#define BACKGROUND_SCREEN_TOP 32
#define BACKGROUND_SPLIT 256
#define BACKGROUND_MAP_MASK 511
#define BACKGROUND_PANORAMA_WIDTH 416
#define BACKGROUND_SKY 13
#define BACKGROUND_GROUND 10
/* Bound the visible stair between native 16-pixel V-scroll columns. Diagnostic
   builds override this to inspect the quality beyond the shipping limit. */
#ifndef BACKGROUND_MAX_COLUMN_STEP
#define BACKGROUND_MAX_COLUMN_STEP 6
#endif
#define BACKGROUND_DETAIL_TOP 192
#define BACKGROUND_DETAIL_HORIZON 352
#define BACKGROUND_MAX_HORIZON 160
#define BACKGROUND_COMMON_TILES 81
#define BACKGROUND_BANK_TILES 119
#define BACKGROUND_MAP_WORDS 2560
/* BACKGROUND_ROWS_BEGIN */
#ifndef BACKGROUND_PATCH_REFERENCE
/* Rows 31..39 are initialized once and invariant for every origin/bank.
   The generator rejects artwork that changes any omitted row. */
#define BACKGROUND_PATCH_FIRST_ROW 40
#define BACKGROUND_PATCH_WORDS 320
#else /* BACKGROUND_ROWS_REFERENCE */
#define BACKGROUND_PATCH_FIRST_ROW 31
#define BACKGROUND_PATCH_WORDS 896
#endif /* BACKGROUND_ROWS_REFERENCE */
/* BACKGROUND_ROWS_END */
/* Pattern storage: E800..FBFF; unused Plane A rows 28..63; unused Plane B
   rows 0..3. Both displayed planes read only their owned visible map rows. */
static __inline__ u16 background_tile_address(u16 slot) {
    return slot < 160 ? 0xe800 + slot * 32
         : slot < 304 ? 0xce00 + (slot - 160) * 32 : 0xa000 + (slot - 304) * 32;
}
typedef struct {
    s16 key[6]; /* Projected normal X/Y, pitch sine, focal length, heading, scenery mode. */
    u16 scroll[BACKGROUND_LINES];
    u16 vertical[16], detailed, mode, phase, origin;
} Background;
/* A vertical sky/ground split is shifted independently on every scanline.
   Exact quotient/remainder stepping costs two divisions per changed camera,
   then additions and one carry test per line. No division by cos(roll). */
static __inline__ void background_begin(Background *out, s16 cp, s16 sp, s16 cr, s16 sr,
                                        u16 focal) {
    s16 a = ((s32)cp * sr) >> 14, b = ((s32)cp * cr) >> 14;
    out->key[0] = a;
    out->key[1] = b;
    out->key[2] = sp;
    out->key[3] = focal;
    out->key[4] = out->key[5] = 0;
    out->detailed = 0;
    out->mode = 3;
    out->phase = 3;
    out->origin = 0;
    for (u16 i = 0; i < 16; i++)
        out->vertical[i] = 0;
}
static __inline__ void background_horizon(Background *out) {
    s16 a = out->key[0], b = out->key[1], sp = out->key[2];
    u16 focal = out->key[3];
    if (!a) {
        s32 h = b ? 80 - (s32)sp * focal / b : (sp < 0 ? BACKGROUND_LINES : 0);
        for (u16 y = 0; y < BACKGROUND_LINES; y++) {
            u16 sky = b >= 0 ? y < h : y >= h;
            out->scroll[y] = sky ? 0 : BACKGROUND_SPLIT;
        }
        return;
    }
    s16 den = a < 0 ? -a : a, step = a < 0 ? -b : b;
    s32 numerator = (s32)a * 128 - (s32)b * 80 + (s32)sp * focal;
    if (a < 0)
        numerator = -numerator;
    s32 q = numerator / den, dq = (s32)step / den;
    s16 r = numerator - q * den, dr = step - dq * den;
    if (r < 0) {
        q--;
        r += den;
    }
    if (dr < 0) {
        dq--;
        dr += den;
    }
    for (u16 y = 0; y < BACKGROUND_LINES; y++) {
        s32 cut = q + (a > 0 || r != 0);
        if (cut < 0)
            cut = 0;
        if (cut > BACKGROUND_SPLIT)
            cut = BACKGROUND_SPLIT;
        out->scroll[y] = (cut - (a < 0 ? BACKGROUND_SPLIT : 0)) & BACKGROUND_MAP_MASK;
        q += dq;
        r += dr;
        if (r >= den) {
            r -= den;
            q++;
        }
    }
}
static __inline__ void background_build(Background *out, s16 cp, s16 sp, s16 cr, s16 sr,
                                        u16 focal) {
    background_begin(out, cp, sp, cr, sr, focal);
    background_horizon(out);
}
/* Center heading zero on the same 3/4-panorama landmark as the old 512px
   art. The viewport occupies the middle of a circular 512px tilemap window,
   leaving room for both signs of horizontal shear. Origin stays 16-aligned
   so pre-sheared odd/even strips retain their parity at every heading wrap. */
static __inline__ s16 background_heading(Background *out, u16 yaw) {
    /* Positive view yaw moves world geometry left. Advance the sampled
       panorama coordinate with yaw so its fixed landmarks also move left. */
    u16 left = 184 + (((u32)(yaw & 1023) * 13) >> 5);
    if (left >= BACKGROUND_PANORAMA_WIDTH)
        left -= BACKGROUND_PANORAMA_WIDTH;
    u16 origin = (left & ~15) + 320;
    if (origin >= BACKGROUND_PANORAMA_WIDTH)
        origin -= BACKGROUND_PANORAMA_WIDTH;
    out->origin = origin;
    return -96 - (left & 15);
}
/* Native 16-pixel V-scroll columns approximate small scenery tilts. The
   simple per-line split remains available for every angle and extreme pitch. */
static __inline__ void background_detail(Background *out, u16 enabled, u16 yaw, s16 cp, s16 sp,
                                         s16 cr, s16 sr, u16 focal) {
    if (!enabled || cr <= 0 || cp <= 0)
        return;
    if (!sr) {
        s32 h = 80 - (s32)sp * focal / cp;
        if (h < 0 || h > BACKGROUND_MAX_HORIZON)
            return;
        out->detailed = 1;
        out->key[4] = yaw & 1023;
        out->key[5] = 1;
        for (u16 i = 0; i < 16; i++)
            out->vertical[i] = BACKGROUND_DETAIL_HORIZON - BACKGROUND_SCREEN_TOP - h;
        u16 scroll = background_heading(out, yaw) & BACKGROUND_MAP_MASK;
        for (u16 y = 0; y < BACKGROUND_LINES; y++)
            out->scroll[y] = scroll;
        return;
    }
    s32 b = ((s32)cp * cr) >> 14, a = ((s32)cp * sr) >> 14;
    s32 magnitude = a < 0 ? -a : a;
    if (b <= 0 || magnitude * 16 > b * BACKGROUND_MAX_COLUMN_STEP)
        return;
    s32 center = 80 * b - (s32)sp * focal;
    /* Check the complete sampled footprint before changing any column. Rows
       192..255 are sky guards; the fallback uses only source rows 32..191. */
    if (center - magnitude * 124 < 0 ||
        center + magnitude * 124 > b * BACKGROUND_MAX_HORIZON)
        return;
    s32 delta = a >= 0 ? (a * 8 + b / 2) / b : -((-a * 8 + b / 2) / b);
    if (delta < -3 || delta > 3)
        return;
    out->phase = delta + 3;
    /* VSRAM samples the first 8-pixel strip's center. The artwork shifts the
       second strip by round(8*a/b), preserving native 16-pixel fetches. */
    s32 numerator = center - a * 124;
    s32 q = numerator / b, dq = (a * 16) / b;
    s16 r = numerator - q * b, dr = a * 16 - dq * b;
    if (dr < 0) {
        dq--;
        dr += b;
    }
    for (u16 i = 0; i < 16; i++) {
        out->vertical[i] = BACKGROUND_DETAIL_HORIZON - BACKGROUND_SCREEN_TOP - q;
        q += dq;
        r += dr;
        if (r >= b) {
            r -= b;
            q++;
        }
    }
    out->detailed = 1;
    out->key[4] = yaw & 1023;
    out->key[5] = sr ? 2 : 1;
    out->mode = sr ? 7 : 3;
    /* Match the vertical shear's a/b slope and pivot at the projected horizon,
       keeping heading anchored there as pitch changes. Round to the nearest
       16 pixels (at most 8 pixels of error), retaining H32's safe fine phase.
       Exact quotient/remainder stepping needs no per-line multiply/divide. */
    s32 horizon = center / b, denominator = b * 16;
    numerator = (s32)(background_heading(out, yaw) + 8) * b + a * horizon;
    q = numerator / denominator;
    s32 remainder = numerator - q * denominator;
    if (remainder < 0) {
        q--;
        remainder += denominator;
    }
    for (u16 y = 0; y < BACKGROUND_LINES; y++) {
        out->scroll[y] = (q * 16) & BACKGROUND_MAP_MASK;
        remainder -= a;
        if (remainder < 0) {
            remainder += denominator;
            q--;
        } else if (remainder >= denominator) {
            remainder -= denominator;
            q++;
        }
    }
}
/* Try the artwork first. A successful detail pass avoids generating and then
   overwriting the entire simple-horizon scroll table. Both paths are pure
   functions of this camera, independent of frame submission/history. */
static __inline__ void background_update(Background *out, u16 enabled, u16 yaw, s16 cp, s16 sp,
                                         s16 cr, s16 sr, u16 focal) {
    background_begin(out, cp, sp, cr, sr, focal);
    background_detail(out, enabled, yaw, cp, sp, cr, sr, focal);
    if (!out->detailed)
        background_horizon(out);
}
static __inline__ u16 background_color(const Background *background, u16 x, u16 y) {
    u16 source_x = (x - background->scroll[y]) & BACKGROUND_MAP_MASK;
    if (!background->detailed)
        return source_x < BACKGROUND_SPLIT ? BACKGROUND_SKY : BACKGROUND_GROUND;
    source_x = (source_x + background->origin) % BACKGROUND_PANORAMA_WIDTH;
    s16 source_y = (y + BACKGROUND_SCREEN_TOP + background->vertical[x / 16]) & 511;
    if (source_x & 8)
        source_y -= (s16)background->phase - 3;
    if (source_y < 256)
        return BACKGROUND_SKY; /* Extended sky guard, never an artwork index. */
    if (source_y > 511)
        return BACKGROUND_GROUND;
    u16 tile = background_names[((source_y - 256) / 8) * 64 + source_x / 8] - 0x740;
    u16 word = background_patterns[tile * 16 + (source_y & 7) * 2 + ((source_x & 7) / 4)];
    return (word >> (12 - (source_x & 3) * 4)) & 15;
}
#endif
