#ifndef STUNTS_VIDEO_MODE_H
#define STUNTS_VIDEO_MODE_H
#include "engine/types.h"
#define VIDEO_MODE_H32 0x8c00
#define VIDEO_MODE_H40 0x8c81
#define VIDEO_STATUS_VBLANK 8
#define VIDEO_FIRST_BLANK_LINE 224
/* Status bit 3 also rises with display disabled. The real V counter is
   mandatory: only line 224 and the early portion of line 225 admit uploads.
   The 6848-byte NTSC / 5632-byte PAL bounds leave time to restore H32, even at the repeated PAL
   V=224/225 window (physical lines 280/281). The PAL 8-bit counter is ambiguous. Callers hold
   interrupts masked; no other mode writer runs concurrently. */
static __inline__ __attribute__((always_inline)) u16 video_enter_h40(void) {
    volatile u16 *control = (volatile u16 *)0xc00004;
    u16 status = *control, hv = *(volatile u16 *)0xc00008;
    u16 first = (hv >> 8) == VIDEO_FIRST_BLANK_LINE || ((hv >> 8) == VIDEO_FIRST_BLANK_LINE + 1 &&
                                                        ((hv & 255) >= 0x85 || (hv & 255) <= 48));
    if (!(status & VIDEO_STATUS_VBLANK) || !first)
        return 0;
    *control = VIDEO_MODE_H40;
    return 1;
}
static __inline__ __attribute__((always_inline)) void video_leave_h40(void) {
    *(volatile u16 *)0xc00004 = VIDEO_MODE_H32;
}
#endif
