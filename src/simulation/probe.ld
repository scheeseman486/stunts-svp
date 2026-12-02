OUTPUT_ARCH(m68k)
ENTRY(_start)
MEMORY { ROM (rx) : ORIGIN = 0x2000, LENGTH = 0x1fe000
         RAM (rw) : ORIGIN = 0xff0100, LENGTH = 0xdf00 }
SECTIONS {
 .text : SUBALIGN(2) { KEEP(*(.text.boot)) *(.text*) *(.rodata*) *(.rom_extra_high.track_tables) . = ALIGN(4); } > ROM
 .data : SUBALIGN(2) { __data_start = .; *(.data*) . = ALIGN(4); __data_end = .; } > RAM AT>ROM
 __data_load = LOADADDR(.data);
 .bss (NOLOAD) : SUBALIGN(2) { __bss_start = .; *(.bss*) *(COMMON) . = ALIGN(4); __bss_end = .; } > RAM
 /DISCARD/ : { *(.comment*) *(.eh_frame*) }
 ASSERT(__bss_end <= 0xffe000, "Reserve 8KB for the stack")
}
