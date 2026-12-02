/* H40 VGA showroom test. CPU places commands; SSP draws into bounded tile RAM.
   Frozen accepted music/model assets remain intact. Vehicle work stops for UI. */
#ifdef H40_MENU_FRONTEND
#include "menu_state.h"
#include "h40_results.h"
#include "h40_track_preview.h"
#include "ui_prompt.h"
#define MUSIC_MENU_SPLIT
#define MUSIC_RUNTIME_RAM (&menu_state.music)
#define MUSIC_SHADOW ((u16*)MUSIC_MENU_RAM)
#define MUSIC_PATTERN ((u16*)(MUSIC_MENU_RAM+4096))
#endif
#define MUSIC_TEST_IRQ_SAFE
#define MUSIC_TEST_SERVICE_ONLY
#define service music_service
#include "music_test.c"
#undef service
#include "engine/geometry.h"
#include "mouse.h"
#include "ui_input.h"
#include "car_ui_assets.h"
#include "frame_queue.h"
#define D ((volatile u16*)0x300000UL)
/* Fixed observer window. The H40 game links its data above these 64 words. */
#define T (*(volatile u16 (*)[64])0xff0100UL)
#define MARK(n) (CTRL=0x9c00|(n))
#define XST W(0xa15000)
#define STATUS W(0xa15004)
#define JOBS 0x9000
#define PACKED 0x6000
#define COMMON 0x7400
#define UI_WORDS (560*16)
#define CAR_WORDS (192*16)
#define JOB_LIMIT 1800
#define DMA_BUDGET 3072
#define UI_A 384
#define UI_B 640
#ifdef H40_MENU_FRONTEND
#define CAR_A CAR_PATTERN_BASE
#define CAR_B (CAR_PATTERN_BASE+256)
#else
#define CAR_A 896
#define CAR_B 1152
#endif
#define CURSOR 1408U
#define CORNER 1412U
/* DOS origin (160,50), menu top margin 12, unscrolled car map at y=8.
   The native pixel viewport is (32,0,192,96); its projection origin is (128,54). */
#define CAR_MAP_ROW 1
#ifdef H40_MENU_FRONTEND
typedef struct {const volatile u16 *source;u16 dest,bytes;} MenuTransfer;
typedef struct {
 PreviewTrackEntry entries[PREVIEW_TRACK_COUNT];
 volatile u16 current,total,next,first,focus,popup,shown,dragging,busy;
 u16 drawn_first,drawn_focus,bank,sky,waiting_ticks,waiting_shown,ink_ready,painted_first,list_bank,slot_tiles;
 u8 name_cols[PREVIEW_TRACK_COUNT];
 u16 list_upload_first,list_upload_focus;
 u16 footer_focus,footer_drawn;
 volatile u16 list_upload;
 volatile u16 list_drawing;
 s16 grab;
} TrackPreview;
#define CAR_MAP_BASE 0xc000U
#else
#define CAR_MAP_BASE 0xc000U
#endif
typedef struct {
 UiInput input;volatile u16 desired,shown,focus,manual,quit;u16 ui_bank,car_bank,angle,jobs,sequence,job_count,ready,music_sample_due;
 u16 unique,ui_names[768],zero_map[768];
 u16 clear_car,draw_words,draw_commands,shown_manual,car_map_valid;
 u16 last_line,last_pad_line,input_gate,service_guard,sat[40],common_valid,sat_gate,blink_count,blink_phase;
 volatile u16 upload_state;u16 upload_offset,upload_bytes,upload_tile,upload_angle,corner_loaded;
#ifdef H40_MENU_FRONTEND
 volatile u16 loading,target,paint,fade_active;u16 shown_paint,tail,static_sat[108],portrait_palette[16];
 volatile u16 irq_index;u16 irq_records[42];
 volatile u16 prep_state;u16 prep_count,prep_index,prep_offset,prep_kind,prep_bank,prep_id;
 MenuTransfer prep[66];
 u16 panel_active,panel_pending,panel_car[2],panel_manual[2],transmission[72],upload_car;
 volatile u16 opponent_desired,opponent_shown;u16 opponent_active,opponent_cached[2],opponent_palette[2][32],opponent_map[2][128];
 MouseSample mouse_packet;u16 mouse_pad_activated;volatile u16 mouse_due,mouse_ready;
 ResultsScores scores;
 UiPrompt result_prompt_buttons[3];
 volatile u16 race_requested,warning,warning_shown;
 u16 main_map_word,main_tail,warning_hover,warning_focus_shown;
 TrackPreview tp;
#endif
 u32 polls,events,vehicles,batches;
} CarUI;
#ifdef H40_MENU_FRONTEND
#define U (*(CarUI*)(MUSIC_MENU_RAM+4608))
#else
#define U (*(CarUI*)((u8*)&M+sizeof(MusicMenu)))
#endif
#ifdef H40_MENU_FRONTEND
typedef char workspace_fits[(sizeof(CarUI)+4608<=10000)?1:-1];
#else
typedef char workspace_fits[(sizeof(CarUI)+sizeof(MusicMenu)<=16384)?1:-1];
#endif
static void address(u16);
static void service(void);
static void sprites(void);
static void car_upload_vblank(void);
static void car_drain(void){while(U.upload_state)service();}
/* NTSC repeats E5..EA after EA. Treat ambiguous E5..EA as the later
   occurrence; otherwise a mouse handshake can masquerade as early VBlank. */
