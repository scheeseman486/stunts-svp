/* Numerical loader probe. Display stays disabled and only H32 is requested. */
#include "genesis.h"
void video_vblank(void) {}
static u16 wait_reply(void) {
    u32 timeout = 10000000;
    while (!(STATUS & 1) && --timeout) {
    }
    if (!timeout) {
        RESULT = 0x4641494c;
        for (;;) {
        }
    }
    return XST;
}
void main(void) {
    const volatile u16 *input = (const volatile u16 *)0x20000;
    volatile u16 *dram = (volatile u16 *)0x300000, *config = dram + 0xf940;
    static const u16 commands[4] = {0x8000, 0, 0x2000, 0x1000};
    u16 n = 0;
    CTRL = 0x8004;
    CTRL = 0x8104;
    CTRL = 0x8c00;
    if (wait_reply() != 0xb007) {
        RESULT = 0x4641494c;
        for (;;) {
        }
    }
    dram[0xf900] = 1;
    dram[0xf901] = 0x6006;
    dram[0xf902] = 0xc000;
    dram[0xf903] = 0;
    for (u16 id = 0; id < 4; id++)
        for (u16 cached = 0; cached < 2; cached++) {
            config[0] = cached;
            config[1] = input[4] ? 1024 : input[id];
            config[2] = 65535;
            config[3] = id + 1;
            W(0xff0014) = id * 2 + cached;
            (void)STATUS;
            MARK(48);
            XST = commands[id] | (1 + id * 2 + cached);
            u16 reply = wait_reply();
            MARK(49);
            dram[0x100 + n++] = id + 1;
            dram[0x100 + n++] = input[id];
            dram[0x100 + n++] = cached;
            if (reply == 0xdead) {
                dram[0x100 + n++] = 0xdead;
                goto done;
            }
            if (reply != (commands[id] | (1 + id * 2 + cached)) ||
                wait_reply() != (reply | 0x4000)) {
                RESULT = 0x4641494c;
                for (;;) {
                }
            }
            dram[0x100 + n++] = config[2];
        }
done:
    W(0xff0010) = n;
    W(0xff0012) = 0x100;
    MARK(40);
    RESULT = 0x53565021;
    for (;;) {
    }
}
