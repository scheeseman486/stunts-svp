#include "genesis.h"
#include "platform_debug.h"

void stack_monitor_init(void) {
    volatile u16 *word = (volatile u16 *)0xffe000;
    /* Preserve the live startup frames in the top 256 bytes. An observer can
       measure the lower untouched pattern without inserting guest probes. */
    while (word < (volatile u16 *)0xffff00)
        *word++ = 0xa55a;
}
void stack_monitor_check(void) {
    const volatile u16 *word = (const volatile u16 *)0xffe000;
    u16 i;
    for (i = 0; i < 32; i++)
        if (*word++ != 0xa55a) {
            L(0xff0004) = 0x5354414b; /* STAK */
            RESULT = 0x4641494c;
            MARK(255);
            for (;;) {
            }
        }
}