static u16 blank_line(void){u16 line=W(0xc00008)>>8;return !M.region&&line>=229?line+6:line;}
static void fail(u16 code){T[10]=code;L(0xff0000)=0x4641494c;for(;;)service();}
static void focus(u16 n){if(U.focus!=n){U.focus=n;U.blink_count=U.blink_phase=0;T[8]=n;MARK(60);}}
#ifdef H40_MENU_FRONTEND
enum { FRONTEND_FADE_ACTIVE=1, FRONTEND_FADE_SHOWROOM_PREP=2 };
extern volatile u16 menu_mouse_irq_due;
static void input_sample(void);
static void menu_mouse_service(void);
static void menu_sprites(void);
static void menu_palette_vblank(void);
static void menu_warning_vblank(void);
static void menu_upload_vblank(void);
static void tp_waiting_vblank(void);
static void tp_list_focus_vblank(void);
static void tp_scroll_vblank(void);
static void menu_car_commit(void);
static u16 menu_car_ready(void);
static void menu_transmission_publish(void);
static void menu_make_ui(u16);
static void submit(void);
static u16 submit_begin(void);
static void submit_finish(u16 request);
static void job(u16,u16,u16,u16,u16,u16);
#else
static void input_sample(void){
 MouseSample mouse;mouse_poll(&mouse);u16 pad=pad_read();ui_input_update(&U.input,pad,&mouse);u16 pressed=U.input.pressed;U.polls++;if(++U.blink_count>=(M.region?15:18)){U.blink_count=0;U.blink_phase^=1;}MARK(69);
 if(U.input.connected&&(mouse.dx||mouse.dy||(U.input.clicked&MOUSE_LEFT))){if(U.input.x>=229&&U.input.x<=316)for(u16 i=0;i<5;i++)if(U.input.y>=119+i*18&&U.input.y<137+i*18)focus(i);}
 if(pressed&PAD_UP)focus((U.focus+4)%5);
 if(pressed&PAD_DOWN)focus((U.focus+1)%5);
 if(pressed&PAD_RIGHT){U.desired=(U.desired+1)%11;U.events++;MARK(60);}
 if(pressed&PAD_LEFT){U.desired=(U.desired+10)%11;U.events++;MARK(60);}
 if((pressed&PAD_A)||(U.input.clicked&MOUSE_LEFT)){
  U.events++;MARK(60);
  if(U.focus==1)U.desired=(U.desired+1)%11;
  else if(U.focus==2)U.desired=(U.desired+10)%11;
  else if(U.focus==0)U.quit=1;
  else if(U.focus==3)U.manual^=1;
 }
 if((pressed&PAD_START)||(U.input.clicked&MOUSE_START))U.quit=1;
 if(U.input.clicked&MOUSE_RIGHT){U.desired=(U.desired+10)%11;U.events++;MARK(60);}
 T[3]=U.desired;T[7]=U.events;T[8]=U.focus;T[13]=U.polls;T[14]=U.manual;T[24]=U.input.x;T[25]=U.input.y;T[26]=U.input.connected;T[27]=U.input.buttons;
}
#endif
static void service(void){u16 line=W(0xc00008)>>8;
#ifdef H40_MENU_FRONTEND
 if(menu_state.screen==MENU_RESULTS){if(U.music_sample_due&&line>=144&&line<200){U.music_sample_due=0;sample();}}
 else if(menu_state.screen==MENU_TRACK_PREVIEW){
  if(line>=8&&line<208){
   if(U.music_sample_due){U.music_sample_due=0;sample();}
   /* A long preview can miss the regular four-line feed slots while the
      68000 builds a run. Refill on every available foreground service. */
   feed();
  }
 }
 else
#endif
 if(line==64&&U.last_line!=64)sample();U.last_line=line;
#ifdef H40_MENU_FRONTEND
 menu_mouse_service();
#endif
 music_service();}
