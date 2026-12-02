#include "engine/types.h"
#define W(a) (*(volatile u16 *)(a))
#define L(a) (*(volatile u32 *)(a))
static void wait(u16 expected) {
    u32 timeout = 10000000;
    while (!(W(0xa15004) & 1) && --timeout) {
    }
    if (!timeout || W(0xa15000) != expected) {
        L(0xff0000) = 0x4641494c;
        for (;;) {
        }
    }
}
void video_vblank(void) {}
void main(void) {
    u32 i;
    const volatile u16 *input = (const volatile u16 *)0x20000;
    volatile u16 *dram = (volatile u16 *)0x300000;
    wait(0xb007);
    for (i = 0; i < 10UL * 1024; i++)
        dram[i] = input[i];
    W(0x31f000) = 1024;
    W(0xa15000) = 0x1001;
    wait(0x1001);
    W(0xff0010) = 18 * 1024;
    W(0xff0012) = 0x8000;
    W(0xc00004) = 0x9c28;
    L(0xff0000) = 0x53565021;
    for (;;) {
    }
}
