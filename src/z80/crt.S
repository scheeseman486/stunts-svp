; RAM-resident startup. Interrupts stay disabled; YM timer B is polled.
.module sound_start
.globl _main
.area _HEADER (ABS)
.org 0x0000
    di
    ld sp,#0x1fff
    jp _main
.org 0x0038
    reti
