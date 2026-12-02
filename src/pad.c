#include "pad.h"
#define PAD_DATA (*(volatile u8 *)0xa10003)
#define PAD_CONTROL (*(volatile u8 *)0xa10009)
static void settle(void) {
    __asm__ volatile("nop\n nop\n nop\n nop" ::: "memory");
}
void pad_init(void) {
    PAD_CONTROL = 0x40;
    PAD_DATA = 0x40;
}
u16 pad_read(void) {
    u16 high, low;
    PAD_DATA = 0x40;
    settle();
    high = PAD_DATA;
    PAD_DATA = 0;
    settle();
    low = PAD_DATA;
    PAD_DATA = 0x40;
    return ((~high) & 0x3f) | (((~low) & 0x30) << 2);
}
