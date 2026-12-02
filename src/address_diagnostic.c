/* Private negative control for the 68000's required odd-word address error. */
#include "engine/types.h"
#define RESULT (*(volatile u32 *)0xff0000)
void video_vblank(void) {}
void address_error(void) {
    *(volatile u32 *)0xff0004 = 0x41444452;
    RESULT = 0x4641494c;
    for (;;) {
    }
}
void main(void) {
    u16 value;
    __asm__ volatile("move.w 0xff0081,%0" : "=d"(value)::"memory");
    *(volatile u16 *)0xff0008 = value;
    RESULT = 0x53565021;
    for (;;) {
    }
}
