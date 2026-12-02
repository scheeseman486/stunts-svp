/* Shared foreground queue policy. The producer freezes its source until the
   VBlank consumer publishes names and releases ownership. Mode-specific DMA
   and presentation remain in the H32 game / H40 menu adapters. */
#ifndef FRAME_QUEUE_H
#define FRAME_QUEUE_H
enum { FRAME_FREE=0, FRAME_PIXELS=1, FRAME_COMMIT=2, FRAME_NAMES=3 };
#define FRAME_QUEUE_LIMIT(length,ceiling) if ((length)>(ceiling)) (length)=(ceiling)
static inline u16 frame_queue_chunk(u16 bytes,u16 offset,u16 ceiling) {
    u16 length=bytes-offset;
    FRAME_QUEUE_LIMIT(length,ceiling);
    return length;
}
#endif
