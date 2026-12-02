/* Read-only host observation of exact production sort/raster overlays. */
#include "video_mode.h"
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
    const volatile u16 *input = (const volatile u16 *)0x20000;
    volatile u16 *dram = (volatile u16 *)0x300000;
    u16 i, mode = *input++, words = 0, base = 0x100;
    W(0xc00004) = 0x8004;
    W(0xc00004) = 0x8104;
    video_leave_h40(); /* This numerical probe never enters H40 or enables display. */
    wait(0xb007);
    W(0x31f244) = 0; /* This probe checks the uncompressed raster kernel. */
    if (!mode) {
        u16 cases = *input++;
        while (cases--) {
            u16 n = *input++;
            volatile u16 *record = dram + 0xc000, *config = dram + 0xf800;
            if (!n || n > 512)
                for (;;) {
                }
            for (i = 0; i < n; i++) {
                *record++ = 100;
                *record++ = *input++;
                *record++ = 0x6006 + i;
                *record++ = 0x8001;
                *record++ = 65535;
                dram[0x6006 + i] = i + 1;
            }
            config[0] = 0x2001;
            config[1] = n;
            config[2] = 1;
            config[3] = 0;
            config[4] = n;
            config[5] = 0xdddd;
            config[6] = 0xaaaa;
            config[7] = 30;
            (void)W(0xa15004);
            W(0xa15000) = 0x2001;
            wait(0x2001);
            dram[base + words++] = n;
            for (i = 0; i < n; i++)
                dram[base + words++] = dram[0x9006 + i];
        }
    } else if (mode == 2) {
        /* Full depth/shape/parent records for the exact sorter differential.
           Each case has one uniform packet length, including long packets. */
        u16 cases = *input++;
        while (cases--) {
            u16 n = *input++, length = *input++, cursor = 0x6006;
            volatile u16 *record = dram + 0xc000, *config = dram + 0xf800;
            if (!n || n > 512 || !length || (u32)n * length > 12282)
                for (;;) {}
            for (i = 0; i < n; i++) {
                *record++ = *input++;
                *record++ = *input++;
                *record++ = cursor;
                *record++ = (*input++ & 0x8000) | length;
                *record++ = *input++;
                for (u16 j = 0; j < length; j++)
                    dram[cursor++] = (i + 1) * 257 + j;
            }
            config[0] = 0x2001; config[1] = n;
            config[2] = 1; config[3] = 0; config[4] = n;
            config[5] = 0xdddd; config[6] = 0xaaaa; config[7] = 30;
            (void)W(0xa15004);
            W(0xa15000) = 0x2001;
            wait(0x2001);
            u16 output = dram[0xf804] * length;
            if ((u32)base + words + 1 + output >= 0x6006)
                for (;;) {}
            dram[base + words++] = output;
            for (i = 0; i < output; i++)
                dram[base + words++] = dram[0x9006 + i];
        }
    } else {
        u16 n = *input++;
        base = input[1];
        for (i = 0; i < n; i++)
            dram[0x9000 + i] = *input++;
        (void)W(0xa15004);
        W(0xa15000) = 1;
        wait(1);
        words = 10240;
        /* The readback observer reserves base=0 as a default-address sentinel. */
        if (!base) {
            for (i = 0; i < words; i++)
                dram[0x3000 + i] = dram[i];
            base = 0x3000;
        }
    }
    W(0xff0010) = words;
    W(0xff0012) = base;
    W(0xc00004) = 0x9c28;
    L(0xff0000) = 0x53565021;
    for (;;) {
    }
}
