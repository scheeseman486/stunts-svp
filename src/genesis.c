#include "genesis.h"
#include "engine/scene.h"
#include "video_mode.h"
#include "frame_queue.h"
static u16 artwork_phase[2], artwork_active, pending_artwork, pending_artwork_phase;
static u16 artwork_origin, pending_artwork_origin;
#ifdef TEST_LATE_VINT
static u16 test_artwork_change;
#endif
static void fifo(void) {
    while (!(CTRL & 0x200)) {
    }
}
static void vram(u16 addr) {
    L(0xc00004) = 0x40000000 | ((u32)(addr & 0x3fff) << 16) | (addr >> 14);
}
void svp_wait(u16 expected) {
    u32 timeout = 10000000;
    while (!(STATUS & 1) && --timeout) {
    }
    META[12] = XST;
    if (!timeout || META[12] != expected) {
        RESULT = 0x4641494c;
        MARK(255);
        for (;;) {
        }
    }
}
/* Only the geometry batch owner uses this wait. Its callback may advance
   simulation in main RAM, but must not touch prepared geometry or SVP ports. */
void svp_wait_serviced(u16 expected, void (*service)(void)) {
    u32 timeout = 10000000;
    u16 slice = 1;
    while (!(STATUS & 1) && --timeout) {
        if (!--slice) {
            service();
            slice = 128;
        }
    }
    META[12] = XST;
    if (!timeout || META[12] != expected) {
        RESULT = 0x4641494c;
        MARK(255);
        for (;;) {}
    }
}
void video_init(void) {
    u16 table, row, col;
    W(0x31f244) = 1; /* Exact dictionary uploads in both video regions. */
    CTRL = 0x8004;
    CTRL = 0x8104;
    CTRL = VIDEO_MODE_H32;
    CTRL = 0x8a00; /* H counter zero also exposes every active-line boundary to tests. */
    CTRL = 0x8230;
    CTRL = 0x8405; /* Plane B: A000; separate from the foreground map and pixel banks. */
    CTRL = 0x857e;
    CTRL = 0x8d38; /* Double-buffered line-scroll tables: E000 and E400. */
    CTRL = 0x9011; /* Both planes: 64 x 64 cells; Plane B wraps over 512 pixels horizontally. */
    CTRL = 0x8f02;
    /* Reset scroll, window and backdrop registers explicitly. */
    CTRL = 0x8300;
    CTRL = 0x8700;
    CTRL = 0x8b03; /* Native per-line H scroll; whole-plane V scroll remains zero. */
    CTRL = 0x9100;
    CTRL = 0x9200;
    L(0xc00004) = 0xc0000000;
    for (col = 0; col < 16; col++)
        DATA = scene_color(col);
    L(0xc00004) = 0x40000010; /* VSRAM write: clear both planes and all scroll cells. */
    for (row = 0; row < 40; row++)
        DATA = 0;
    vram(0xf000);
    for (row = 0; row < 0x800; row++)
        DATA = 0;
    /* Opaque black foreground borders hide Plane B outside the world viewport. */
    L(0xc00004) = 0xc0220000; /* Palette 1, entry 1: black, but nontransparent. */
    DATA = 0;
    vram(0xff00);
    for (row = 0; row < 16; row++)
        DATA = 0x1111;
    vram(0xa000);
    for (row = 0; row < 24; row++)
        for (col = 0; col < 64; col++)
            DATA = row >= 24 || col < 32 ? 0x740 : 0x741;
    for (row = 0; row < BACKGROUND_MAP_WORDS; row++)
        DATA = background_maps[row];
    vram(0xc000);
    for (row = 0; row < 64; row++)
        for (col = 0; col < 64; col++) {
            /* Hidden Plane B rows also hold patterns, whose data can decode as
               high-priority names. Keep the opaque border above both planes. */
            u16 tile = 0xa7f8;
            if (row >= 4 && row < 24)
                tile = (col / 32) * 640 + ((row - 4) / 2) * 64 + (col & 31) * 2 + ((row - 4) & 1);
            DATA = tile;
            if (row >= 4 && row < 24) {
                u16 offset = (row - 4) * 64 + col;
                W(0x30a000UL + (u32)offset * 2) = tile;
                W(0x30aa00UL + (u32)offset * 2) = tile;
            }
        }
    vram(0xe000);
    for (table = 0; table < 2; table++)
        for (row = 0; row < 256; row++) {
            DATA = table * 256; /* Foreground bank selected by its horizontal half. */
            DATA = 0;
        }
    /* Load after both maps: the hidden pattern banks occupy undisplayed map
       rows. The visible fallback starts at row 4 and scenery at row 24. */
    {
        const u16 *common = background_common;
        const u16 *variant = background_banks + 3 * BACKGROUND_BANK_TILES * 16;
        for (row = 0; row < BACKGROUND_COMMON_TILES + 2 * BACKGROUND_BANK_TILES; row++) {
            if (!row || row == 160 || row == 304)
                vram(background_tile_address(row));
            const u16 *source = row < BACKGROUND_COMMON_TILES ? common + row * 16
                : variant + ((row - BACKGROUND_COMMON_TILES) % BACKGROUND_BANK_TILES) * 16;
            for (col = 0; col < 16; col++)
                DATA = source[col];
        }
    }
    artwork_active = 0;
    artwork_origin = 0;
    artwork_phase[0] = artwork_phase[1] = 3;
    fifo();
}
static __inline__ __attribute__((always_inline)) void dma(u32 source, u16 destination, u16 bytes) {
    u16 length = bytes / 2 + 1, guard;
    source >>= 1;
    destination -= 2;
    L(0xc00004) = ((u32)(destination & 0x3fff) << 16) | (destination >> 14);
    guard = DATA;
    CTRL = 0x9300 | (length & 255);
    CTRL = 0x9400 | (length >> 8);
    CTRL = 0x9500 | (source & 255);
    CTRL = 0x9600 | ((source >> 8) & 255);
    CTRL = 0x9700 | ((source >> 16) & 127);
    L(0xc00004) = 0x40000080 | ((u32)(destination & 0x3fff) << 16) | (destination >> 14);
    while (CTRL & 2) {
    }
    fifo();
    vram(destination);
    DATA = guard;
    fifo();
}
/* VDP DMA wraps its source inside each 128KB bank. Rotated ROM patches can
   straddle that boundary; the two bounded transfers preserve the destination
   guard independently. Foreground DRAM transfers already stay in one bank. */
