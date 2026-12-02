#include "save_store.h"
/* 32 KiB, odd-byte SRAM, outside the 2 MiB ROM and SVP DRAM windows.
   Declared in the ROM header. Always restore the probe byte. No autoformat. */
const volatile u8 *cartridge_save_bytes(u16 offset) {
    return (const volatile u8 *)(0x200001UL+(u32)offset*2);
}
u8 cartridge_save_read(u16 offset) { return *cartridge_save_bytes(offset); }
u16 cartridge_save_write(u16 offset,u8 value) {
    if(offset>=SAVE_BYTES)return 0;
    *(volatile u8 *)(0x200001UL+(u32)offset*2)=value;
    return cartridge_save_read(offset)==value;
}
u16 cartridge_save_probe(void) {
    u8 old=cartridge_save_read(SAVE_BYTES-1);
    u16 ok=cartridge_save_write(SAVE_BYTES-1,old^0x5a);
    if(!cartridge_save_write(SAVE_BYTES-1,old))ok=0;
    return ok;
}
u16 cartridge_save_format_pending(void) {
    SaveStore store={.read=cartridge_save_read};
    return save_format_pending(&store);
}
u16 cartridge_save_format(void) {
    if(!cartridge_save_probe())return 0;
    SaveStore store={.read=cartridge_save_read,.write=cartridge_save_write};
    return save_format(&store);
}
