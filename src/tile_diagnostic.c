/* Numerical-only cartridge: display disabled, H32 throughout. */
#include "genesis.h"
void video_vblank(void) {}
static void wait(u16 request) {
    u32 timeout = 10000000;
    while (!(STATUS & 1) && --timeout) {}
    if (!timeout || XST != request) {
        RESULT = 0x4641494c;
        for (;;) {}
    }
}
void main(void) {
    const volatile u16 *input = (const volatile u16 *)0x40000;
    volatile u16 *dram = (volatile u16 *)0x300000;
    u16 cases = *input++, first = 65535;
    u32 errors = 0, compared = 0;
    CTRL = 0x8004;
    CTRL = 0x8104;
    CTRL = 0x8c00;
    wait(0xb007);
    for (u16 c = 0; c < cases; c++) {
        u16 base = (c & 1) ? 0x2800 : 0, count = *input++;
        const volatile u16 *original = input;
        for (u16 i = 0; i < 10240; i++) dram[base + i] = *input++;
        dram[base + 10240] = 0xa55a;
        dram[0xf920] = base;
        u16 request = 0x3000 | (c + 1);
        (void)STATUS;
        XST = request;
        wait(request);
        u32 before = errors;
        errors += dram[0xf921] != count;
        errors += dram[base + 10240] != 0xa55a;
        for (u16 i = 0; i < count * 16; i++) {
            errors += dram[base + i] != *input++;
            compared++;
        }
        for (u16 i = 0; i < 640; i++) {
            u16 entry = (base ? 0x5500 : 0x5000) + (i / 64) * 128 + (i & 1) * 64 + ((i % 64) / 2) + (base ? 32 : 0);
            u16 tile = dram[entry] - (base ? 640 : 0), expected = *input++;
            errors += tile != expected;
            if (tile >= count) { errors++; continue; }
            for (u16 w = 0; w < 16; w++) {
                errors += dram[base + tile * 16 + w] != original[i * 16 + w];
                compared++;
            }
        }
        if (errors != before && first == 65535) first = c;
    }
    dram[0x100] = errors;
    dram[0x101] = cases;
    dram[0x102] = first;
    dram[0x103] = errors >> 16;
    dram[0x104] = compared;
    dram[0x105] = compared >> 16;
    W(0xff0010) = 6;
    W(0xff0012) = 0x100;
    MARK(40);
    RESULT = 0x53565021;
    for (;;) {}
}