static void dma_artwork(u32 source, u16 destination, u16 bytes) {
    u32 remaining = 0x20000 - (source & 0x1ffff);
    if (bytes > remaining) {
        dma(source, destination, remaining);
        source += remaining;
        destination += remaining;
        bytes -= remaining;
    }
    dma(source, destination, bytes);
}
#define UPLOAD_META ((volatile u16 *)0xff0050)
volatile u32 video_refreshes, video_ticks;
static volatile u16 upload_state;
static u16 upload_offset, upload_chunk, upload_phase, upload_rate, upload_bytes;
static u16 upload_combined_pixel_limit;
/* The DSP packs its completed bank in place before CPU preparation. */
static u16 foreground_prepare(u16 base) {
    volatile u16 *config = (volatile u16 *)0x31f240;
    MARK(48);
    u16 count = config[1];
    if (!count || count > 640 || (base != 0 && base != 0x5000)) {
        RESULT = 0x4641494c;
        MARK(255);
        for (;;) {
        }
    }
    u16 bytes = count * 32;
    fifo();
    META[10] = bytes;
    MARK(49);
    return bytes;
}
static s16 background_keys[2][6];
static u16 background_valid;
static u16 pending_vertical[16], pending_detailed, active_vertical[16], active_detailed,
    pending_changed;
/* Called only after the previous upload has flipped. CPU port writes prepare
   an invisible scroll table; VINT sees upload_state=0 and only reads status.
   No active-display DMA, H40 entry or visible scroll-table edit is involved. */
