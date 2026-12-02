/* Cartridge-only bring-up: 68000 -> XST -> SSP1601 -> DRAM + XST -> 68000. */
typedef unsigned short u16;
typedef unsigned long u32;
#define WORD(address) (*(volatile u16 *)(address))
#define LONG(address) (*(volatile u32 *)(address))
#define VDP_DATA WORD(0xc00000)
#define VDP_CTRL WORD(0xc00004)
#define RESULT LONG(0xff0000)
#define REPLY WORD(0xff0004)
#define DRAM_REPLY WORD(0xff0006)
#define XST WORD(0xa15000)
#define STATUS WORD(0xa15004)
#define DRAM WORD(0x300000)
#define SENT 0x1234
#define EXPECTED (SENT + 1)
#define PASS 0x53565021UL
#define FAIL 0x4641494cUL

static void backdrop(u16 color) {
    VDP_CTRL = 0x8004;
    VDP_CTRL = 0x8144;
    VDP_CTRL = 0x8700;
    VDP_CTRL = 0x8c00;
    VDP_CTRL = 0x8f02;
    LONG(0xc00004) = 0xc0000000UL;
    VDP_DATA = color;
}

void main(void) {
    u32 timeout = 2000000;
    RESULT = 0;
    REPLY = 0;
    DRAM_REPLY = 0;
    backdrop(0x000e);
    (void)STATUS;
    XST = SENT;
    while (!(STATUS & 1) && --timeout) {
    }
    REPLY = XST;
    DRAM_REPLY = DRAM;
    if (timeout && REPLY == EXPECTED && DRAM_REPLY == EXPECTED) {
        RESULT = PASS;
        backdrop(0x00e0);
    } else {
        RESULT = FAIL;
    }
    for (;;) {
    }
}
