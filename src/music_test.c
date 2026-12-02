/* Standalone H40 test menu grafted onto the frozen accepted real driving ROM.
   All mutable menu data borrows editor_workspace, released before race setup. */
#include "engine/types.h"
#include "menu_music.h"
#include "z80_ram_image.h"
#define W(a) (*(volatile u16 *)(a))
#define L(a) (*(volatile u32 *)(a))
#define CTRL W(0xc00004)
#define DATA W(0xc00000)
#include "pad.h"
#include "music_test_assets.h"
extern void original_audio_init(u16);
extern u16 menu_active,menu_track_index,menu_car_index,menu_opponent_index,editor_custom_active;
#define BUS W(0xa11100)
#define RESET W(0xa11200)
#define ZRAM ((volatile u8*)0xa00000)
#define MB (ZRAM+0x1e00)
#define TEST ((volatile u16*)0xff00c0)
#ifdef MUSIC_MENU_SPLIT
typedef MenuMusic MusicMenu;
#define M (*(MusicMenu*)MUSIC_RUNTIME_RAM)
#else
typedef struct {
 MENU_MUSIC_FIELDS
 #ifdef MUSIC_TEST_IRQ_SAFE
 u16 irq_mask;
#endif
 u16 shadow[2048],pattern[256];
} MusicMenu;
#define M (*(MusicMenu*)MUSIC_MENU_RAM)
#endif
#ifndef MUSIC_SHADOW
#define MUSIC_SHADOW (M.shadow)
#define MUSIC_PATTERN (M.pattern)
#endif
static void address(u16 at){L(0xc00004)=0x40000000UL|((u32)(at&0x3fff)<<16)|(at>>14);}
static u32 little(u8 off){return(u32)MB[off]|((u32)MB[off+1]<<8)|((u32)MB[off+2]<<16)|((u32)MB[off+3]<<24);}
static u16 acquire(void){
#ifdef H40_MENU_FRONTEND
 extern volatile u16 menu_mouse_irq_due;
 /* Reserve the last two counter values for the early-active interrupt.
    PAL also repeats them mid-VBlank; waiting there costs at most two lines. */
 if(W(0xff00c4)==1&&!W(0xff0142)){
  if(menu_mouse_irq_due)while((W(0xc00008)>>8)>=254){}
  /* Do not hold the Z80 bus across the early-active mouse interrupt. */
  while(menu_mouse_irq_due&&!(W(0xc00004)&8)&&((W(0xc00008)>>8)<8||(W(0xc00008)>>8)>250)){}
 }
 if(W(0xff0140)==6)while(!(W(0xc00004)&8)&&(W(0xc00008)>>8)>=210){}
 /* Keep Z80 bus arbitration outside the portrait's three HBlank bursts.
    Interrupts remain enabled while waiting for this short scanline window. */
 if(W(0xff0140)==6&&!W(0xff0142))while((W(0xc00008)>>8)>=10&&(W(0xc00008)>>8)<144){}
 if(W(0xff0140)==3&&!W(0xff0142))while((W(0xc00008)>>8)>=92&&(W(0xc00008)>>8)<116){}
#endif
 u16 before=W(0xc00008);
#ifdef MUSIC_TEST_IRQ_SAFE
 u16 mask;__asm__ volatile("move.w %%sr,%0\n move.w #0x2700,%%sr":"=d"(mask)::"memory","cc");M.irq_mask=mask;
#endif
 BUS=0x100;while(BUS&0x100){}return before;}
static void release(u16 before){BUS=0;u16 after=W(0xc00008);u16 a=before>>8,b=after>>8;u16 lines=b>=a?b-a:0;if(lines>M.max_hold)M.max_hold=lines;M.hold_events++;
#ifdef MUSIC_TEST_IRQ_SAFE
 u16 mask=M.irq_mask;__asm__ volatile("move.w %0,%%sr"::"d"(mask):"memory","cc");
#endif
 }
static void stop(void){
 u16 b=acquire();MB[3]=1;release(b);
 for(u16 n=0;n<60000;n++){b=acquire();u16 done=MB[0]==0x53;release(b);if(done)return;for(u16 j=0;j<64;j++)__asm__ volatile("nop");}
 M.fault=2;
}
/* Servicing a result frame must not stall cache/DMA preparation while the
   palette IRQ owns the bus window. The resident Z80 keeps consuming its ring. */