static void blank(void){while((W(0xc00008)>>8)>=64)service();while((W(0xc00008)>>8)<64)service();M.frames++;feed();sample();while((W(0xc00008)>>8)<224)service();}
static void transfer(const volatile u16 *src,u16 dest,u16 bytes){
#ifdef H40_MENU_FRONTEND
 u16 mask;__asm__ volatile("move.w %%sr,%0\n move.w #0x2700,%%sr":"=d"(mask)::"memory","cc");
#endif
 /* SVP cartridge ROM/RAM DMA has one delayed source word. Protect the preceding word. */
 if((u32)src<0x400000UL){u16 before;L(0xc00004)=((u32)((dest-2)&0x3fff)<<16)|((dest-2)>>14);before=DATA;
  u32 a=(u32)src>>1;u16 n=bytes/2+1;CTRL=0x9300|(n&255);CTRL=0x9400|(n>>8);CTRL=0x9500|(a&255);CTRL=0x9600|((a>>8)&255);CTRL=0x9700|((a>>16)&127);L(0xc00004)=0x40000080UL|((u32)((dest-2)&0x3fff)<<16)|((dest-2)>>14);while(CTRL&2){}while(!(CTRL&0x200)){}address(dest-2);DATA=before;
 }else{u32 a=(u32)src>>1;u16 n=bytes/2;CTRL=0x9300|(n&255);CTRL=0x9400|(n>>8);CTRL=0x9500|(a&255);CTRL=0x9600|((a>>8)&255);CTRL=0x9700|((a>>16)&127);L(0xc00004)=0x40000080UL|((u32)(dest&0x3fff)<<16)|(dest>>14);while(CTRL&2){}while(!(CTRL&0x200)){}}
#ifdef H40_MENU_FRONTEND
 __asm__ volatile("move.w %0,%%sr"::"d"(mask):"memory","cc");
#endif
}

static void sprites(void){
#ifdef H40_MENU_FRONTEND
 menu_sprites();
#else
 static const u16 flags[4]={0,0x800,0x1000,0x1800};u16 slot=U.blink_phase?8:4;
 u16 px=U.input.connected?128+U.input.x:0,py=U.input.connected?128+U.input.y:0;
 if(T[16]!=U.focus||U.sat[16]!=py||U.sat[19]!=px){
 u16 l=UI_SELECTOR_LEFT,r=UI_SELECTOR_RIGHT,t=UI_SELECTOR_TOP+18*U.focus,b=t+9;
 for(u16 i=0;i<4;i++){u16 *s=U.sat+i*4;s[0]=128+(i&2?b:t);s[1]=i+1;s[2]=CORNER+flags[i]+0xe000;s[3]=128+(i&1?r:l);}
 /* Shared corner patterns differ only in the two flashing ink slots. */
 U.sat[16]=128+U.input.y;U.sat[17]=0x500;U.sat[18]=CURSOR|0xe000;U.sat[19]=128+U.input.x;
 U.sat[16]=py;U.sat[19]=px;U.sat[13]=4;
 transfer(U.sat,0xf800,40);T[16]=U.focus;MARK(73);}
 if(U.corner_loaded!=slot){const u16 *corner=slot==4?ui_corner:ui_corner_alt;transfer(corner,CORNER*32,32);U.corner_loaded=slot;}

#endif
}
void car_ui_vblank(void){if(U.ready){
#ifdef H40_MENU_FRONTEND
 if(U.fade_active){
  if(U.fade_active==FRONTEND_FADE_SHOWROOM_PREP)menu_palette_vblank();
  return;
 }
 if(menu_state.fade_pending&&menu_state.screen==MENU_RESULTS&&!U.loading)return;
 if(menu_state.screen==MENU_RESULTS){
  u16 map_pending=menu_results_map_pending();U.music_sample_due=1;
  if(map_pending)menu_results_vblank();
  input_sample();
  /* Continue changes both the strip and the focused button. The results
     publisher writes the new selector when the strip is visible. Uploading
     the outgoing selector here can also upload its blinking tile twice. */
  if(!U.loading&&menu_state.result_actions==menu_results_actions_shown()&&blank_line()<=240)menu_sprites();
  if(!map_pending)menu_results_vblank();
  menu_mouse_irq_due=1;return;
 }
#endif
#ifdef H40_MENU_FRONTEND
 if(menu_state.screen==MENU_TRACK_PREVIEW){
  U.music_sample_due=1;
  if(CTRL&8)tp_scroll_vblank();
 }
 menu_palette_vblank();
#endif
 input_sample();
#ifdef H40_MENU_FRONTEND
 if(menu_state.screen==MENU_TRACK_PREVIEW&&(CTRL&8)){
  T[53]=blank_line();tp_list_focus_vblank();
 }
#endif
 if((CTRL&8)&&blank_line()>=224&&blank_line()<=246){U.sat_gate=1;
#ifdef H40_MENU_FRONTEND
 menu_warning_vblank();
#endif
 sprites();
#ifdef H40_MENU_FRONTEND
 menu_transmission_publish();menu_upload_vblank();
 if(menu_state.screen==MENU_TRACK_PREVIEW)tp_waiting_vblank();
#endif
 car_upload_vblank();}}}
