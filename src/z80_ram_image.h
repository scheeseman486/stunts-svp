#ifndef STUNTS_Z80_RAM_IMAGE_H
#define STUNTS_Z80_RAM_IMAGE_H
#include "engine/types.h"

/* The bus bridge accepts byte writes. Move eight bytes per loop to shorten
   the period with interrupts masked and the Z80 stopped. */
static inline void z80_install_image(volatile u8 *ram, const u8 *image, u16 bytes) {
    u16 blocks = bytes >> 3;
    if (blocks) {
        blocks--;
        __asm__ volatile(
            "1:\n"
            ".rept 8\n"
            "move.b (%[source])+,(%[dest])+\n"
            ".endr\n"
            "dbra %[blocks],1b"
            : [source] "+a"(image), [dest] "+a"(ram), [blocks] "+d"(blocks)
            :
            : "memory", "cc");
    }
    for (u16 i = bytes & 7; i; i--) *ram++ = *image++;
    if (bytes == 8192) return;

    /* Both drivers mark their stack with a canary. The mailbox and every
       other byte between the literal program and that stack start at zero. */
    u16 zeros = 0x1f00 - bytes;
    u8 ink = 0;
    for (u16 i = zeros & 7; i; i--) *ram++ = ink;
    blocks = (zeros >> 3) - 1;
    __asm__ volatile(
        "1:\n"
        ".rept 8\n"
        "move.b %[ink],(%[dest])+\n"
        ".endr\n"
        "dbra %[blocks],1b"
        : [dest] "+a"(ram), [blocks] "+d"(blocks)
        : [ink] "d"(ink)
        : "memory", "cc");
    ink = 0xa5;
    blocks = 256/8 - 1;
    __asm__ volatile(
        "1:\n"
        ".rept 8\n"
        "move.b %[ink],(%[dest])+\n"
        ".endr\n"
        "dbra %[blocks],1b"
        : [dest] "+a"(ram), [blocks] "+d"(blocks)
        : [ink] "d"(ink)
        : "memory", "cc");
}
#endif
