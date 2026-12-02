#include "engine/types.h"
void *memcpy(void *dest, const void *src, u32 n) {
    u8 *d = dest;
    const u8 *s = src;
    while (n--)
        *d++ = *s++;
    return dest;
}
void *memset(void *dest, int c, u32 n) {
    u8 *d = dest;
    while (n--)
        *d++ = (u8)c;
    return dest;
}
