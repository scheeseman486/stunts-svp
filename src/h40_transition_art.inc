/* A cold artwork load can use the drained pixel bank and geometry stream.
   The front end has already shipped the SVP word decoder with the cartridge. */
enum { ART_DECODE_REQUEST = 0x5ffe };
#define ART_DECODE_DRAM ((volatile u16 *)0x300000UL)

u32 transition_art_begin(const u16 *source, u16 words) {
    volatile u16 *d = ART_DECODE_DRAM;
    u32 config = ((u32)d[0xf9e0] << 16) | d[0xf9e3];
    u32 rom = (u32)source >> 1;
    d[0xf9e0] = 0x8001;
    d[0xf9e3] = 0;
    d[0x9000] = 9;
    d[0x9001] = 0;
    d[0x9002] = words;
    d[0x9003] = rom;
    d[0x9004] = 0x0800 | (rom >> 16);
    d[0x9005] = 0;
    (void)STATUS;
    XST = ART_DECODE_REQUEST;
    return config;
}

void transition_art_finish(u32 config) {
    volatile u16 *d = ART_DECODE_DRAM;
    svp_wait(ART_DECODE_REQUEST);
    if (d[0xf9e3]) {
        RESULT = 0x4641494c;
        MARK(255);
        for (;;) {}
    }
    d[0xf9e0] = config >> 16;
    d[0xf9e3] = config;
}
