/* DOS GAME.PRE/ecop: "Calculating Opponent Time]@]". The original race
   releases 3D rendering, runs unpaced physics and updates this dialog's clock.
   Keep the mutable-track arena intact: only stack locals, the existing gameplay sound driver,
   idle cartridge pixel scratch and VDP memory belong to this phase. */
#include "audio.h"
extern void original_audio_mute(void),original_audio_reset(u32);
extern void original_audio_submit(const AudioCarState *);

enum {
 PROGRESS_OWNER=4, PROGRESS_MAP_WORD=0x8000, PROGRESS_HSCROLL=0xf000,
 PROGRESS_PHOTO_WIDTH=OP_PORTRAIT_WIDTH*8, PROGRESS_PHOTO_HEIGHT=OP_PORTRAIT_HEIGHT*8,
 PROGRESS_EDGE_VRAM=OP_CORNER_VRAM+OP_CORNER_BYTES
};
_Static_assert(PROGRESS_EDGE_VRAM+2*OP_PORTRAIT_WIDTH*32<=0xf800,"Progress edge reaches the sprite table");
enum {
 PROGRESS_LAST_ROW=OP_PORTRAIT_HEIGHT-1
};
typedef struct {
 UiInput input;
 volatile u16 refresh,frames,shake;
 volatile u32 cursor;
 u16 polled,clock_second;
 u32 shown_cursor;
 s16 x,y,dx,dy;
} OpponentProgress;

/* The pointer lives in the shared telemetry area while owner 4 is active.
   The progress dialog never borrows the editor's live route workspace. */
#define PROGRESS_STATE (*(OpponentProgress *volatile *)0xff017cUL)