static u16 music_service_safe(void){
#ifdef H40_MENU_FRONTEND
 if(W(0xff0140)==6&&!W(0xff0142)){
  u16 line=W(0xc00008)>>8;
  if(line>=8&&line<144)return 0;
  if(!(W(0xc00004)&8)&&line>=210)return 0;
 }
#endif
 return 1;
}
static void sample(void){
 if(!music_service_safe())return;
 u16 before=acquire();if(!(MB[10]&1))M.ticks=little(12);M.fault|=MB[8];if(!(MB[9]&1)){u16 tail=MB[6]|((u16)MB[7]<<8);M.space=(tail-M.head-1)&4095;}release(before);
 before=acquire();if(!(MB[10]&1))M.writes=little(16);release(before);
 before=acquire();if(!(MB[10]&1))M.loops=little(20);release(before);
 L(0xff00c8)=M.ticks;L(0xff00cc)=M.fault;W(0xff00d0)=M.max_hold;W(0xff00d2)=M.min_fill;L(0xff00d4)=M.transitions;L(0xff00d8)=M.frames;L(0xff00dc)=M.writes;L(0xff00e0)=M.loops;
}
static __attribute__((noinline)) void feed_packet(void){
#ifdef MUSIC_PACKED_STREAMS
 u32 bytes=music_sizes[M.song];
#else
 const u8 *source=music_streams[M.song*2+M.region]+M.cursor;u32 bytes=music_sizes[M.song*2+M.region];
#endif
 u16 head=M.head,n=16;if(bytes-M.cursor<n)n=bytes-M.cursor;if(4096-head<n)n=4096-head;
#ifdef MUSIC_PACKED_STREAMS
 /* A refill spans at most five four-byte blocks, even when the Z80 ring
    wraps. Fetch their immutable pointers before taking the Z80 bus. */
 u32 decoded[5], *output=decoded;
 u16 offset=(u16)M.cursor&3, words=((offset+n+3)>>2)-1, index;
 const u8 *pool=music_word_pool;
 const u16 *word=music_word_indices[M.song]+((u16)M.cursor>>2);
 __asm__ volatile(
  "1: move.w (%[word])+,%[index]\n"
  "move.l (0,%[pool],%[index].w),(%[output])+\n"
  "dbra %[words],1b"
  : [word] "+a"(word),[output] "+a"(output),[words] "+d"(words),[index] "=&d"(index)
  : [pool] "a"(pool)
  : "memory","cc");
 u8 *source=(u8 *)decoded+offset;
 /* Commit the PAL patch cursor only once the Z80 accepted the refill. */
 u16 patch=menu_state.music_pal_patch, next=M.pal_next;
 if(M.region){
  const u8 *gaps=music_pal_gaps[M.song]+patch+1;
  const u8 *values=music_pal_values[M.song]+patch;
  u16 cursor=M.cursor,end=cursor+n;
  while(next<end){
   source[next-cursor]=*values++;
   next+=*gaps++;
   patch++;
  }
 }
 if(!music_service_safe())return;
#endif
 const u8 *packet=source;
 volatile u8 *dest=ZRAM+0xc00+head;
 u16 before=acquire();if(MB[9]&1){release(before);return;}
 u16 tail=MB[6]|((u16)MB[7]<<8),free=(tail-head-1)&4095;
 if(free>=n){u16 count=n-1;
  __asm__ volatile("1: move.b (%0)+,(%1)+\n dbra %2,1b" : "+a"(packet),"+a"(dest),"+d"(count)::"memory","cc");
  head=(head+n)&4095;MB[4]=head;MB[5]=head>>8;
 }else n=0;
 release(before);M.head=head;M.space-=n;M.cursor+=n;if(M.cursor==bytes)M.cursor=0;M.refills+=n;
#ifdef MUSIC_PACKED_STREAMS
 if(n&&M.region){
  M.pal_next=M.cursor?next:music_pal_gaps[M.song][0];
  menu_state.music_pal_patch=M.cursor?patch:0;
 }
#endif
 u16 fill=(head-tail)&4095;if(fill<M.min_fill)M.min_fill=fill;
}
static void feed(void){
 if(M.space>=16&&music_service_safe())feed_packet();
}
static void service(void){u16 line=W(0xc00008)>>8;if(line!=M.last_line){M.last_line=line;if(!(line&3))feed();}}
#ifdef MUSIC_PACKED_STREAMS
enum { MUSIC_PRIME_BYTES = 224 * 16 };
/* Both H40 starts own the loading curtain and hold BUSREQ while installing
   the driver. Its stopped consumer cannot observe an uncommitted head. */
