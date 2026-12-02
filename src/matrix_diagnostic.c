/* Independent numerical probe: compare production SSP matrices with frozen C results. */
#include "genesis.h"
void video_vblank(void) {}
static void wait(u16 seq) {
    u32 timeout = 10000000;
    while (!(STATUS & 1) && --timeout) {
    }
    if (!timeout || XST != seq) {
        RESULT = 0x4641494c;
        for (;;) {
        }
    }
}
void main(void) {
    const volatile u16 *input = (const volatile u16 *)0x40000;
    volatile u16 *dram = (volatile u16 *)0x300000, *h = dram + 0xf900;
    u16 count = *input++, seq = 0, first = 65535;
    u32 errors = 0;
    CTRL = 0x8004;
    CTRL = 0x8104;
    CTRL = 0x8c00;
    wait(0xb007);
    for (u16 base = 0; base < count;) {
        u16 n = count - base;
        if (n > 32)
            n = 32;
        const volatile u16 *begin = input;
        for (u16 i = 0; i < n; i++) {
            volatile u16 *d = dram + 0xba00 + i * 48;
            for (u16 j = 0; j < 10; j++)
                d[10 + j] = *input++;
            input += 12;
        }
        h[0] = n;
        h[1] = 0x6006;
        h[2] = 0xc000;
        h[3] = 1;
        seq = 0x1000 | ((seq + 1) & 0xfff);
        (void)STATUS;
        XST = seq;
        wait(seq);
        for (u16 i = 0; i < n; i++) {
            volatile u16 *d = dram + 0xba00 + i * 48;
            const volatile u16 *expected = begin + i * 22 + 10;
            for (u16 j = 0; j < 12; j++)
                if (d[20 + j] != expected[j]) {
                    errors++;
                    if (first == 65535) {
                        first = base + i;
                        dram[0x104] = j;
                        for (u16 k = 0; k < 12; k++) {
                            dram[0x105 + k] = d[20 + k];
                            dram[0x111 + k] = expected[k];
                        }
                        for (u16 k = 0; k < 10; k++)
                            dram[0x11d + k] = begin[i * 22 + k];
                    }
                }
        }
        base += n;
    }
    dram[0x100] = errors;
    dram[0x101] = count;
    dram[0x102] = first;
    dram[0x103] = errors >> 16;
    W(0xff0010) = 40;
    W(0xff0012) = 0x100;
    MARK(40);
    RESULT = 0x53565021;
    for (;;) {
    }
}