static void progress_scroll(const OpponentProgress *p){
 u16 x=p->x&0x3ff;
 s16 y=p->y+(p->shake?((p->refresh&2)?3:-3):0);
 address(PROGRESS_HSCROLL);
 L(0xc00000)=((u32)x<<16)|x;
 L(0xc00004)=0x40000010UL;
 u16 scroll_y=-y&0x3ff;
 L(0xc00000)=((u32)scroll_y<<16)|scroll_y;
 T[44]=x;T[45]=scroll_y;
}
static void progress_cursor(OpponentProgress *p){
 u32 xy=p->cursor;
 if(xy==p->shown_cursor)return;
 address(0xf800);
 DATA=xy>>16;DATA=0x501;DATA=CURSOR|0xe000;DATA=xy;
 p->shown_cursor=xy;
}
static void progress_clock(u16 frames){
 u16 seconds=frames/20,minutes=seconds/60;
 u16 digits[8]={minutes/10,minutes%10,10,seconds/10%6,seconds%10,11,frames%20/2,frames%2*5};
 u16 sat[32],first=minutes<10;
 /* Center the visible ink, accounting for the missing leading digit and
    the narrow LED 1. Sprites advance six pixels inside eight-pixel tiles. */
 u16 x=COMPLETION_CLOCK_CENTER-
       ((7-first)*COMPLETION_CLOCK_ADVANCE+completion_digit_left[digits[first]]+
        completion_digit_right[digits[7]]+1)/2;
 x-=first*COMPLETION_CLOCK_ADVANCE;
 for(u16 i=0;i<8;i++){
  u16 *sprite=sat+i*4;
  sprite[0]=i<first?0:128+COMPLETION_CLOCK_Y;
  sprite[1]=i+2;
  sprite[2]=0xc000|(COMPLETION_CLOCK_BASE+digits[i]);
  sprite[3]=128+x+i*COMPLETION_CLOCK_ADVANCE;
 }
 address(0xf808);
 vdp_words(sat,32);
}
void progress_vblank(void){
 u16 line=blank_line();
 /* Display-off status can report blanking before physical VBlank. */
 if(line<224||line>244||!(CTRL&8))return;
 OpponentProgress *p=PROGRESS_STATE;
 if(!p->refresh)CTRL=0x8174;
 p->refresh++;
 if(!p->shake){
  p->x+=p->dx;p->y+=p->dy;
  if(p->x<=0||p->x>=320-PROGRESS_PHOTO_WIDTH)p->dx=-p->dx;
  if(p->y<=0||p->y>=224-PROGRESS_PHOTO_HEIGHT)p->dy=-p->dy;
 }
 progress_scroll(p);
 progress_cursor(p);
 u16 frames=p->frames,second=frames/20;
 if(second!=p->clock_second){
  progress_clock(frames);p->clock_second=second;
 }
 T[46]=p->refresh;
}
static void progress_bottom_patterns(const volatile u16 *maps){
 volatile u16 *tile=D+PROGRESS_MAP_WORD;
 for(u16 plane=0;plane<2;plane++,maps+=2048){
  const volatile u16 *bottom=maps+(OP_PORTRAIT_Y+PROGRESS_LAST_ROW)*64+OP_PORTRAIT_X;
  for(u16 x=0;x<OP_PORTRAIT_WIDTH;x++,tile+=16){
   u16 name=bottom[x],source=(name&2047)*32U;
   L(0xc00004)=((u32)(source&0x3fff)<<16)|(source>>14);
   for(u16 word=0;word<16;word++)tile[word]=DATA;
   /* The last two displayed rows come from the top of a flipped tile. */
   volatile u32 *edge=(volatile u32 *)(tile+(name&0x1000?0:12));
   edge[0]=edge[1]=0;
  }
 }
 transfer(D+PROGRESS_MAP_WORD,PROGRESS_EDGE_VRAM,2*OP_PORTRAIT_WIDTH*32);
}
static void progress_portrait(void){
 decode_detached(opponent_common.data,D,opponent_common.words,0);
 opponent_common_upload(transfer);
 decode_detached(opponent_history.data,D+opponent_common.words,opponent_history.words,0);
 const volatile u16 *page=opponent_page_data(menu_state.opponent,decode_detached);
 opponent_page_upload(page,0,transfer);

 transfer(OP_CORNER_ART,OP_CORNER_VRAM,OP_CORNER_BYTES);

 /* The selector retains its clipboard names. Substitute the restored names
    for the two covered rows when placing the portrait at the map origin. */
 const u16 (*corners)[OP_CORNER_WIDTH*OP_CORNER_HEIGHT]=opponent_corner_names[menu_state.opponent-1];
 const volatile u16 *maps=opponent_page_maps(page);
 /* Clearing both planes reveals black and keeps the strip attached to the
    moving portrait. The copied patterns belong to this scene's maps. */
 progress_bottom_patterns(maps);
 for(u16 plane=0;plane<2;plane++){
  volatile u16 *out=D+PROGRESS_MAP_WORD;
  for(u16 y=0;y<32;y++)for(u16 x=0;x<64;x++){
   u16 name=0;
   if(y<OP_PORTRAIT_HEIGHT&&x<OP_PORTRAIT_WIDTH){
    name=maps[(OP_PORTRAIT_Y+y)*64+OP_PORTRAIT_X+x];
    if(y<OP_CORNER_HEIGHT&&x<OP_CORNER_WIDTH)name=corners[plane][y*OP_CORNER_WIDTH+x];
    if(y==PROGRESS_LAST_ROW)name=(name&0xf800)|(PROGRESS_EDGE_VRAM/32+plane*OP_PORTRAIT_WIDTH+x);
   }
   *out++=name;
  }
  transfer(D+PROGRESS_MAP_WORD,plane?opponent_b(0):opponent_a(0),4096);
  maps+=2048;
 }
 L(0xc00004)=0xc0000000UL;
 vdp_words((const u16 *)(page+4),32);
}
static void progress_setup(OpponentProgress *p){
 video_setup(0,0);
 progress_portrait();
 decode_detached(COMPLETION_DIALOG_ART,D+PROGRESS_MAP_WORD,COMPLETION_DIALOG_WORDS,0);
 transfer(D+PROGRESS_MAP_WORD,COMPLETION_DIALOG_TOP_BASE*32U,COMPLETION_DIALOG_TOP_WORDS*2);
 transfer(D+PROGRESS_MAP_WORD+COMPLETION_DIALOG_TOP_WORDS,COMPLETION_DIALOG_BOTTOM_BASE*32U,
          (COMPLETION_DIALOG_WORDS-COMPLETION_DIALOG_TOP_WORDS)*2);
 transfer(ui_cursor,CURSOR*32,128);

 u16 palette[16]={0};
 palette[5]=UI_OPTIONS_DIALOG_RED;palette[15]=0x0eee;
 L(0xc00004)=0xc0400000UL;
 vdp_words(palette,16);
 vdp_words(ui_palette+48,16);

 address(0xf848);
 vdp_words(completion_dialog_sat,sizeof(completion_dialog_sat)/2);
 p->shown_cursor=~0UL;
 progress_cursor(p);
 progress_clock(0);
 progress_scroll(p);
}
static u16 progress_service(u16 frames,void *context){
 OpponentProgress *p=context;
 p->frames=frames;T[40]=frames;
 if(p->polled==p->refresh)return 0;
 u16 line=W(0xc00008)>>8;
 if(line<8||line>=192||CTRL&8)return 0;
 p->polled=p->refresh;
 MouseSample packet;MARK(94);mouse_poll(&packet);MARK(95);
 ui_input_update(&p->input,pad_read(),&packet);
 menu_state.cursor_x=p->input.x;menu_state.cursor_y=p->input.y;
 p->cursor=((u32)(p->input.connected?p->input.y+128:0)<<16)|(p->input.x+128);
 return !p->shake&&((p->input.pressed&PAD_B)||(p->input.clicked&(MOUSE_RIGHT|MOUSE_START)));
}
static void progress_crash_sound(OpponentProgress *p){
 /* Gameplay's RAM-resident driver is still loaded. Restart its sequencer
    with one crash event and no engine/skid flags; no music is loaded here. */
 AudioCarState sound={0};sound.crash=1;original_audio_reset(0);
 u16 before=acquire();const volatile u8 *initial=MB+(MB[6]?0xb0:0xa0);u16 tick=initial[0]|(initial[1]<<8);release(before);
 original_audio_submit(&sound);u16 heard=0;
 for(;;){
  progress_service(T[40],p);
  u16 before=acquire();const volatile u8 *stats=MB+(MB[6]?0xb0:0xa0);
  u16 active=stats[9],fault=MB[4],now=stats[0]|(stats[1]<<8);release(before);
  if(active&&now!=tick)heard=1;
  if(fault||(heard&&!active))break;
 }
 original_audio_mute();
}
static void complete_opponent(void){
 if(!h40_opponent_pending())return;
 OpponentProgress progress={0};ui_input_reset(&progress.input,320,224);
 progress.x=8;progress.y=8;progress.dx=2;progress.dy=1;
 progress.input.x=menu_state.cursor_x;progress.input.y=menu_state.cursor_y;
 progress.input.pad=pad_read();mouse_init();
 /* Neither the gameplay ISR nor the menu ISR may use the route arena while
    the CPU owns it. Keep gameplay's sound driver muted until a crash cue. */
 CTRL=0x8134;CTRL=0x8004;W(0xff00c4)=PROGRESS_OWNER;T[32]=MENU_MAIN;T[33]=1;
 M.region=(*(volatile u8*)0xa10001&0x40)?1:0;
 original_audio_mute();progress_setup(&progress);MARK(92);
 PROGRESS_STATE=&progress;
 (void)CTRL;
 __asm__ volatile("move.w #0x2000,%%sr":::"memory","cc");
 u16 result=h40_complete_opponent(progress_service,&progress);T[41]=result&~H40_OPPONENT_CRASH;
 if(result&H40_OPPONENT_CRASH){
  progress.shake=1;MARK(96);progress_crash_sound(&progress);
  MARK(97);
 }
 __asm__ volatile("move.w #0x2700,%%sr":::"memory","cc");
 MARK(93);
 CTRL=0x8104;PROGRESS_STATE=0;
 W(0xff00c4)=0;
 return;
}