static void background_prepare(const Background *background) {
    u16 bank = META[2] != 0, changed = !(background_valid & (1 << bank));
    const s16 *key = background->key;
    for (u16 i = 0; i < 6; i++)
        changed |= background_keys[bank][i] != key[i];
    if (!changed)
        return;
    MARK(41);
    CTRL = 0x8f04;
    vram((bank ? 0xe400 : 0xe000) + BACKGROUND_SCREEN_TOP * 4 + 2);
    for (u16 i = 0; i < BACKGROUND_LINES; i++)
        DATA = background->scroll[i];
    CTRL = 0x8f02;
    fifo();
    for (u16 i = 0; i < 6; i++)
        background_keys[bank][i] = key[i];
    background_valid |= 1 << bank;
    MARK(42);
}
static u16 interrupt_mask(void) {
    u16 previous;
    __asm__ volatile("move.w %%sr,%0\n move.w #0x2700,%%sr" : "=d"(previous)::"memory", "cc");
    return previous;
}
static void interrupt_restore(u16 mask) {
    __asm__ volatile("move.w %0,%%sr" ::"d"(mask) : "memory", "cc");
}
void video_pipeline_start(void) {
    u16 pal = (*(volatile u8 *)0xa10001) & 0x40;
    upload_state = 0;
    upload_offset = 0;
    background_valid = 0;
    /* Reserve 128 bytes below the benchmark ceilings for setup and H32 latch.
       NTSC's fourth short chunk replaces the old flip-only refresh. */
    upload_chunk = pal ? 5504 : 6720;
    /* Include both DMA setups, H32 latch and the early presentation commit,
       rather than spending the entire blanking window on pixel traffic.
       Artwork-map changes keep their separately qualified final window. */
    upload_combined_pixel_limit = 4096 - 2560;
    upload_phase = 0;
    upload_rate = pal ? 50 : 60;
    video_refreshes = video_ticks = 0;
    CTRL = 0x8230; /* plane A starts at C000; the display remains blank until the first flip */
    CTRL = 0x8134; /* DMA and vertical interrupt enabled; display starts at the first flip */
    interrupt_restore(0x2000);
}
void video_queue(const Background *background) {
    u16 i, mask;
    while (upload_state) {
    }
    background_prepare(background);
    upload_bytes = foreground_prepare(META[2]);
    pending_detailed = background->mode;
    pending_changed = pending_detailed != active_detailed;
    for (i = 0; i < 16; i++) {
        pending_vertical[i] = background->detailed ? background->vertical[i] : 0;
        pending_changed |= pending_vertical[i] != active_vertical[i];
    }
    pending_artwork = artwork_active;
    pending_artwork_phase = artwork_phase[artwork_active];
    pending_artwork_origin = artwork_origin;
    if (background->detailed) {
        pending_artwork_origin = background->origin;
        pending_artwork_phase = background->phase;
        if (artwork_phase[artwork_active] != pending_artwork_phase)
            pending_artwork ^= 1;
    }
#ifdef TEST_LATE_VINT
    /* Keep diagnostic predicate work out of the narrow VBlank admission
       window; the IRQ still exercises the production late-entry guard. */
    test_artwork_change = pending_artwork != artwork_active || pending_artwork_origin != artwork_origin;
#endif
    {
        const volatile u16 *source = META;
        volatile u16 *destination = UPLOAD_META;
        /* upload_state remains zero: VINT may update slot 15, but cannot
           consume these fields before the final atomic state publication. */
        __asm__ volatile(".rept 15\n move.w (%0)+,(%1)+\n .endr"
                         : "+a"(source), "+a"(destination) :: "memory", "cc");
    }
    UPLOAD_META[10] = 0;
    upload_offset = 0;
    mask = interrupt_mask();
    upload_state = artwork_phase[pending_artwork] != pending_artwork_phase ? 4 : 1;
    interrupt_restore(mask);
}
u16 video_available(void) {
    return upload_state == 0;
}
void video_drain(void) {
    while (upload_state) {
    }
}
void video_vblank(void) {
    u16 hv, artwork_patched = 0;
    /* VINT can be delayed by a masked critical section. Start a full chunk
       only near the beginning of VBlank, retaining the measured DMA margin.
       Reading the real HV counter also rejects a stale interrupt in active
       display. Deferred chunks retain ownership and retry next refresh. */
    (void)CTRL;
#ifdef TEST_LATE_VINT
    {
        static u16 delayed;
        if (!delayed && upload_state == 1 && UPLOAD_META[3] == 3 && !upload_offset) {
            u16 late_line = upload_rate == 50 ? 236 : 228;
            while ((W(0xc00008) >> 8) < late_line) {
            }
            delayed = 1;
            MARK(18);
        }
        static u16 artwork_delayed;
        u16 bit = upload_state == 4 ? 1 : upload_state == 3 && test_artwork_change ? 2 : 0;
        if (bit && !(artwork_delayed & bit)) {
            while ((W(0xc00008) >> 8) < (upload_rate == 50 ? 236 : 228)) {}
            artwork_delayed |= bit;
            MARK(18);
        }
    }
#endif
    hv = W(0xc00008);
    UPLOAD_META[15] = hv;
    if ((upload_state == 1 || upload_state == 3 || upload_state == 4) && !video_enter_h40()) {
        MARK(19);
    } else if (upload_state == 4) {
        /* Only the hidden pattern bank changes. The old map, scroll and
           foreground remain valid for every refresh while this is staged. */
        const u16 *source = background_banks + pending_artwork_phase * BACKGROUND_BANK_TILES * 16;
        u16 slot = BACKGROUND_COMMON_TILES + pending_artwork * BACKGROUND_BANK_TILES;
        u16 left = background_counts_data[1], pattern_bytes = left * 32;
        UPLOAD_META[10] = (pending_artwork << 8) | pending_artwork_phase;
        UPLOAD_META[11] = pattern_bytes;
        MARK(70);
        while (left) {
            u16 count = (slot < 160 ? 160 : slot < 304 ? 304 : 320) - slot;
            if (count > left)
                count = left;
            dma_artwork((u32)source, background_tile_address(slot), count * 32);
            source += count * 16;
            slot += count;
            left -= count;
        }
        MARK(71);
        artwork_phase[pending_artwork] = pending_artwork_phase;
        /* ROM artwork uses two DMA commands, so the single-DRAM-transfer
           ceilings do not apply. A 1024-byte pixel tail retains measured
           NTSC H32-latch headroom in the mixed-source window. */
        u16 length = 4832 - pattern_bytes;
        u16 base = UPLOAD_META[2];
        if (length > upload_bytes)
            length = upload_bytes;
        UPLOAD_META[10] = 0;
        UPLOAD_META[11] = length;
        MARK(13);
        MARK(14);
        dma(0x300000 + base, base, length);
        video_leave_h40();
        MARK(15);
        upload_offset = length;
        upload_state = length == upload_bytes ? 3 : 1;
    } else if (upload_state == 3) {
upload_names:;
        u16 base = UPLOAD_META[2];
        UPLOAD_META[10] = 0x8000; /* Metadata transfer; pixel offsets stay unambiguous. */
        UPLOAD_META[11] = 2560;
        MARK(51);
        MARK(14);
        dma(base ? 0x30aa00UL : 0x30a000UL, 0xc200, 2560);
        /* Keep H40 until an optional artwork-map patch below; both transfers
           together are 4352 bytes, within the smaller PAL DMA allowance. */
        if (pending_artwork == artwork_active && pending_artwork_origin == artwork_origin)
            video_leave_h40();
        MARK(15);
        MARK(52);
        UPLOAD_META[10] = 0;
        UPLOAD_META[11] = upload_bytes;
        MARK(16);
        if (pending_artwork != artwork_active || pending_artwork_origin != artwork_origin) {
            const u16 *source = background_patches +
                ((u32)(pending_artwork_origin / 16) * 2 + pending_artwork) * BACKGROUND_PATCH_WORDS;
            UPLOAD_META[10] = (pending_artwork << 8) | pending_artwork_phase;
            UPLOAD_META[11] = BACKGROUND_PATCH_WORDS * 2;
            MARK(72);
            dma_artwork((u32)source, 0xa000 + BACKGROUND_PATCH_FIRST_ROW * 128, BACKGROUND_PATCH_WORDS * 2);
            video_leave_h40();
            MARK(73);
            artwork_patched = 1;
            artwork_origin = pending_artwork_origin;
            UPLOAD_META[10] = 0;
            UPLOAD_META[11] = upload_bytes;
        }
        upload_state = 2;
    } else if (upload_state == 1) {
        u16 length = upload_bytes - upload_offset, base = UPLOAD_META[2];
        u16 combine = length <= upload_combined_pixel_limit &&
            pending_artwork == artwork_active && pending_artwork_origin == artwork_origin;
        FRAME_QUEUE_LIMIT(length, upload_chunk);
        if (!upload_offset)
            MARK(13);
        UPLOAD_META[10] = upload_offset;
        UPLOAD_META[11] = length;
        MARK(14);
        dma(0x300000 + base + upload_offset, base + upload_offset, length);
        /* Restore even on the final chunk. H32 must settle before active line 0. */
        if (!combine)
            video_leave_h40();
        MARK(15);
        upload_offset += length;
        if (upload_offset == upload_bytes) {
            upload_state = 3; /* Freeze pixels before the final short name-map DMA. */
            /* Both immutable snapshots are already owned by this upload. The
               existing early admission covers the bounded pair; restore H32
               after the names, then use the unchanged presentation guard. */
            if (combine)
                goto upload_names;
        }
    }
    /* Commit only in early physical VBlank. In particular, do not use H-counter
       timing immediately after the H40-to-H32 transition to justify a late flip.
       A late complete DMA retains ownership until the following VBlank. */
    if (upload_state == 2) {
        u16 changed = pending_changed;
        /* A complete column-scroll commit needs an early physical blanking window.
           Late final DMA completion keeps the old frame and retries next VBlank. */
        u16 line = W(0xc00008) >> 8;
        if (!artwork_patched && (!(CTRL & VIDEO_STATUS_VBLANK) || line < 224 || line > 248))
            goto vblank_done;
        if (changed) {
            CTRL = 0x8f04;
            L(0xc00004) = 0x40020010;
            for (u16 i = 0; i < 16; i++) {
                DATA = pending_vertical[i];
                active_vertical[i] = pending_vertical[i];
            }
            CTRL = 0x8f02;
            CTRL = 0x8b00 | pending_detailed;
            active_detailed = pending_detailed;
            fifo();
        }
        CTRL = 0x8d38 | (UPLOAD_META[2] ? 1 : 0);
        CTRL = 0x8174;
        artwork_active = pending_artwork;
        MARK(17);
        upload_state = 0;
    }
vblank_done:
    /* Admit DMA before clock bookkeeping consumes the narrow early-blank
       window. Main code observes these counters only after IRQ return. */
    video_refreshes++;
    upload_phase += 20;
    if (upload_phase >= upload_rate) {
        upload_phase -= upload_rate;
        video_ticks++;
    }
}
