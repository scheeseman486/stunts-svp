/* Exercise the production matrix/projection entry, including arbitrary AL bits. */
#include "engine/types.h"
#define W(a) (*(volatile u16 *)(a))
#define L(a) (*(volatile u32 *)(a))
static void wait(u16 expected) {
    u32 timeout = 10000000;
    while (!(W(0xa15004) & 1) && --timeout) {}
    if (!timeout || W(0xa15000) != expected) {
        L(0xff0000) = 0x4641494c;
        for (;;) {}
    }
}
void video_vblank(void) {}
void main(void) {
    const volatile u16 *input = (const volatile u16 *)0x40000;
    volatile u16 *dram = (volatile u16 *)0x300000;
    volatile u16 *config = dram + 0xf800;
    u16 groups = *input++, output = 0;
    W(0xc00004) = 0x8004;
    W(0xc00004) = 0x8104;
    W(0xc00004) = 0x8c00;
    wait(0xb007);
    while (groups--) {
        u16 n = *input++;
        config[0] = 0x8001;
        for (u16 i = 0; i < 12; i++) config[5+i] = *input++;
        u32 source = (u32)input / 2;
        config[1] = source;
        config[2] = 0x0800 | (source >> 16);
        config[3] = n;
        config[4] = 0xe000;
        input += n * 3;
        (void)W(0xa15004);
        W(0xa15000) = 0x8001;
        wait(0x8001);
        for (u16 i = 0; i < n*6; i++) dram[0x100 + output++] = dram[0xe000+i];
    }
    W(0xff0010) = output;
    W(0xff0012) = 0x100;
    W(0xc00004) = 0x9c28;
    L(0xff0000) = 0x53565021;
    for (;;) {}
}