static void upload(const volatile u16 *src,u16 dest,u16 bytes,const u16 *map,u16 mapdest,u16 mapbytes){
 u16 at=0;
 while(at<bytes||mapbytes){blank();if(!U.sat_gate){U.sat_gate=1;sprites();}
  /* The mouse handshake can consume thirteen blanking lines. Coalesce the
     immutable UI pixels: repeated DRAM guards/setups cost several lines each. */
  u16 line=blank_line();if(line>244)continue;
  u16 budget=line<=232?DMA_BUDGET:line<=240?2048:1866;budget-=72;
  if(at<bytes){u16 n=bytes-at;if(n>budget-2)n=budget-2;transfer(src+at/2,dest+at,n);at+=n;budget-=n+2;}
  /* A 96-line car clear plus the 14-row UI map does not fit one bounded
     NTSC VBlank with mouse/SAT work. Retire the old car first; publish the
     new panel at the next available VBlank, keeping the room visible. */
  if(at==bytes&&U.clear_car&&1536<=budget&&blank_line()<=246){transfer(U.zero_map,CAR_MAP_BASE+CAR_MAP_ROW*128,1536);U.clear_car=0;budget-=1536;}
  if(at==bytes&&mapbytes&&!U.clear_car&&mapbytes<=budget&&blank_line()<=246){transfer(map,mapdest,mapbytes);mapbytes=0;}
 }
}
static void car_upload_vblank(void){
#ifdef H40_MENU_FRONTEND
 /* The black loader publishes its first frame synchronously. Letting this
    consumer run as well can clear panel_pending between the foreground's
    readiness check and panel_commit(), underflowing its bank index. */
 if(U.loading)return;
#endif
 /* H40 adapter for the game's one-pending-frame queue: immutable pixels,
    bounded early-VBlank chunks, names last, ownership released on commit.
    Projection/faces/sort may run concurrently, raster/pack may not. */
 u16 line=blank_line();if(!U.upload_state||line>246)return;
 /* A connected mouse consumes about thirteen lines. Admit a smaller chunk
    after its handshake/SAT, instead of deferring the same frame forever. */
#ifdef H40_MENU_FRONTEND
 /* PAL can use the larger early-NTSC batch in VBlank too. Test the
    blanking status after the pixel transfer because the counter can wrap. */
 u16 pal=M.region;
#else
 u16 pal=0;
#endif
 u16 ceiling=pal||line<=232?3072:line<=240?2048:1024;
 u16 limit=pal||line<=232?4608:line<=240?3584:2048;
 u16 n=frame_queue_chunk(U.upload_bytes,U.upload_offset,ceiling);
 u16 combine=n==U.upload_bytes-U.upload_offset&&n+1536<=limit;
 if(n){transfer(D+0x2800+U.upload_offset/2,U.upload_tile*32+U.upload_offset,n);U.upload_offset+=n;}
 if(combine&&(pal?(CTRL&8):blank_line()<=248)
#ifdef H40_MENU_FRONTEND
 &&menu_car_ready()
#endif
 ){transfer(U.ui_names,CAR_MAP_BASE+CAR_MAP_ROW*128,1536);T[12]=U.upload_angle;U.vehicles++;T[5]=U.vehicles;
#ifdef H40_MENU_FRONTEND
 menu_car_commit();
#endif
 MARK(65);U.upload_state=FRAME_FREE;}
 else U.upload_state=U.upload_offset==U.upload_bytes?FRAME_NAMES:FRAME_PIXELS;
}
#ifdef H40_MENU_FRONTEND
static void decode_record(volatile u16 *record,const u16 *src,volatile u16 *dst,u16 count,u16 history){
 u32 start=dst-D;
 if(!count||start<history||(u32)count+history>=32768||start+count>65536UL)fail(16);
 u32 source=(u32)src>>1;
 D[0xf9e3]=0;
 record[0]=9;record[1]=start;record[2]=count;record[3]=source;
 record[4]=0x800|(source>>16);record[5]=history;
}
static void decode_job(const u16 *src,volatile u16 *dst,u16 count,u16 history){
 if(U.jobs==JOB_LIMIT){u16 request=submit_begin();submit_finish(request);}
 decode_record(D+JOBS+U.jobs*6,src,dst,count,history);
 if(!(++U.jobs&3))service();
}
static u16 decode_begin(const u16 *src,volatile u16 *dst,u16 count,u16 history){
 decode_job(src,dst,count,history);
 return submit_begin();
}
static void decode_finish(u16 request){
 submit_finish(request);
 if(D[0xf9e3])fail(17);
}
static void decode_with_history(const u16 *src,volatile u16 *dst,u16 count,u16 history){
 decode_finish(decode_begin(src,dst,count,history));
}
#endif
static void decode(const u16 *src,volatile u16 *dst,u16 count){
#ifdef H40_MENU_FRONTEND
 decode_with_history(src,dst,count,0);
#else
 u16 at=0;while(at<count){u16 token=*src++,n=(token&16383)+1,kind=token>>14;if(at+n>count||kind==3){fail(1);return;}u16 value=kind?*src++:0;
  for(u16 i=0;i<n;i++){dst[at]=kind==0?*src++:kind==1?value:dst[at-value];at++;if(!(at&31))service();}}
#endif
}

