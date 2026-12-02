/* Fatal 68000 exceptions retain a reason instead of silently rebooting. */
    .section .text.faults,"ax"
    .globl fault_bus,fault_address,fault_illegal,fault_divide
    .globl fault_check,fault_overflow,fault_privilege,fault_trace
    .globl fault_line_a,fault_line_f
fault_bus:
    move.l #0x42555321,0xff0004
    bra.s fault_stop
fault_address:
    move.l #0x41444452,0xff0004
    bra.s fault_stop
fault_illegal:
    move.l #0x494c4c47,0xff0004
    bra.s fault_stop
fault_divide:
    move.l #0x44495630,0xff0004
    bra.s fault_stop
fault_check:
    move.l #0x43484b21,0xff0004
    bra.s fault_stop
fault_overflow:
    move.l #0x4f564621,0xff0004
    bra.s fault_stop
fault_privilege:
    move.l #0x50524956,0xff0004
    bra.s fault_stop
fault_trace:
    move.l #0x54524345,0xff0004
    bra.s fault_stop
fault_line_a:
    move.l #0x4c494e41,0xff0004
    bra.s fault_stop
fault_line_f:
    move.l #0x4c494e46,0xff0004
fault_stop:
    move.w #0x2700,%sr
    move.l #0x4641494c,0xff0000
    move.w #0x9cff,0xc00004
1:
    bra.s 1b