static void prime_music_ring(u16 song) {
 volatile u8 *dest=ZRAM+0xc00;
 const u16 *indices=music_word_indices[song];
 for(u16 count=MUSIC_PRIME_BYTES/4;count;count--){
  const u8 *source=music_word_pool+*indices++;
  __asm__ volatile(
   ".rept 4\n move.b (%0)+,(%1)+\n .endr"
   : "+a"(source),"+a"(dest)::"memory");
 }
 u16 patch=0,next=0;
 if(M.region){
  const u8 *gaps=music_pal_gaps[song];
  const u8 *values=music_pal_values[song];
  next=*gaps++;
  while(next<MUSIC_PRIME_BYTES){
   ZRAM[0xc00+next]=*values++;
   next+=*gaps++;
   patch++;
  }
 }
 M.pal_next=next;
 menu_state.music_pal_patch=patch;
 MB[4]=MUSIC_PRIME_BYTES&255;
 MB[5]=MUSIC_PRIME_BYTES>>8;
}
#endif
static u16 prepare_music(u16 song,u16 first){
 if(!first)stop();
 u16 before=acquire();
 z80_install_image(ZRAM,music_image,sizeof(music_image));
#ifdef MUSIC_PACKED_STREAMS
 prime_music_ring(song);
#endif
 MB[2]=M.region;RESET=0;for(u16 i=0;i<16;i++)__asm__ volatile("nop");RESET=0x100;release(before);
 for(u16 n=0;n<60000;n++){before=acquire();u16 ready=MB[0]==0x4d;release(before);if(ready)break;if(n==59999){M.fault=3;return 0;}for(u16 j=0;j<64;j++)__asm__ volatile("nop");}
 M.song=song;M.last_line=65535;
#ifdef MUSIC_PACKED_STREAMS
 M.cursor=M.head=MUSIC_PRIME_BYTES;
 M.space=4095-MUSIC_PRIME_BYTES;
 M.refills+=MUSIC_PRIME_BYTES;
#else
 M.cursor=0;M.head=0;M.space=4095;M.min_fill=4095;
 for(u16 i=0;i<224;i++)feed();
#endif
 M.min_fill=M.head;M.max_hold=0;M.hold_events=0;W(0xff00c6)=song;
 return 1;
}
static void play_prepared_music(void){
 u16 before=acquire();MB[1]=1;release(before);
}
static void start(u16 song,u16 first){
 if(prepare_music(song,first))play_prepared_music();
}
#ifndef MUSIC_TEST_SERVICE_ONLY
static void text(u16 x,u16 y,const char *s){while(*s&&x<40){u16 c=*s++;if(c>='a'&&c<='z')c-=32;MUSIC_SHADOW[y*64+x++]=(c>=32&&c<96)?c-31:0;}}
static void number(u16 x,u16 y,u32 n){char s[11];s[10]=0;for(u16 i=10;i;i--){s[i-1]='0'+n%10;n/=10;}text(x,y,s);}
static void plan(void){
 for(u16 y=0;y<32;y++){for(u16 x=0;x<64;x++)MUSIC_SHADOW[y*64+x]=(128+M.page*512+((x+y*3+M.screen*23)&255))|0x2000;service();}
 text(4,2,"STUNTS / SVP - H40 MUSIC TEST");text(4,4,music_names[M.selected]);text(4,6,"ORIGINAL ADLIB SCORE / SIX FM BASELINE");
 text(4,9,"LEFT/RIGHT: SELECT SONG   A: PLAY");text(4,11,"B: HEAVY TRANSITIONS ON/OFF");text(4,13,"C: NEXT SCREEN   START: DRIVE COUN");
 text(4,16,M.stress?"HEAVY TRANSITIONS: ON ":"HEAVY TRANSITIONS: OFF");
 text(4,18,"MUSIC TICKS");number(23,18,M.ticks);text(4,20,"UNDERRUN/FAULT");number(23,20,M.fault);
 text(4,22,"COMPLETED TRANSITIONS");number(27,22,M.transitions);
 text(4,25,"START IN RACE RETURNS TO MUSIC TEST");
 M.step=0;
}
static void dma(const u16 *source,u16 dest,u16 bytes){
 u32 a=(u32)source>>1;u16 n=bytes/2;CTRL=0x9300|(n&255);CTRL=0x9400|(n>>8);CTRL=0x9500|(a&255);CTRL=0x9600|((a>>8)&255);CTRL=0x9700|((a>>16)&127);L(0xc00004)=0x40000080UL|((u32)(dest&0x3fff)<<16)|(dest>>14);while(CTRL&2){}while(!(CTRL&0x200)){}
}
/* PAL repeats V-counter 224 within VBlank; line 64 occurs once. Crossing
   that active line first gives one DMA slot per physical refresh even while
   display is disabled (the status VBlank bit is forced high then). */
