/* Cold boot owns the VDP until the frontend takes over the black curtain. */
#include "h40_intro_assets.h"

#define INTRO_PLAYING_STAGE T[58]
#define INTRO_PROGRESS T[59]
#define INTRO_MUSIC T[57]
#define INTRO_EXIT T[56]
#define INTRO_RAMP_START T[55]
#define INTRO_RAMP_DONE T[54]
#define INTRO_LIVE T[53]
#define INTRO_CREDITS_PHASE T[52]
#define INTRO_MOTION_RAM (D+0x4000)

enum { INTRO_BOOT=1, INTRO_PUBLISHER, INTRO_TITLE, INTRO_CREDITS, INTRO_STUDIO };

static void intro_poll(void){
 if(pad_read()&PAD_START)U.quit=1;
}
static void intro_no_cursor(u16 only){(void)only;}

static void intro_title_music(u16 elapsed,u16 total){
 (void)total;
 if(!elapsed&&!U.quit){play_prepared_music();INTRO_MUSIC=1;}
}

static void intro_music_out(u16 elapsed,u16 total){
 if(!INTRO_EXIT&&!U.quit)return;
 if(!INTRO_RAMP_START)INTRO_RAMP_START=elapsed+1;
 u16 first=INTRO_RAMP_START-1,length=total-first,at=elapsed-first;
 if(length<MENU_FADE_LENGTH)length=MENU_FADE_LENGTH;
 if(at>length)at=length;
 fade_music(at,length);
 INTRO_RAMP_DONE=at==length;
}

static void intro_fade(u16 direction,void (*music)(u16,u16)){
 /* There are no UI sprites in a cold-boot scene. */
 MenuFade fade={service,intro_poll,intro_no_cursor,0,music,64,64,0x8154,0,0,0};
 INTRO_LIVE=0;
 menu_fade_run(&fade,direction,MENU_FADE_NORMAL);
 if(direction==MENU_FADE_IN)INTRO_LIVE=1;
}

static void intro_picture(const MenuAsset *asset,u16 alternate){
 CTRL=0x8114;
 decode(asset->data,D,asset->words);
 u16 tiles=D[0];
 const volatile u16 *names=D+65+tiles*16;
 video_setup(0,0);
 CTRL=0x8114;
 black_dma(D+65,0,tiles*32);
 black_dma(names+(alternate?4096:0),0xc000,4096);
 black_dma(names+2048,0xe000,4096);
 L(0xc00004)=0xc0000000UL;
 for(u16 i=0;i<64;i++)DATA=D[1+i];
}

/* Line 64 can be seen twice on PAL ares. Qualify each blank against
   the non-aliased middle of active display, as the menu fades do. */
static void intro_blank(void){
 for(;;){
  u16 line=W(0xc00008)>>8;
  if(line>=128&&line<168)break;
  service();
 }
 intro_poll();
 while((W(0xc00008)>>8)<224)service();
 M.frames++;
}

static void intro_hold(u16 frames){
 for(u16 i=0;i<frames&&!U.quit;i++){
  intro_blank();INTRO_PROGRESS=i+1;
 }
}

static void credits_map(u16 frame){
 const u16 *names=(const u16 *)(INTRO_MOTION_RAM+INTRO_PATTERNS*16)
                  +frame*INTRO_ROWS*INTRO_COLS;
 for(u16 row=0;row<INTRO_ROWS;row++){
  address(0xe000+(INTRO_ROW+row)*128+INTRO_COL*2);
  vdp_words(names,INTRO_COLS);
  names+=INTRO_COLS;
 }
}

/* Only the black mask uses Plane A in the arrow's vertical band. */
static void credits_matte(u16 name){
 for(u16 y=0;y<INTRO_MATTE_ROWS;y++){
  address(0xc000+(INTRO_MATTE_ROW+y)*128);
  for(u16 x=0;x<INTRO_MATTE_COLS;x++)DATA=name;
 }
}

static void credits_scroll(u16 offset){
 CTRL=0x8004;
 CTRL=0x8d3c;
 address(0xf400);DATA=0;DATA=offset;
 CTRL=0x8a00|(INTRO_SPLIT-1);
 CTRL=0x8014;
}

