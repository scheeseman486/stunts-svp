#include "h40_intro_studio.h"
#include "h40_intro_studio_assets.h"
#include "video_mode.h"

#define STUDIO_CLOCK W(STUDIO_CLOCK_ADDRESS)
#define STUDIO_SAMPLED T[49]
#define STUDIO_POSES T[50]
#define STUDIO_BANK_BYTES 0x5000
#define STUDIO_NAMES_WORD 0x5000
#define STUDIO_MAP_A 0xa000
#define STUDIO_MAP_B 0xc000
#define STUDIO_MAP_BYTES (VIEW_W/8*VIEW_H/8*2)
#define STUDIO_MAP_TOP (4*64)
#define STUDIO_DMA_BYTES 4096
#define STUDIO_BLANK_TILE (0xbfe0/32)
#define STUDIO_CAR_VERTICES 0xe901
#define STUDIO_CAR_VERTEX_LIMIT 0xf200

/* Acknowledge elapsed refreshes even if one SSP request spans several. */
static void studio_service(void){
 u16 clock=STUDIO_CLOCK;
 if(clock!=STUDIO_SAMPLED){
  M.frames+=(u16)(clock-STUDIO_SAMPLED);
  STUDIO_SAMPLED=clock;
  intro_poll();
 }
 service();
}

static void studio_clock_start(u16 display){
 STUDIO_CLOCK=STUDIO_SAMPLED=0;
 CTRL=display|0x20;
 __asm__ volatile("move.w #0x2000,%%sr":::"memory","cc");
}

static void studio_clock_stop(u16 display){
 __asm__ volatile("move.w #0x2700,%%sr":::"memory","cc");
 CTRL=display;
}

/* Use the race's H40 DMA window, then restore H32 before active display. */
static u16 studio_dma_begin(u16 *used){
 while(!U.quit){
  u16 clock=STUDIO_CLOCK;
  if(clock!=*used&&video_enter_h40()){
   *used=clock;
   return 1;
  }
  studio_service();
 }
 return 0;
}

static u16 studio_publish(u16 bank,u16 bytes,u16 *used,u16 initial){
 const volatile u16 *pixels=D+bank/2;
 const volatile u16 *names=D+STUDIO_NAMES_WORD+(bank?0x520:0);
 /* The dictionary writes each bank into its own half of a 64-column map.
    Copy that half to a contiguous 32-column map for H32 scanout. */
 u16 *row=MUSIC_SHADOW;
 for(u16 y=0;y<VIEW_H/8;y++){
  for(u16 x=0;x<VIEW_W/8;x++)row[x]=names[x];
  row+=VIEW_W/8;names+=64;
  studio_service();
 }
 u16 map=bank?STUDIO_MAP_B:STUDIO_MAP_A;
 if(initial){
  black_dma(pixels,bank,bytes);
  black_dma(MUSIC_SHADOW,map+STUDIO_MAP_TOP,STUDIO_MAP_BYTES);
 }else{
  for(u16 off=0;off<bytes;){
   if(!studio_dma_begin(used))return 0;
   u16 n=frame_queue_chunk(bytes,off,STUDIO_DMA_BYTES);
   transfer(pixels+off/2,bank+off,n);
   off+=n;
   if(off==bytes&&n+STUDIO_MAP_BYTES<=STUDIO_DMA_BYTES&&blank_line()<=234)goto names;
   video_leave_h40();
  }
  if(!studio_dma_begin(used))return 0;
names:
  transfer(MUSIC_SHADOW,map+STUDIO_MAP_TOP,STUDIO_MAP_BYTES);
  video_leave_h40();
 }
 CTRL=0x8200|(map>>10);
 return 1;
}

static const u8 *studio_pose(const u8 *data,s16 *pose,u16 tick){
 for(u16 i=0,n=tick<STUDIO_CAR_TICK?4:9;i<n;i++){
  s16 delta=(s8)*data++;
  if(delta==-128){
   pose[i]=((u16)data[0]<<8)|data[1];
   data+=2;
  }else pose[i]+=delta;
 }
 return data;
}

static void intro_studio_run(u16 rate){
 video_setup(0,0);CTRL=0x8114;
 video_leave_h40();
 CTRL=0x9000; /* Both planes use 32-column names during H32 playback. */
 address(STUDIO_BLANK_TILE*32);
 for(u16 i=0;i<16;i++)DATA=0;
 for(u16 i=0;i<1024;i++)MUSIC_SHADOW[i]=STUDIO_BLANK_TILE;
 black_dma(MUSIC_SHADOW,STUDIO_MAP_A,2048);
 black_dma(MUSIC_SHADOW,STUDIO_MAP_B,2048);
 black_dma(MUSIC_SHADOW,0xe000,2048);
 for(u16 i=0;i<1280*2;i++)D[STUDIO_NAMES_WORD+i]=STUDIO_BLANK_TILE;
 L(0xc00004)=0xc0000000UL;
 for(u16 i=0;i<64;i++)DATA=i<16?ui_palette[i]:0;

 D[0xf922]=1; /* Finish the native raster with its exact tile dictionary. */
 STUDIO_POSES=0;
 s16 pose[9]={0};
 /* Borrow the inactive second actor's pixel-cache space. Leave its
    header untouched so racing can still initialize its cache normally. */
 Mesh countach=*h40_studio_countach();
 if(countach.vertex_count>(STUDIO_CAR_VERTEX_LIMIT-STUDIO_CAR_VERTICES)/3)fail(35);
 volatile Vec3 *vertices=(volatile Vec3 *)(D+STUDIO_CAR_VERTICES);
 for(u16 i=0;i<countach.vertex_count;i++){
  const Vec3 *source=countach.vertices+i;
  vertices[i]=(Vec3){2*source->x,2*source->y,2*source->z};
 }
 countach.vertex_dram=STUDIO_CAR_VERTICES;
 const u8 *data=studio_pose(studio_motion,pose,0);
 u16 tick=0,ink=0,view=0,used=0;
 studio_clock_start(0x8114);
 while(!U.quit){
  /* DOS matrices rotate the world in the opposite direction to the
     renderer's camera angles, and use the opposite local car yaw. */
  Camera camera={{pose[0],pose[1],pose[2]},-pose[3],-pose[4],168,STUDIO_NEAR_Z,STUDIO_ASPECT_ROLL,0};
  Instance objects[]={{tick>=STUDIO_LOGO_TICK?&studio_logo:&studio_log2,{1024,0,1024},0,256,0,0,0},
                      {&countach,{pose[5],pose[6],pose[7]},-pose[8],256,0,0,0}};
  u16 bank=view?STUDIO_BANK_BYTES:0;
  u16 bytes=h40_studio_render(objects,tick>=STUDIO_CAR_TICK?2:1,&camera,studio_stars,studio_star_inks,
                             &ink,1+tick,bank,studio_service);
  if(!bytes)fail(35);
  if(U.quit||!studio_publish(bank,bytes,&used,!tick))break;
  if(!tick){
   studio_clock_stop(0x8114);
   intro_fade(MENU_FADE_IN,0);
   used=0;
   studio_clock_start(0x8154);
  }
  INTRO_PROGRESS=tick;
  STUDIO_POSES++;
  view^=1;
  u16 next;
  do{
   studio_service();
   next=STUDIO_CLOCK*STUDIO_RATE/rate;
  }while(next<=tick&&!U.quit);
  if(next>=STUDIO_TICKS||U.quit)break;
  do{data=studio_pose(data,pose,++tick);}while(tick<next);
 }
 studio_clock_stop(STUDIO_POSES?0x8154:0x8114);
 D[0xf922]=0;
}
