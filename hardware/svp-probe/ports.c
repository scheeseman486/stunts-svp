/* No backup RAM accesses. Run each mode after a fresh cartridge load. */
typedef unsigned short u16;
typedef unsigned long u32;
#define WORD(a) (*(volatile u16 *)(a))
#define LONG(a) (*(volatile u32 *)(a))

static void backdrop(u16 color) {
    WORD(0xc00004) = 0x8004;
    WORD(0xc00004) = 0x8144;
    WORD(0xc00004) = 0x8700;
    WORD(0xc00004) = 0x8f02;
    LONG(0xc00004) = 0xc0000000UL;
    WORD(0xc00000) = color;
}

void main(void) {
    volatile u16 *dram = (volatile u16 *)0x300000;
    volatile u16 *result = (volatile u16 *)0xff0010;
    backdrop(0x000e);
    for (unsigned i = 0; i < 3; i++) dram[i] = 0;
    (void)WORD(0xa15004);
    WORD(0xa15000) = PORT_MODE;
    unsigned long timeout = 2000000;
    while (dram[2] != 0x5a7e && --timeout) {}
    result[0] = dram[0];
    result[1] = dram[1];
    result[2] = dram[2];
    result[3] = WORD(0xa15004);
    if (timeout) {
        int passed = result[0] == 0x2468 && result[1] == 0x3579 && !(result[3] & 1);
        backdrop(passed ? 0x00e0 : 0x00ee);
    }
    for (;;) {}
}