static void wait_blank(void){while((W(0xc00008)>>8)!=64)service();while((W(0xc00008)>>8)!=224)service();}
static void setup(void){
 wait_blank();CTRL=0x8114;CTRL=0x8004;CTRL=0x8a00;CTRL=0x8c81;CTRL=0x8230;CTRL=0x8405;CTRL=0x857c;CTRL=0x8700;CTRL=0x8b00;CTRL=0x8d38;CTRL=0x9001;CTRL=0x8f02;CTRL=0x9100;CTRL=0x9200;
 L(0xc00004)=0x40000010;for(u16 i=0;i<40;i++)DATA=0;
 address(0);for(u16 i=0;i<16;i++)DATA=0;for(u16 i=0;i<sizeof(menu_font)/sizeof(u16);i++){DATA=menu_font[i];if(!(i&63))service();}
 address(0xa000);for(u16 i=0;i<4096;i++){DATA=0;if(!(i&63))service();}
 address(0xf800);for(u16 i=0;i<320;i++)DATA=0;
 L(0xc00004)=0xc0000000UL;for(u16 p=0;p<4;p++)for(u16 i=0;i<16;i++)DATA=i?((i&7)*0x222):0;
 M.page=0;M.screen=0;plan();
}
static void step(void){
 /* 32 KiB of pattern traffic plus a complete 4 KiB hidden map per scene.
    Each refresh performs at most four preplanned 512-byte source transfers. */
 u16 base=M.page?0x5000:0x1000,at=M.step;
 if(at<64){for(u16 i=0;i<256;i++){u16 v=(i+at*13+M.screen*71);MUSIC_PATTERN[i]=(v&15)*0x1111;if(!(i&31))service();}feed();wait_blank();
  for(u16 n=0;n<4&&M.step<64;n++,M.step++){dma(MUSIC_PATTERN,base+(M.step&31)*512,512);feed();}
 }else if(at<72){feed();wait_blank();for(u16 n=0;n<4&&M.step<72;n++,M.step++){u16 off=(M.step-64)*256;dma(MUSIC_SHADOW+off,(M.page?0xd000:0xc000)+off*2,512);feed();}
 }else{wait_blank();CTRL=M.page?0x8234:0x8230;CTRL=0x8154;M.page^=1;M.transitions++;M.step=73;}
}
void music_menu(void){
 __asm__ volatile("move.w #0x2700,%%sr":::"memory","cc");
 for(u16 i=0;i<sizeof(M)/2;i++)((u16*)&M)[i]=0;
 M.region=(*(volatile u8*)0xa10001&0x40)?1:0;M.stress=1;menu_active=1;
 L(0xff00c0)=0x4d555349;W(0xff00c4)=1;start(0,1);setup();M.previous=pad_read();
 for(;;){
  feed();sample();u16 pad=pad_read(),pressed=pad&~M.previous;M.previous=pad;
  if(pressed&PAD_START)break;
  if(pressed&PAD_LEFT){M.selected=(M.selected+3)&3;plan();}
  if(pressed&PAD_RIGHT){M.selected=(M.selected+1)&3;plan();}
  if(pressed&PAD_A){start(M.selected,0);plan();}
  if(pressed&PAD_B){M.stress^=1;plan();}
  if((pressed&PAD_C)||(M.stress&&M.step==73)){M.screen++;plan();}
  if(M.step!=73)step();else wait_blank();M.frames++;
 }
 stop();CTRL=0x8104;original_audio_init(M.region?50:60);menu_track_index=3;menu_car_index=2;menu_opponent_index=6;editor_custom_active=0;menu_active=0;W(0xff00c4)=2;
}

#endif /* MUSIC_TEST_SERVICE_ONLY */