static void intro_credits_run(u16 rate){
 intro_picture(&intro_credits,0);
 decode(intro_credits_motion.data,INTRO_MOTION_RAM,intro_credits_motion.words);
 black_dma(INTRO_MOTION_RAM,INTRO_BASE*32,INTRO_PATTERNS*32);
 address((INTRO_BASE+INTRO_PATTERNS)*32);
 for(u16 i=0;i<16;i++)DATA=INTRO_MATTE_INK*0x1111U;
 intro_fade(MENU_FADE_IN,0);
 INTRO_CREDITS_PHASE=1;intro_hold(rate*3/2);
 if(U.quit)return;

 u16 phase=0,offset=INTRO_OFFSET;
 intro_blank();
 if(U.quit)return;
 credits_matte(INTRO_MATTE_NAME);
 credits_map(0);
 (void)CTRL;
 credits_scroll(offset);
 INTRO_CREDITS_PHASE=2;INTRO_PROGRESS=offset;
 __asm__ volatile("move.w #0x2000,%%sr":::"memory","cc");
 while(offset&&!U.quit){
  intro_blank();
  if(U.quit)break;
  phase+=100;
  while(phase>=rate&&offset){phase-=rate;offset-=INTRO_SPEED;}
  INTRO_PROGRESS=offset;
  if(offset)credits_scroll(offset);
 }
 __asm__ volatile("move.w #0x2700,%%sr":::"memory","cc");
 CTRL=0x8004;
 /* The settled arrow is fully visible before morphing. An interrupted
    slide leaves the same offset and matte in place for its fade. */
 if(U.quit)return;
 CTRL=0x8d3c;
 credits_matte(0);
 INTRO_CREDITS_PHASE=3;
 intro_blank();
 phase=0;
 for(u16 frame=1;frame<INTRO_FRAMES&&!U.quit;frame++){
  credits_map(frame);
  INTRO_PROGRESS=0x100+frame;
  if(frame==INTRO_FRAMES-1){INTRO_CREDITS_PHASE=4;intro_hold(rate*5);break;}
  do{intro_blank();phase+=100;}while(phase<rate*INTRO_TICKS&&!U.quit);
  phase-=rate*INTRO_TICKS;
 }
}

#include "h40_intro_studio.inc"

static void intro_run(void){
 u16 rate=M.region?50:60;
 W(0xff00c4)=INTRO_VDP_OWNER;
 if(!prepare_music(0,1))fail(18);  /* The driver waits silently for Brøderbund. */
 INTRO_PLAYING_STAGE=INTRO_BOOT;
 intro_picture(&intro_boot,M.region);
 intro_fade(MENU_FADE_IN,0);
 intro_hold(rate*3);
 static const u16 stages[]={INTRO_BOOT,INTRO_PUBLISHER,INTRO_TITLE,INTRO_STUDIO,INTRO_CREDITS};
 for(u16 i=0;i<sizeof(stages)/sizeof(*stages);i++){
  u16 stage=stages[i];
  INTRO_EXIT=stage==INTRO_CREDITS;
  INTRO_RAMP_START=INTRO_RAMP_DONE=0;
  intro_fade(MENU_FADE_OUT,INTRO_MUSIC?intro_music_out:0);
  if(U.quit||INTRO_EXIT){
   if(INTRO_MUSIC&&!INTRO_RAMP_DONE){
    u16 elapsed=MENU_FADE_LENGTH+MENU_FADE_HOLD;
    while(!INTRO_RAMP_DONE){intro_blank();intro_music_out(++elapsed,MENU_FADE_LENGTH+MENU_FADE_HOLD);}
   }
   break;
  }
  INTRO_PLAYING_STAGE=stages[i+1];
  INTRO_PROGRESS=0;
  if(stage==INTRO_STUDIO)intro_credits_run(rate);
  else if(stage==INTRO_TITLE)intro_studio_run(rate);
  else {
   intro_picture(stage==INTRO_BOOT?&intro_publisher:&intro_title,0);
   intro_fade(MENU_FADE_IN,stage==INTRO_BOOT?intro_title_music:0);
   intro_hold(rate*4);
  }
 }
 INTRO_PLAYING_STAGE=INTRO_LIVE=STUDIO_CLOCK=STUDIO_SAMPLED=STUDIO_POSES=0;
 menu_state.fade_pending=1;
}