static u16 start_jobs(u16 count,u16 sequence){
#ifdef H40_MENU_FRONTEND
 D[0xf9e0]=0x8000|count;
#else
 D[0xf9e0]=count;
#endif
 u16 request=0x5000|(sequence&4095);
 (void)STATUS;T[11]=request;MARK(66);XST=request;
 return request;
}
static void wait_jobs(u16 request,void (*pump)(void)){
 u32 guard=0;while(!(STATUS&1)){if(pump)pump();if(++guard==2000000)fail(2);}
 if(XST!=request)fail(3);
 MARK(67);
}
static u16 submit_begin(void){
 return U.jobs?start_jobs(U.jobs,++U.sequence):0;
}
static void submit_finish(u16 request){
 if(!request)return;
 wait_jobs(request,service);
 U.job_count++;T[6]=U.job_count;U.jobs=0;
}
#ifdef H40_MENU_FRONTEND
/* Black progress setup shares the menu decoder but the game still owns
   the track arena, including the normal job builder's CPU workspace. */
static void decode_detached(const u16 *src,volatile u16 *dst,u16 count,u16 history){
 decode_record(D+JOBS,src,dst,count,history);
 wait_jobs(start_jobs(1,0xfff),0);
 if(D[0xf9e3])fail(17);
}
#endif
static void submit(void){submit_finish(submit_begin());}
static void job(u16 kind,u16 dest,u16 count,u16 stride,u16 keep,u16 ink){
 u16 invalid=kind<6&&((dest>=0x3400&&dest!=0x6000)||(dest>=UI_WORDS&&dest<0x2800));
#ifdef H40_MENU_FRONTEND
 if(menu_state.screen==MENU_TRACK_PREVIEW&&kind<=4&&dest<9600)invalid=0;
#endif
 if((!kind&&!count)||invalid)fail(4);
 if(U.jobs==JOB_LIMIT)submit();
 volatile u16 *q=D+JOBS+U.jobs*6;q[0]=kind;q[1]=dest;q[2]=count;q[3]=stride;q[4]=keep;q[5]=ink;U.jobs++;if(!(U.jobs&3))service();
}
#if !CAR_UI_BAKED
static u16 offset(u16 x,u16 y,u16 columns){return(y/8)*columns*16+(x/8)*16+(y&7)*2+((x&7)/4);}
static void vspan(u16 x,u16 y,u16 h){u16 mask=0xf000>>((x&3)*4);for(u16 row=y;row<y+h;){u16 n=8-(row&7);if(n>y+h-row)n=y+h-row;job(0,offset(x,row,40),n,2,~mask,(UI_BLUE*0x1111)&mask);row+=n;}}
static void label(const u8 *s,u16 length,u16 x,u16 y){
 (void)x;(void)y;submit();u32 a=(u32)s>>1;
 job(6,a,0x0800|(a>>16),length,(u32)s&1,(u16)((u32)ui_font>>1));submit();
}
#endif
static void make_ui(u16 car){
#ifdef H40_MENU_FRONTEND
 menu_make_ui(car);
#else
 car_drain();u16 manual=U.manual;U.car_map_valid=0;T[1]=2;T[17]=car;T[15]=manual;MARK(61);U.jobs=0;
#if CAR_UI_BAKED
 decode(baked_maps[car],D+0x7800,560);
 for(u16 i=0;i<560;i++){u16 id=D[0x7800+i],mask;const u16 *source=baked_atlas+baked_offsets[id];mask=*source++;u16 left=0,right=0;
  for(u16 j=0;j<16;j++){u16 *previous=j&1?&right:&left;if(mask&(0x8000>>j))*previous=*source++;D[i*16+j]=*previous;}service();}
#else
 if(U.common_valid){job(3,0,UI_WORDS,0x6000,0,0);submit();}
 else {job(4,0,UI_WORDS,1,0,0);submit();
 job(7,COMMON,UI_RECTANGLES,0,0,0); submit();job(3,0x6000,UI_WORDS,0,0,0);submit();U.common_valid=1;}
 MARK(70);label(car_data+car_text[car],car_text_size[car],88,12);
 const u8 *runs=car_data+car_graph[car];for(u16 x=0;x<39;x++){u16 n=*runs++;for(u16 i=0;i<n;i++){u16 y=*runs++,h=*runs++;vspan(28+x,13+y,h);}}submit();
#endif
 if(manual){job(7,0x8400,UI_MANUAL_RECTS,0,0,0);submit();}
 MARK(71);
 /* SSP plans/deduplicates the cache in scratch owned by the paused car. */
 job(5,0,0,0,0,0);submit();U.unique=D[0xf9e1];if(U.unique>256)fail(5);
 for(u16 i=0;i<560;i++){U.ui_names[i]=((U.ui_bank?UI_B:UI_A)+D[0x5400+i])|0x6000;if(!(i&15))service();}
 T[9]=U.unique;MARK(72);MARK(62);T[1]=3;
 for(u16 y=0;y<14;y++)for(u16 x=0;x<40;x++)MUSIC_SHADOW[(y+15)*64+x]=U.ui_names[y*40+x];
 U.clear_car=car!=U.shown&&U.shown!=65535;
 upload(D+0x4000,(U.ui_bank?UI_B:UI_A)*32,U.unique*32,MUSIC_SHADOW+15*64,0xe000+15*128,14*128);
 U.shown=car;U.shown_manual=manual;U.ui_bank^=1;U.batches++;T[2]=car;T[4]=U.batches;MARK(63);T[1]=1;
#endif
}
/* DOS showroom camera, original car0 coordinates, production SSP face/sort/raster. */
static s16 sine(u16 n){return ((const s16*)0x1c000UL)[n&1023];}
static s16 q14(s16 a,s16 b){return ((s32)a*b)>>14;}
static void command(u16 request){
 (void)STATUS;XST=request;u32 guard=0;
 while(!(STATUS&1)){service();if(++guard==2000000)fail(9);}if(XST!=request)fail(10);
}
static void actor_reset(void){D[0xf940]=D[0xf941]=65535;D[0xf942]=D[0xf943]=D[0xf94c]=0;}
static void native_finish(u16 request){
 actor_reset();
 static const u16 normal[13]={0x5650,32,224,0,96,4,24,288,128,48,256,41,768};
#ifdef H40_MENU_FRONTEND
 static const u16 opponent[13]={0x5650,32,208,0,96,4,22,264,128,44,320,43,704};
 const u16 *view=menu_state.screen==MENU_OPPONENT_CAR?opponent:normal;
#else
 const u16 *view=normal;
#endif
 for(u16 i=0;i<13;i++)D[0xf930+i]=view[i];D[0xf920]=0x2800;D[0xf922]=1;
 MARK(75);command(request);D[0xf922]=0;MARK(76);
}
static u16 car_cancelled(void){
#ifdef H40_MENU_FRONTEND
 if(U.paint!=U.shown_paint)return 1;
 /* Transmission has its own VBlank label update; it cannot invalidate pixels. */
 if(U.desired==U.shown&&!U.quit)return 0;
#else
 if(U.desired==U.shown&&U.manual==U.shown_manual&&!U.quit)return 0;
#endif
 U.jobs=0;T[1]=1;MARK(74);return 1;}
