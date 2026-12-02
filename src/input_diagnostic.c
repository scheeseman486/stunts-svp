#include "genesis.h"
#include "mouse.h"
#include "pad.h"
int main(void) {
    volatile u16 *records=(volatile u16 *)0xff1000;
    W(0xc00004)=0x8004;W(0xc00004)=0x8144;W(0xc00004)=0x8c81;
    pad_init();mouse_init();
    for (u16 i=0;i<32;i++) {
        while ((W(0xc00008)>>8)!=176) {}
        while ((W(0xc00008)>>8)!=224) {}
        MouseSample sample;
        u16 before=W(0xc00008), pad=pad_read();
        mouse_poll(&sample);
        *records++=(u16)sample.dx;*records++=(u16)sample.dy;
        *records++=sample.buttons;*records++=sample.connected;
        *records++=sample.overflow;*records++=pad;
        *records++=before;*records++=W(0xc00008);
    }
    W(0xff0002)=32;W(0xff0000)=0x4d53;
    for (;;) {}
}
