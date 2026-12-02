/* Cold boot owns the display and has not started audio or save migration. */
#include "editor_font.h"
#include "save_store.h"
#include "video_mode.h"

enum { BOOT_FORMAT_CONFIRM=1, BOOT_FORMAT_WORKING, BOOT_FORMAT_DONE, BOOT_FORMAT_ERROR };

static void boot_format_vram(u16 at) {
    L(0xc00004)=0x40000000UL|((u32)(at&0x3fff)<<16)|(at>>14);
}
static void boot_format_frame(void) {
    /* Display-off VBlank status can stick. Both lines are physical in PAL
       and NTSC, so this also works before the first visible frame. */
    while ((W(0xc00008)>>8)!=176) {}
    while ((W(0xc00008)>>8)!=224) {}
}
static void boot_format_font(void) {
    CTRL=0x8004;CTRL=0x8104;CTRL=VIDEO_MODE_H40;
    CTRL=0x8230;CTRL=0x8407;CTRL=0x857c;CTRL=0x8700;
    CTRL=0x8b00;CTRL=0x8d3c;CTRL=0x8f02;
    CTRL=0x9001;CTRL=0x9100;CTRL=0x9200;
    L(0xc00004)=0x40000010UL;DATA=0;DATA=0;
    boot_format_vram(0xf000);DATA=0;DATA=0;
    boot_format_vram(0xf800);for(u16 i=0;i<4;i++)DATA=0;
    boot_format_vram(0xe000);for(u16 i=0;i<2048;i++)DATA=0;
    L(0xc00004)=0xc0000000UL;
    for(u16 i=0;i<32;i++)DATA=i==1?0x0eee:i==17?0x008e:0;
    boot_format_vram(0);
    for(u16 i=0;i<16;i++)DATA=0;
    for(u16 code=32;code<=126;code++){
        const u8 *glyph=editor_glyph(0,code);
        for(u16 y=0;y<8;y++){
            u32 pixels=0;
            for(u16 bit=0x80;bit;bit>>=1)pixels=(pixels<<4)|!!(glyph[y]&bit);
            L(0xc00000)=pixels;
        }
    }
}
static void boot_format_line(u16 row,u16 palette,const char *text) {
    u16 width=0;
    while(text[width])width++;
    boot_format_vram(0xc000+row*128+((40-width)&~1u));
    for(u16 i=0;i<width;i++)DATA=palette|(u16)(text[i]-31);
}
static void boot_format_panel(u16 stage,const char *heading,const char *first,
                              const char *second,const char *buttons) {
    CTRL=0x8104;
    boot_format_vram(0xc000);for(u16 i=0;i<2048;i++)DATA=0;
    boot_format_line(7,0x2000,heading);
    boot_format_line(11,0,first);
    boot_format_line(13,0,second);
    boot_format_line(19,0,buttons);
    boot_format_frame();
    W(0xff00c6)=stage;
    CTRL=0x8144;
}
static void boot_format_release(void) {
    while(pad_read())boot_format_frame();
}
static u16 boot_format_choice(void) {
    boot_format_release();
    for(;;){
        boot_format_frame();
        u16 input=pad_read();
        if(input==PAD_A||input==PAD_B)return input;
    }
}
static void boot_sram_format(void) {
    u16 held=pad_read();
    u16 pending=cartridge_save_format_pending();
    if(!pending&&held!=(PAD_A|PAD_C|PAD_START|PAD_RIGHT))return;
    W(0xff00c4)=6;
    boot_format_font();
    if(!pending){
        boot_format_panel(BOOT_FORMAT_CONFIRM,"Format cartridge SRAM?",
                          "All saved tracks, replays and", "high scores will be erased.",
                          "B: Format        A: Cancel");
        if(boot_format_choice()==PAD_A)goto done;
    }
    do {
        boot_format_panel(BOOT_FORMAT_WORKING,"Formatting cartridge SRAM",
                          "Please leave the power on.","","");
        boot_format_frame();
        if(cartridge_save_format()){
            boot_format_panel(BOOT_FORMAT_DONE,"Cartridge SRAM formatted",
                              "Save data has been cleared.","","");
            for(u16 i=0;i<30;i++)boot_format_frame();
            break;
        }
        boot_format_panel(BOOT_FORMAT_ERROR,"Could not format SRAM",
                          "Check that the cartridge supports", "writable SRAM.",
                          "B: Retry        A: Continue");
    } while(boot_format_choice()==PAD_B);
done:
    boot_format_release();
    CTRL=0x8104;
    W(0xff00c6)=0;W(0xff00c4)=0;
}
