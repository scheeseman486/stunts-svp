OUTPUT_ARCH(m68k)
ENTRY(_start)
/* Keep fixed SSP programs/tables at 000000..001FFF, 010000..01FFFF
   and 040000..05413F. The compact slope directory occupies 017C00..017E7F.
   Extra read-only data is explicitly placed in the gaps;
   the normal CPU region can use the entire existing 2 MiB cartridge tail. */
MEMORY { ROM (rx) : ORIGIN = 0x100000, LENGTH = 0x100000
         RAM (rw) : ORIGIN = 0xff0100, LENGTH = 0xdf00
         ASSET (r) : ORIGIN = 0xa0000, LENGTH = 0x60000
         ROM_LOW (r) : ORIGIN = 0x2000, LENGTH = 0xe000
         ROM_MID (r) : ORIGIN = 0x20000, LENGTH = 0x20000
         ROM_HIGH (r) : ORIGIN = 0x54140, LENGTH = 0x4bec0 }
SECTIONS {
 .text : SUBALIGN(2) { KEEP(*(.text.boot)) KEEP(*(.text.interrupt)) *(.text*) *(.rodata*) *(.cockpit_static) . = ALIGN(4); } > ROM
 .data : SUBALIGN(2) { __data_start = .; *(.data*) . = ALIGN(4); __data_end = .; } > RAM AT>ROM
 __data_load = LOADADDR(.data);
 .bss (NOLOAD) : SUBALIGN(2) { __bss_start = .; *(.bss*) *(COMMON) . = ALIGN(4); __bss_end = .; } > RAM
 .assets : SUBALIGN(2) { *(.assets*) } > ASSET
 .rom_extra_low : SUBALIGN(2) { *(.rom_extra_low*) } > ROM_LOW
 .rom_extra_mid : SUBALIGN(2) { *(.rom_extra_mid*) } > ROM_MID
 .rom_extra_high : SUBALIGN(2) {
     *(.rom_extra_high.window_art)
     __window_art_end = .;
     *(.rom_extra_high*)
     . = DEFINED(cockpit_dma_0) ? ABSOLUTE(0x65000) : .;
     *(.cockpit_dma0)
     . = DEFINED(cockpit_dma_1) ? ABSOLUTE(0x80000) : .;
     *(.cockpit_dma1)
 } > ROM_HIGH
 ASSERT(__window_art_end <= 0x60000, "Window artwork must fit a single DMA bank")
 ASSERT(DEFINED(cockpit_dma_0) ? cockpit_dma_0 == 0x65000 : 1, "Unexpected cockpit DMA placement")
 ASSERT(DEFINED(cockpit_dma_1) ? cockpit_dma_1 == 0x80000 : 1, "Unexpected cockpit DMA placement")
 /DISCARD/ : { *(.comment*) *(.eh_frame*) }
 ASSERT(__bss_end <= 0xffe000, "Reserve 8KB for the stack")
}
