/* Sega Mouse and Mega Mouse three-line handshake, independently implemented.
   Both variants use the same motion/left/right packet; extra buttons are optional.
   A single shared read budget bounds even a disconnected/stalled transaction. */
#include "mouse.h"
#ifdef MOUSE_TEST
extern u8 mouse_test_read(void);
extern void mouse_test_write(u8);
extern void mouse_test_control(u8);
#define READ() mouse_test_read()
#define WRITE(v) mouse_test_write(v)
#define CONTROL(v) mouse_test_control(v)
static void settle(void) {}
#else
#define READ() (*(volatile u8 *)0xa10005)
#define WRITE(v) (*(volatile u8 *)0xa10005 = (v))
#define CONTROL(v) (*(volatile u8 *)0xa1000b = (v))
static void settle(void) {
    __asm__ volatile("nop\n nop\n nop\n nop" ::: "memory");
}
#endif
enum { IDLE = 0x60, SELECT = 0x20, READ_BUDGET = 128 };
void mouse_init(void) {
    CONTROL(IDLE);
    WRITE(IDLE);
}
static u16 nibble(u8 phase, u8 *value, u16 *budget) {
    u8 data;
    WRITE(phase);
    settle();
    while (*budget) {
        --*budget;
        data = READ();
        if ((data & 0x10) == ((phase & 0x20) >> 1)) {
            *value = data & 15;
            return 1;
        }
    }
    return 0;
}
static s16 axis(u8 raw, u8 negative, u8 overflow) {
    if (overflow) return negative ? -255 : 255;
    return (s16)raw - (negative ? 256 : 0);
}
void mouse_poll(MouseSample *sample) {
    u8 signature, packet[8], phase = 0;
    u16 budget = READ_BUDGET, i;
    sample->dx = sample->dy = 0;
    sample->buttons = sample->connected = sample->overflow = 0;
    CONTROL(IDLE);
    WRITE(IDLE);
    settle();
    /* Absent devices and ordinary pads usually fail this inexpensive check. */
    if ((READ() & 15) != 0) goto finish;
    if (!nibble(SELECT, &signature, &budget) || signature != 11) goto finish;
    for (i = 0; i < 8; ++i) {
        if (!nibble(phase, &packet[i], &budget)) goto finish;
        phase ^= 0x20;
    }
    /* Reserved nibbles need not be F: compatible variants differ here. */
    sample->dx = axis((packet[4] << 4) | packet[5], packet[2] & 1, packet[2] & 4);
    sample->dy = -axis((packet[6] << 4) | packet[7], packet[2] & 2, packet[2] & 8);
    sample->buttons = packet[3] & 15;
    sample->overflow = (packet[2] >> 2) & 3;
    sample->connected = 1;
finish:
    /* Every path terminates the request; partial packets never publish motion. */
    WRITE(IDLE);
}
