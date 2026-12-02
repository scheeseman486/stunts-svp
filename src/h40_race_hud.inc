/* HScroll fetches the first 224 rows of each 256-line table. Each tail
   contributes four patterns. Letter tiles sit above the last linked H32
   sprite entry, with two patterns past the cockpit's reserved area. */
#include "h40_replay.h"
#include "h40_race_intro.h"
#include "race_caption_assets.h"

enum { RACE_TIMER = 0xe380/32, RACE_PENALTY_TIME = 0xe780/32,
       RACE_GLYPH_FIRST = 0xfd00/32, RACE_GLYPH_LAST = 0xffc0/32,
       RACE_ARROW = 0xffe0/32,
       RACE_INK = 4, RACE_SHADE = 1 };
#define RACE_HUD_FIRST (h40_masked_raised_dashboard(cockpit_active) ? 3+JAGU_DASH_SPRITES : cockpit_active==2 ? 3+PMIN_DASH_SPRITES : cockpit_active==3 ? 6 : 4)
#define RACE_HUD_SPRITES (cockpit_active>=2 ? 40 : 32)
typedef struct { u16 clock, penalty, player, opponent, message; } RaceHud;
static RaceHud race_hud_requested, race_hud_loaded;
static volatile u16 race_hud_dirty;
static u16 race_hud_intro_tiles, race_hud_deferred;

static u16 race_hud_matches(const RaceHud *a, const RaceHud *b) {
    return a->clock==b->clock && a->penalty==b->penalty && a->player==b->player &&
        a->opponent==b->opponent && a->message==b->message;
}

static u16 race_hud_glyph(u16 index) {
    if(cockpit_active>=2 && index<4) return 1276+index;
    return index<16 ? RACE_GLYPH_FIRST+index : RACE_GLYPH_LAST;
}

static void race_hud_pattern(const u8 glyph[8]) {
    for (u16 y=0; y<8; ++y) {
        u16 ink=glyph[y], shade=y?glyph[y-1]>>1:0;
        for (u16 part=0; part<2; ++part) {
            u16 word=0;
            for (u16 x=0; x<4; ++x) {
                word=(word<<4)|(ink&128 ? RACE_INK : shade&128 ? RACE_SHADE : 0);
                ink<<=1; shade<<=1;
            }
            DATA=word;
        }
    }
}

static void race_hud_patterns(u16 tile, const u16 *patterns, u16 count) {
    vram(tile*32u);
    for (u16 i=0; i<count*16; ++i) DATA=patterns[i];
}

static void race_hud_load(void) {
    race_hud_requested = (RaceHud){0};
    race_hud_loaded = (RaceHud){.message=65535};
    race_hud_dirty=race_hud_deferred=0;
    race_hud_intro_tiles=h40_race_intro_on && !h40_replaying;
    if (race_hud_intro_tiles) {
        /* The driving letters and both timers are idle until the start. */
        race_hud_patterns(race_hud_glyph(0),race_start_patterns,4);
        race_hud_patterns(RACE_GLYPH_FIRST+4,race_start_patterns+64,12);
        race_hud_patterns(RACE_TIMER,race_start_patterns+16*16,4);
        race_hud_patterns(RACE_PENALTY_TIME,race_start_patterns+20*16,RACE_PRE_TILES-20);
    } else {
        race_hud_patterns(race_hud_glyph(0),race_letter_patterns,4);
        race_hud_patterns(RACE_GLYPH_FIRST+4,race_letter_patterns+64,12);
    }
    race_hud_patterns(RACE_GLYPH_LAST,race_letter_patterns+16*16,1);
    static const u8 arrow[8]={16,48,126,254,126,48,16,0};
    vram(RACE_ARROW*32u);
    race_hud_pattern(arrow);
}

static void race_hud_sprite(u16 *index, u16 x, u16 y, u16 tile, u16 width, u16 flags) {
    DATA=y+128;
    DATA=((width-1)<<10) | ++*index;
    DATA=0x8000 | flags | tile;
    DATA=x+128;
}
static void race_hud_caption(u16 *index,const char *text,u16 x,u16 y) {
    for (; *text; ++text,x+=8) {
        if (*text==' ') continue;
        u16 glyph=0;
        while (race_alphabet[glyph]!=*text) ++glyph;
        race_hud_sprite(index,x,y,race_hud_glyph(glyph),1,0);
    }
}

static void race_hud_start_caption(u16 *index) {
    u16 x=(256-RACE_PRE_WIDTH)/2;
    for (u16 i=0; i<16; i+=4)
        race_hud_sprite(index,x+i*8,109,race_hud_glyph(i),4,0);
    race_hud_sprite(index,x+16*8,109,RACE_TIMER,4,0);
    race_hud_sprite(index,x+20*8,109,RACE_PENALTY_TIME,RACE_PRE_TILES-20,0);
}

static void race_hud_time(u16 seconds,u16 tile) {
    u16 minute=seconds/60, second=seconds%60;
    u16 tens=minute<10 ? 10 : (minute/10)%10, units=minute%10;
    const u16 *tiles[4]={timer_minutes+16*(10*tens+units),timer_colon_left+16*units,
                        timer_colon_right+16*(second/10),timer_seconds+16*second};
    vram(tile*32u);
    for (u16 i=0; i<4; ++i)
        for (u16 w=0; w<16; ++w) DATA=tiles[i][w];
}

static __attribute__((noinline)) void race_hud_publish(void) {
    RaceHud hud=race_hud_requested;
    race_hud_dirty=race_hud_deferred=0;
    if (race_hud_matches(&hud,&race_hud_loaded)) return;
    if (!hud.message && race_hud_intro_tiles && h40_race_intro_on) return;
    if (!hud.message && race_hud_intro_tiles) {
        dma_artwork((u32)race_letter_patterns,race_hud_glyph(0)*32u,4*32);
        dma_artwork((u32)(race_letter_patterns+64),(RACE_GLYPH_FIRST+4)*32u,12*32);
        race_hud_intro_tiles=0;
    }
    if (hud.clock && hud.clock!=race_hud_loaded.clock) race_hud_time(hud.clock-1,RACE_TIMER);
    if (hud.penalty && hud.penalty!=race_hud_loaded.penalty) race_hud_time(hud.penalty-1,RACE_PENALTY_TIME);

    if (!cockpit_active) {
        vram(0xfc00);
        DATA=0; DATA=RACE_HUD_FIRST; DATA=0; DATA=0;
    }
    vram(0xfc00+RACE_HUD_FIRST*8);
    u16 index=RACE_HUD_FIRST;
    if (hud.clock) race_hud_sprite(&index,race_timer_x,race_timer_y,RACE_TIMER,4,0);
    if (hud.message) race_hud_start_caption(&index);
    if (hud.player==1 || hud.player==2)
        race_hud_sprite(&index,124,88,RACE_ARROW,1,hud.player==2?0x800:0);
    if (hud.player>=3)
        race_hud_caption(&index,hud.player==3?"WRONG WAY":"OFF TRACK",92,88);
    if (hud.penalty) {
        race_hud_caption(&index,"PENALTY",80,101);
        race_hud_sprite(&index,144,101,RACE_PENALTY_TIME,4,0);
    }
    if (hud.opponent) {
        race_hud_caption(&index,"OPPONENT",96,115);
        race_hud_sprite(&index,hud.opponent==1?82:166,115,RACE_ARROW,1,hud.opponent==2?0x800:0);
    }
    /* At most 30 visible or linked entries, including the gauges. */
    DATA=0; DATA=0; DATA=0; DATA=0;
    fifo();
    race_hud_loaded=hud;
}