#ifdef H40_MENU_FRONTEND
/* The UI job list can borrow A000..BFFF while preparing a panel.
   After that list finishes, these buffers hold the selected mesh. */
enum { SHOWROOM_COLUMNS = 0xa000, SHOWROOM_FACES = 0xb000 };
#endif
static void vehicle(void){
 T[1]=4;MARK(64);U.jobs=0;U.draw_commands=0;actor_reset();
 const Mesh *mesh=car_mesh[U.shown];if(mesh->vertex_count>768||mesh->face_count>512)fail(6);
 u16 angle=U.angle;U.angle=(angle+8)&1023;s16 sn=sine(angle),cs=sine(angle+256);
 T[28]=angle;T[29]=0xe000;T[30]=car_extent[U.shown];T[31]=mesh->vertex_count;
 /* Original mat_multiply(local yaw, camera pitch), with each product's
    Q14 truncation. Camera polarAngle(-840,2880)=-46; translation=(0,-5,2999).
    DOS focal lengths are (221,164). Projecting is entirely on the SSP. */
 s16 matrix[9]={cs,0,sn,q14(-4563,sn),15736,q14(4563,cs),q14(15736,-sn),-4563,q14(15736,cs)};
 u32 source=(u32)mesh->vertices>>1;D[0xf800]=0;D[0xf801]=source;D[0xf802]=0x800|(source>>16);D[0xf803]=mesh->vertex_count;D[0xf804]=0xe000;
 for(u16 i=0;i<9;i++)D[0xf805+i]=matrix[i];D[0xf80e]=0;D[0xf80f]=-5;D[0xf810]=2999;
 D[0xf811]=mesh->svp_faces[-1];
 job(8,0,0,0,0,0);submit();MARK(77);if(car_cancelled())return;
 /* Standalone production face path. Commands use 0000..27FF, leaving the
    retained common UI at 6000..82FF intact. Projected vertices are E000. */
 u16 face_request=0x4000|(++U.sequence&4095);
#ifdef H40_MENU_FRONTEND
 u16 face_source=SHOWROOM_FACES,face_port=0x0818;
#else
 source=(u32)mesh->svp_faces>>1;
 u16 face_source=source,face_port=0x0800|(source>>16);
#endif
 u16 config[12]={face_request,face_source,face_port,mesh->face_count,0xe000,0,0xc000,0,0xd400,0xca00,0x2800,0};
 #ifdef H40_MENU_FRONTEND
 config[11]=U.paint<<1;
#endif
 for(u16 i=0;i<12;i++)D[0xf800+i]=config[i];command(face_request);if(D[0xf809])fail(13);
 u16 records=D[0xf803],fallbacks=D[0xf804];U.draw_commands=records;
 /* The fixed showroom domain is entirely supported by the gameplay face/line
    paths. Reject unsupported output rather than retaining an unused CPU path. */
 if(fallbacks)fail(14);
 MARK(78);if(car_cancelled())return;
 T[18]=records;T[19]=fallbacks;
 /* Bit 11 belongs to the shared horizon edge worker, never a showroom draw. */
 u16 draw_request=(++U.sequence&2047),sort_request=0x2000|(++U.sequence&4095);
 u16 sort[8]={sort_request,records,draw_request,0x2800,U.draw_commands,0,0,0};for(u16 i=0;i<8;i++)D[0xf800+i]=sort[i];MARK(79);command(sort_request);MARK(80);U.draw_commands=D[0xf804];if(car_cancelled())return;
 MARK(82);car_drain();
#ifdef H40_MENU_FRONTEND
 while(U.prep_state)service();
#endif
 if(car_cancelled())return;
 native_finish(draw_request);if(car_cancelled())return;
 u16 tilebase=U.car_bank?CAR_B:CAR_A,count=D[0xf921];if(!count||count>256)fail(11);T[21]=count;T[22]=U.draw_commands;T[23]=0;
 if(!U.car_map_valid){for(u16 i=0;i<768;i++){U.ui_names[i]=0;if(!(i&31))service();}U.car_map_valid=1;}
 const volatile u16 *source_names=D+0x5524;u16 *names=U.ui_names+8,checksum=0;
 for(u16 y=0;y<12;y++){
  for(u16 x=0;x<
#ifdef H40_MENU_FRONTEND
 (menu_state.screen==MENU_OPPONENT_CAR?22:24)
#else
 24
#endif
 ;x++){u16 id=(*source_names++&2047)-640;if(id>=count)fail(12);*names++=tilebase+id;checksum+=id;}
  u16 skip=40;
#ifdef H40_MENU_FRONTEND
 if(menu_state.screen==MENU_OPPONENT_CAR)skip=42;
#endif
 source_names+=skip;names+=skip;service();
 }
 T[23]=checksum;
 #ifdef H40_MENU_FRONTEND
 U.upload_car=U.shown;
#endif
 U.upload_tile=tilebase;U.upload_bytes=count*32;U.upload_offset=0;U.upload_angle=angle;U.car_bank^=1;
 MARK(81);__asm__ volatile("":::"memory");U.upload_state=FRAME_PIXELS;T[1]=1;
}
#ifndef H40_MENU_FRONTEND
static void setup(void){
 blank();CTRL=0x8114;CTRL=0x8004;CTRL=0x8a00;CTRL=0x8c81;CTRL=0x8230;CTRL=0x8407;CTRL=0x857c;CTRL=0x8700;CTRL=0x8b00;CTRL=0x8d3c;CTRL=0x9001;CTRL=0x8f02;CTRL=0x9100;CTRL=0x9200;
 L(0xc00004)=0x40000010;DATA=0;DATA=4;address(0xc000);for(u16 i=0;i<8192;i++){DATA=0;if(!(i&31))service();}
 L(0xc00004)=0xc0000000;for(u16 i=0;i<64;i++)DATA=ui_palette[i];
 decode(room_data,D,ROOM_WORDS);for(u16 i=0;i<2048;i++)MUSIC_SHADOW[i]=0;
 for(u16 y=0;y<15;y++)for(u16 x=0;x<40;x++)MUSIC_SHADOW[y*64+x]=D[ROOM_PATTERNS*16+y*40+x];
 upload(D,0,ROOM_PATTERNS*32,MUSIC_SHADOW,0xe000,15*128);
 blank();transfer(ui_cursor,CURSOR*32,128);sprites();CTRL=0x8154;
#if !CAR_UI_BAKED
 decode(common_data,D+COMMON,UI_COMMON_WORDS);
#endif
 decode(manual_data,D+0x8400,UI_MANUAL_WORDS);
}
void car_ui_menu(void){
 __asm__ volatile("move.w #0x2700,%%sr":::"memory","cc");for(u16 i=0;i<(sizeof(MusicMenu)+sizeof(CarUI))/2;i++)((u16*)&M)[i]=0;
 for(u16 i=0;i<32;i++)T[i]=0;T[0]=0xca12;T[2]=65535;U.desired=2;U.shown=65535;U.angle=128;M.region=(*(volatile u8*)0xa10001&0x40)?1:0;menu_active=1;U.focus=1;ui_input_reset(&U.input,320,224);mouse_init();L(0xff00c0)=0x4d555349;W(0xff00c4)=1;start(1,1);setup();U.ready=1;(void)CTRL;CTRL=0x8174;__asm__ volatile("move.w #0x2000,%%sr":::"memory","cc");
 for(;;){if(U.quit)break;if(U.shown!=U.desired||U.shown_manual!=U.manual)make_ui(U.desired);else vehicle();feed();sample();}
 car_drain();__asm__ volatile("move.w #0x2700,%%sr":::"memory","cc");U.ready=0;stop();CTRL=0x8104;original_audio_init(M.region?50:60);menu_track_index=3;menu_car_index=U.desired;menu_opponent_index=6;editor_custom_active=0;menu_active=0;W(0xff00c4)=2;T[1]=5;
}

#else
#include "h40_menu_frontend.h"
#endif

#ifdef H40_MENU_FRONTEND
const u16 car_ui_workspace_bytes=4608+sizeof(CarUI);
#else
const u16 car_ui_workspace_bytes=sizeof(MusicMenu)+sizeof(CarUI);
#endif

const u32 car_ui_names_address=(u32)U.ui_names;
