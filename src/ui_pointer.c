#include "ui_pointer.h"
#include "genesis.h"
#include "ui_pointer_assets.h"
static u16 pointer_pattern, pointer_sat, pointer_palette;
static void address(u16 location) {
    L(0xc00004) = 0x40000000UL | ((u32)(location & 0x3fff) << 16) | (location >> 14);
}
void ui_pointer_load(u16 pattern, u16 sat, u16 palette) {
    pointer_pattern = pattern;
    pointer_sat = sat;
    pointer_palette = palette;
    address(pattern * 32);
    for (u16 i = 0; i < 64; ++i) DATA = ui_pointer_patterns[i];
    L(0xc00004) = 0xc0000000UL | ((u32)(palette * 32 + 4) << 16);
    DATA = 0x0a00; /* Original DOS palette index 1, quantized to RGB3. */
    DATA = 0x0eee; /* Original DOS pointer outline: white. */
    ui_pointer_show(0, 0, 0);
}
void ui_pointer_load_shared(u16 pattern,u16 sat,u16 palette) {
    pointer_pattern=pattern;pointer_sat=sat;pointer_palette=palette;
    address(pattern*32);
    for(u16 i=0;i<64;i++) {
        u16 source=ui_pointer_patterns[i],word=0;
        for(u16 j=0;j<4;j++){u16 c=(source>>(12-j*4))&15;word=(word<<4)|(c==2?1:c==3?15:0);}
        DATA=word;
    }
    ui_pointer_show(0,0,0);
}
void ui_pointer_show_link(s16 x,s16 y,u16 visible,u16 link) {
    address(pointer_sat);
    DATA = visible?(u16)(y+128):0;
    DATA = 0x0500|link;
    DATA = 0x8000 | (pointer_palette << 13) | pointer_pattern;
    DATA = visible?(u16)(x+128):1;
}
void ui_pointer_show(s16 x,s16 y,u16 visible){ui_pointer_show_link(x,y,visible,0);}
