OUTPUT_ARCH(m68k)
ENTRY(_start)
MEMORY { ROM (rx) : ORIGIN = 0x2000, LENGTH = 0xe000
         RAM (rw) : ORIGIN = 0xff0100, LENGTH = 0xdf00
         ASSET (r) : ORIGIN = 0xa0000, LENGTH = 0x160000 }
SECTIONS {
 .text : { KEEP(*(.text.boot)) *(.text*) *(.rodata*) . = ALIGN(4); } > ROM
 .data : { __data_start = .; *(.data*) . = ALIGN(4); __data_end = .; } > RAM AT>ROM
 __data_load = LOADADDR(.data);
 .bss (NOLOAD) : { __bss_start = .; *(.bss*) *(COMMON) . = ALIGN(4); __bss_end = .; } > RAM
 .assets : { *(.assets*) } > ASSET
 /DISCARD/ : { *(.comment*) *(.eh_frame*) }
 ASSERT(__bss_end <= 0xffe000, "Reserve 8KB for the stack")
}
