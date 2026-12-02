/* Synthetic word-aligned flat triangles + VDP upload benchmark. */
#include "video_mode.h"
#define W(a) (*(volatile u16 *)(a))
#define L(a) (*(volatile u32 *)(a))
#define CTRL W(0xc00004)
#define DATA W(0xc00000)
#define XST W(0xa15000)
#define STATUS W(0xa15004)
#define META ((volatile u16 *)0xff1000)
#define RESULT L(0xff0000)
#define MARK(n) (CTRL = 0x9c00 | (n))

static void blank(void) {
    while ((W(0xc00008) >> 8) == VIDEO_FIRST_BLANK_LINE) {
    }
    while ((W(0xc00008) >> 8) != VIDEO_FIRST_BLANK_LINE) {
    }
}

static void wait_fifo(void) {
    while (!(CTRL & 0x200)) {
    }
}

static void write_vram(u16 address) {
    L(0xc00004) = 0x40000000UL | ((u32)(address & 0x3fff) << 16) | (address >> 14);
}

static void tables(u16 h40, u16 height) {
    u16 table, row, col;
    (void)h40;
    CTRL = 0x8104; /* display off, mode 5 */
    CTRL = VIDEO_MODE_H32;
    CTRL = 0x8a00;
    CTRL = 0x8230; /* A=C000 */
    CTRL = 0x8407; /* B shares the opaque image table at E000 */
    CTRL = 0x857a;
    CTRL = 0x8d3e;
    CTRL = 0x9001; /* 64x32 tile tables */
    CTRL = 0x8f02;
    /* blank tile and sprite/scroll data */
    write_vram(0xf000);
    for (row = 0; row < 0x800; row++)
        DATA = 0;
    for (table = 0; table < 2; table++) {
        write_vram(0xc000 + table * 0x2000);
        for (row = 0; row < 32; row++)
            for (col = 0; col < 64; col++) {
                u16 tile = 0x780;
                u16 left = 0;
                if (table < 2 && row < height / 8 && col >= left && col < left + 32)
                    tile = table * 768 + (row / 2) * 64 + (col - left) * 2 + (row & 1);
                DATA = tile;
            }
    }
    wait_fifo();
    CTRL = 0x8154; /* display + DMA enable */
}

static void dma(u32 source, u16 destination, u16 bytes) {
    /* The first word is stale on the SVP bus. Send it to a guard word before
       the image and transfer one extra word. Both cores verify every image word. */
    u16 length = bytes / 2 + 1;
    u16 guard;
    source >>= 1;
    destination -= 2;
    L(0xc00004) = ((u32)(destination & 0x3fff) << 16) | (destination >> 14);
    guard = DATA;
    CTRL = 0x9300 | (length & 255);
    CTRL = 0x9400 | (length >> 8);
    CTRL = 0x9500 | (source & 255);
    CTRL = 0x9600 | ((source >> 8) & 255);
    CTRL = 0x9700 | ((source >> 16) & 127);
    L(0xc00004) = 0x40000080UL | ((u32)(destination & 0x3fff) << 16) | (destination >> 14);
    while (CTRL & 2) {
    }
    wait_fifo();
    write_vram(destination);
    DATA = guard; /* preserve the word before each image/chunk, including old bank */
    wait_fifo();
}

void main(void) {
    const u16 heights[3] = {128, 160, 192};
    u16 h40, size, iram, spans, schedule, repeat, id = 0;
    u16 pal = (*(volatile u8 *)0xa10001) & 0x40;
    u32 timeout = 10000000;
    RESULT = 0;
    CTRL = 0x8004;
    CTRL = 0x8104;
    CTRL = 0x8f02;
    L(0xc00004) = 0xc0000000UL;
    DATA = 0;
    DATA = 0x000e;
    DATA = 0x00e0;
    while (!(STATUS & 1) && --timeout) {
    }
    if (!timeout || XST != 0xb007) {
        RESULT = 0x4641494c;
        MARK(255);
        for (;;) {
        }
    }
    CTRL = VIDEO_MODE_H32;
    CTRL = 0x8154;
    for (repeat = 0; repeat < 3; repeat++)
        blank();
    for (h40 = 0; h40 < 2; h40++)
        for (size = 0; size < 3; size++) {
            u16 height = heights[size];
            tables(h40, height);
            for (repeat = 0; repeat < 2; repeat++)
                blank();
            for (iram = 0; iram < 2; iram++)
                for (spans = 0; spans < 2; spans++)
                    for (schedule = 0; schedule < 3; schedule++)
                        for (repeat = 0; repeat < 3; repeat++) {
                            u16 bytes = height * 128;
                            u16 offset = 0;
                            u16 bank = repeat & 1;
                            u16 base = bank ? 0x6000 : 0;
                            u16 chunk = pal ? (h40 ? 5632 : 13312) : (h40 ? 6848 : 5632);
                            META[0] = id++;
                            META[1] = height;
                            META[2] = h40;
                            META[3] = iram;
                            META[4] = spans;
                            META[5] = schedule;
                            META[6] = repeat;
                            META[7] = base;
                            META[8] = bytes;
                            META[9] = 0;
                            MARK(10);
                            (void)STATUS;
                            MARK(11);
                            XST = height | (spans ? 0x100 : 0) | (iram ? 0x200 : 0) |
                                  (bank ? 0x400 : 0);
                            timeout = 10000000;
                            while (!(STATUS & 1) && --timeout) {
                            }
                            if (!timeout) {
                                RESULT = 0x4641494c;
                                MARK(255);
                                for (;;) {
                                }
                            }
                            META[10] = XST;
                            MARK(12);
                            blank();
                            if (schedule == 0)
                                CTRL = 0x8114; /* blank whole screen */
                            MARK(13);
                            while (offset < bytes) {
                                u16 length = bytes - offset;
                                if ((h40 || schedule == 2) && length > chunk)
                                    length = chunk;
                                META[9] = offset;
                                META[11] = length;
                                MARK(14);
                                if (h40)
                                    while (!video_enter_h40())
                                        blank();
                                dma(0x300000UL + base + offset, base + offset, length);
                                video_leave_h40();
                                MARK(15);
                                offset += length;
                                if (offset < bytes)
                                    blank();
                            }
                            MARK(16);
                            CTRL = 0x8230 | (bank ? 8 : 0);
                            CTRL = 0x8154;
                            MARK(17);
                        }
        }
    RESULT = 0x53565021;
    MARK(99);
    for (;;) {
    }
}
