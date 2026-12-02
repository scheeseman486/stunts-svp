/* Shared static pages, cursor/buttons and the production showroom renderer. */
#include "h40_menu_assets.h"
#include "track_preview_assets.h"
#include "editor.h"
/* Main's map and warning art use disjoint cartridge RAM ranges. */
#define RACE_WARNING_RAM (D+0x8000)
#define RACE_WARNING_MAP (RACE_WARNING_RAM+RACE_WARNING_TILE_BYTES/2)
#define RACE_WARNING_CHOICE (RACE_WARNING_MAP+RACE_WARNING_ROWS*64)
#include "editor_font.h"
extern volatile u32 menu_irq_cursor;
extern volatile u16 menu_irq_remaining,menu_mouse_irq_due;
static void vdp_words(const u16 *,u16);
static void menu_transmission_publish(void);
static void tp_input(const MouseSample *,u16);
static u16 car_page(void){return menu_state.screen==MENU_PLAYER_CAR||menu_state.screen==MENU_OPPONENT_CAR;}
static u16 cursor_tile(void){return menu_state.screen==MENU_RESULTS?1:menu_state.screen==MENU_TRACK_PREVIEW?2016:CURSOR;}
static u16 selection_cursor(void){return car_page()||menu_state.screen==MENU_OPPONENT;}
static u16 cursor_name(void){return cursor_tile()|((selection_cursor()||menu_state.screen==MENU_TRACK_PREVIEW)?0xc000:0xe000);}
static u16 corner_tile(void){return menu_state.screen==MENU_RESULTS?5:menu_state.screen==MENU_TRACK_PREVIEW?2020:CORNER;}
static const u16 *bounds(void){return menu_state.screen==MENU_RESULTS?(menu_results_actions_shown()==2?result_trial_bounds:menu_results_actions_shown()?result_action_bounds:results_bounds):menu_state.screen==MENU_MAIN?main_bounds:menu_state.screen==MENU_OPPONENT?opponent_bounds:menu_state.screen==MENU_TRACK_PREVIEW?track_preview_bounds:car_bounds;}
static void save_car(void){if(menu_state.screen==MENU_OPPONENT_CAR){menu_state.opponent_car=U.desired;menu_state.opponent_manual=U.manual;menu_state.opponent_paint=U.paint;}else{menu_state.player_car=U.desired;menu_state.player_manual=U.manual;menu_state.player_paint=U.paint;}}
static void activate(void){
 if(menu_state.screen==MENU_RESULTS){
  u16 form=menu_results_actions_shown();
  if(!form){
   menu_state.result_actions=1;
   if(!menu_state.score_checked&&U.scores.place<RESULTS_RANK_NONE){
    U.scores.prompt=1;menu_state.score_view=1;
   }
   return;
  }
  u16 replay=form==2?0:1;
  if(U.focus<replay){menu_state.score_view^=1;return;}
  if(U.focus==replay){if(!replay_record_count())return;U.target=MENU_REPLAY;}
  else U.target=U.focus==replay+1?MENU_RACE:MENU_MAIN;
  U.quit=1;return;
 }
 if(menu_state.screen==MENU_MAIN&&!U.focus){U.race_requested=1;return;}
 if(menu_state.screen==MENU_MAIN){static const u16 pages[5]={MENU_RACE,MENU_PLAYER_CAR,MENU_OPPONENT,MENU_TRACK_PREVIEW,MENU_OPTIONS};U.target=pages[U.focus];}
 else if(menu_state.screen==MENU_OPPONENT){
  if(U.focus<2){menu_state.opponent=(menu_state.opponent+(U.focus?1:6))%7;U.opponent_desired=menu_state.opponent;}
  else if(U.focus==2){menu_state.opponent=0;U.opponent_desired=menu_state.opponent;}
  else if(U.focus==3){if(menu_state.opponent)U.target=MENU_OPPONENT_CAR;}
  else U.target=MENU_MAIN;
 }else if(car_page()){
  if(!U.focus){
   U.target=menu_state.screen==MENU_OPPONENT_CAR?MENU_OPPONENT:MENU_MAIN;
   /* Every DMA chunk is synchronous and writes the unpublished pattern
      bank. Leaving the page can retire it with the last frame intact. */
   U.upload_state=FRAME_FREE;
  }
  else if(U.focus==1)U.desired=(U.desired+1)%11;
  else if(U.focus==2)U.desired=(U.desired+10)%11;
  else if(U.focus==3)U.manual^=1;
  else U.paint=(U.paint+1)%7;
  save_car();
 }
 if(U.target!=menu_state.screen)U.quit=1;
}
/* Black loading tracks held buttons with the existing foreground reader.
   Visible pages use the early-active interrupt below, outside VBlank. */
static void menu_mouse_service(void){
 if(!U.ready||U.fade_active||!U.loading||!U.mouse_due||U.mouse_ready)return;
 u16 line=W(0xc00008)>>8;
 if(line<128||line>187)return;
 U.mouse_due=0;MouseSample packet;MARK(88);mouse_poll(&packet);U.mouse_pad_activated=U.loading?0:U.input.pressed&(PAD_A|PAD_START);MARK(89);
 U.mouse_packet=packet;__asm__ volatile("":::"memory");U.mouse_ready=1;
}
static void menu_input_dispatch(const MouseSample *mouse,u16 pad_activated){
 if(U.warning||U.warning_shown){
  if(U.warning&&U.warning_shown){
   u16 pressed=U.input.pressed,clicked=U.input.clicked;
   U.warning_hover=0;
   if(U.input.connected)for(u16 i=0;i<2;i++){
    const u16 *b=race_warning_bounds+4*i;
    if(U.input.x>=b[0]&&U.input.x<b[1]&&U.input.y>=b[2]&&U.input.y<b[3])U.warning_hover=i+1;
   }
   u16 clicked_footer=(clicked&MOUSE_LEFT)&&!pad_activated?U.warning_hover:0;
   if((pressed&PAD_B)||(clicked&(MOUSE_RIGHT|MOUSE_START))||clicked_footer==1){
    U.warning=0;focus(0);
   }else if((pressed&(PAD_A|PAD_START))||clicked_footer==2){
    U.target=MENU_RACE;U.quit=1;
   }
  }
 }else if(menu_state.screen==MENU_RESULTS&&U.scores.prompt){
  if(T[42]&&!U.scores.submit){
   u16 pressed=U.input.pressed;
   if(mouse->dx||mouse->dy||U.input.clicked){
    u16 caret=U.scores.caret;
    pressed|=editor_name_mouse(U.scores.name,&caret,U.input.x,U.input.y,U.input.clicked);
    U.scores.caret=caret;
   }
   u16 caret=U.scores.caret;
   U.scores.submit=editor_name_input(U.scores.name,&caret,pressed);
   U.scores.caret=caret;
  }
 }else if(menu_state.screen==MENU_RESULTS){
  /* Sample held gameplay controls during load, but do not let throttle or a
     mouse click change the form while its cache/maps are being prepared. */
  if(!U.loading){
  u16 count=menu_results_actions_shown()==2?3:menu_results_actions_shown()?4:1;const u16 *b=bounds();u16 hover=0;
  if(U.input.connected&&(mouse->dx||mouse->dy||(U.input.clicked&MOUSE_LEFT)))for(u16 i=0;i<count;i++)if(U.input.x>=b[i*4]&&U.input.x<b[i*4+1]&&U.input.y>=b[i*4+2]&&U.input.y<b[i*4+3]){focus(i);hover=1;}
  if(U.input.pressed&PAD_LEFT)focus((U.focus+count-1)%count);if(U.input.pressed&PAD_RIGHT)focus((U.focus+1)%count);
  if((U.input.pressed&(PAD_A|PAD_START))||(hover&&(U.input.clicked&MOUSE_LEFT)&&!pad_activated))activate();
  }
  if((U.input.pressed&PAD_B)||(U.input.clicked&(MOUSE_RIGHT|MOUSE_START))){U.quit=1;U.target=MENU_MAIN;}
 }else if(menu_state.screen==MENU_TRACK_PREVIEW){
  if(!U.loading)tp_input(mouse,pad_activated);
 }else if(!U.loading){const u16 *b=bounds();u16 hover=0;
  if(U.input.connected&&(mouse->dx||mouse->dy||(U.input.clicked&MOUSE_LEFT)))for(u16 i=0;i<5;i++)if(U.input.x>=b[i*4]&&U.input.x<b[i*4+1]&&U.input.y>=b[i*4+2]&&U.input.y<b[i*4+3]){focus(i);hover=1;}
  u16 pressed=U.input.pressed;
  if(menu_state.screen==MENU_MAIN){
   static const u16 left[5]={1,2,4,0,3},right[5]={3,0,1,4,2};
   if(pressed&PAD_LEFT)focus(left[U.focus]);if(pressed&PAD_RIGHT)focus(right[U.focus]);
  }else{u16 prev=car_page()?PAD_UP:PAD_LEFT,next=car_page()?PAD_DOWN:PAD_RIGHT;if(pressed&prev)focus((U.focus+4)%5);if(pressed&next)focus((U.focus+1)%5);}
  if((pressed&(PAD_A|PAD_START))||(hover&&(U.input.clicked&MOUSE_LEFT)&&!pad_activated)){U.events++;activate();}
  if((pressed&PAD_B)||(U.input.clicked&(MOUSE_RIGHT|MOUSE_START))){if(car_page()){save_car();U.upload_state=FRAME_FREE;}if(menu_state.screen!=MENU_MAIN){U.target=menu_state.screen==MENU_OPPONENT_CAR?MENU_OPPONENT:MENU_MAIN;U.quit=1;}}
 }
 menu_state.cursor_x=U.input.x;menu_state.cursor_y=U.input.y;
 T[3]=U.desired;T[7]=U.events;T[8]=U.focus;T[13]=U.polls;T[14]=U.manual;T[24]=U.input.x;T[25]=U.input.y;T[26]=U.input.connected;T[27]=U.input.buttons;T[32]=menu_state.screen;T[33]=U.loading;T[34]=menu_state.opponent;T[35]=U.paint;T[36]=U.opponent_shown;T[37]=U.prep_state;T[38]=U.panel_pending;
}
static void input_sample(void){
 MouseSample mouse={0,0,U.input.buttons,U.input.connected,0};
 if(U.mouse_ready){mouse=U.mouse_packet;U.mouse_ready=0;}
 U.mouse_due=1;ui_input_update(&U.input,pad_read(),&mouse);U.polls++;MARK(69);
 if(menu_state.screen==MENU_RESULTS&&T[42])
  U.input.pressed=editor_direction_repeat(U.input.pad,U.input.pressed,M.region?50:60,&U.scores.held,&U.scores.repeat,1);
 if(++U.blink_count>=(M.region?15:18)){U.blink_count=0;U.blink_phase^=1;}
 U.mouse_pad_activated=U.loading?0:U.input.pressed&(PAD_A|PAD_START);
 menu_input_dispatch(&mouse,0);
}
/* The cursor occupies only rows 8..215 (ten visible pattern rows). Its
   early-active SAT write must finish before the VDP parses sprite row 8. */
static void menu_selector_top(void){
 if((W(0xc00008)>>8)>40||T[42]||U.warning_shown||(menu_state.screen==MENU_TRACK_PREVIEW&&U.tp.popup))return;
 const u16 *b=bounds()+U.focus*4;static const u16 flags[4]={0,0x800,0x1000,0x1800};
 if(T[16]!=U.focus){for(u16 i=0;i<4;i++){u16 *r=U.sat+(i+1)*4;r[0]=128+(i&2?b[3]-7:b[2]);r[1]=i<3?i+2:(U.tail?5:0);r[2]=corner_tile()|flags[i]|0xe000;r[3]=128+(i&1?b[1]-7:b[0]);}address(0xf808);vdp_words(U.sat+4,16);T[16]=U.focus;MARK(73);}
 u16 ink=U.blink_phase?8:4;if(U.corner_loaded!=ink){address(corner_tile()*32);vdp_words(ink==4?ui_corner:ui_corner_alt,16);U.corner_loaded=ink;}
}
void menu_mouse_top(void){
 if(!U.ready||U.loading||U.fade_active)return;
 U.mouse_due=0;MouseSample mouse;MARK(88);menu_mouse_poll_cursor(&mouse,&U.input,U.sat,0x78000003UL);
 ui_input_cursor_update(&U.input,&mouse);
 menu_input_dispatch(&mouse,U.mouse_pad_activated);
 if(T[42]&&(W(0xc00008)>>8)<96&&!(CTRL&8))menu_sprites();
 else menu_selector_top();
 if((W(0xc00008)>>8)<40)menu_transmission_publish();MARK(91);
}
static void menu_sprites(void){
 if(U.loading)return;
 u16 px=U.input.connected?U.input.x+128:0,py=U.input.connected?U.input.y+128:0;
 if(T[42]){
  enum { RESULT_PROMPT_TILE=7 };
  u16 valid=U.scores.prompt_valid;
  u16 hover=U.input.connected?ui_prompt_at(U.result_prompt_buttons+valid,valid?2:1,U.input.x,U.input.y):0;
  u16 choice=valid&&hover==PAD_B;
  u16 tag=0x1000|(valid<<8)|hover;
  u16 changed=T[16]!=tag,count=0;
  if(changed&&hover){
   const UiPrompt *button=U.result_prompt_buttons+valid+choice;
   const UiPrompt *save=U.result_prompt_buttons+1;
   u16 tile=RESULT_PROMPT_TILE;
   if(button->label==UI_PROMPT_CANCEL)tile+=(save->end-save->x+7)/8;
   count=ui_prompt_sprites(U.sat+4,button,tile,0x6000);
  }
  T[16]=tag;
  u16 size_link=0x500|(hover!=0);
  if(changed||U.sat[1]!=size_link||U.sat[0]!=py||U.sat[3]!=px){
   U.sat[0]=py;U.sat[1]=size_link;U.sat[2]=cursor_name();U.sat[3]=px;
   transfer(U.sat,0xf800,8+count*8);
  }
  return;
 }
 if(U.warning_shown||(menu_state.screen==MENU_TRACK_PREVIEW&&U.tp.popup)){
  u16 size_link=0x500|(U.warning_shown&&U.tail?5:0);
  if(U.sat[1]!=size_link||U.sat[0]!=py||U.sat[3]!=px){
   U.sat[0]=py;U.sat[1]=size_link;U.sat[2]=cursor_name();U.sat[3]=px;
   transfer(U.sat,0xf800,8);T[16]=65535;
  }
  return;
 }
 const u16 *b=bounds()+U.focus*4;static const u16 flags[4]={0,0x800,0x1000,0x1800};
 if(T[16]!=U.focus||U.sat[0]!=py||U.sat[3]!=px){for(u16 i=0;i<4;i++){u16 *s=U.sat+(i+1)*4;s[0]=128+(i&2?b[3]-7:b[2]);s[1]=i<3?i+2:(U.tail?5:0);s[2]=corner_tile()|flags[i]|0xe000;s[3]=128+(i&1?b[1]-7:b[0]);}U.sat[0]=py;U.sat[1]=0x501;U.sat[2]=cursor_name();U.sat[3]=px;transfer(U.sat,0xf800,40);T[16]=U.focus;MARK(73);}
 u16 slot=U.blink_phase?8:4;if(U.corner_loaded!=slot){transfer(slot==4?ui_corner:ui_corner_alt,corner_tile()*32,32);U.corner_loaded=slot;}
}
static void menu_palette_vblank(void){
 if(U.loading)return;
 menu_mouse_irq_due=1;CTRL=0x8a00;CTRL=0x8014;
 if(menu_state.screen!=MENU_OPPONENT_CAR){menu_irq_remaining=0;return;}
 /* Fixed IRQ records belong to scene preparation. Only portrait slots 4..15
    need restoring each refresh; the cursor's slots 0..3 never change. */
 L(0xc00004)=0xc0680000UL;
 const u32 *source=(const u32*)(U.portrait_palette+4);volatile u32 *port=(volatile u32*)0xc00000UL;
 __asm__ volatile("move.l (%0)+,(%1)\n move.l (%0)+,(%1)\n move.l (%0)+,(%1)\n move.l (%0)+,(%1)\n move.l (%0)+,(%1)\n move.l (%0)+,(%1)":"+a"(source):"a"(port):"memory");
 menu_irq_cursor=(u32)U.irq_records;menu_irq_remaining=3;
}
/* Bulk transfers and map-bank publication belong to VBlank. The early-active
   path owns only the cursor, selector and label ahead of their fetch deadlines.
   Foreground preparation touches cartridge RAM and inactive resources. */
static void black(void){car_drain();while(U.prep_state)service();while(!(CTRL&8))service();U.loading=1;CTRL=0x8134;CTRL=0x8004;menu_irq_remaining=menu_mouse_irq_due=0;T[33]=1;U.tail=0;U.corner_loaded=0;U.car_map_valid=0;}
static void black_dma(const volatile u16 *source,u16 dest,u16 bytes){while(bytes){u16 n=bytes>1024?1024:bytes;transfer(source,dest,n);source+=n/2;dest+=n;bytes-=n;service();}}
static void video_setup(u16 scroll,u16 sh){
 CTRL=0x8134;CTRL=0x8004;CTRL=0x8a00;CTRL=0x8c81|(sh?8:0);CTRL=0x8230;CTRL=0x8407;CTRL=0x857c;CTRL=0x8700;CTRL=0x8b00;CTRL=0x8d3c;CTRL=0x9001;CTRL=0x8f02;CTRL=0x9100;CTRL=0x9200;
 L(0xc00004)=0x40000010;DATA=scroll;DATA=scroll;
 address(0xf000);DATA=0;DATA=0;address(0xf800);DATA=0;DATA=0;DATA=0;DATA=0;
}
static void chrome(void){black_dma(selection_cursor()?ui_selection_cursor:ui_main_cursor,CURSOR*32,128);black_dma(ui_corner,CORNER*32,32);U.corner_loaded=4;T[16]=65535;}
static void sat_tail(void){for(u16 i=0;i<U.tail;i++)U.static_sat[i*4+1]=(U.static_sat[i*4+1]&0xff00)|(i+1<U.tail?i+6:0);if(U.tail)black_dma(U.static_sat,0xf828,U.tail*8);}
#include "h40_menu_fade.h"

static void fade_cursor_poll(void){
 MouseSample mouse;mouse_poll(&mouse);ui_input_update(&U.input,pad_read(),&mouse);
 if(U.input.y<8)U.input.y=8;
 if(U.input.y>206)U.input.y=206;
 U.input.pressed=U.input.clicked=U.input.released=U.input.double_click=U.input.click_valid=0;
 menu_state.cursor_x=U.input.x;menu_state.cursor_y=U.input.y;
 T[24]=U.input.x;T[25]=U.input.y;T[26]=U.input.connected;T[27]=U.input.buttons;
 U.music_sample_due=1;
}
static void fade_cursor_draw(u16 only){
 address(0xf800);
 DATA=U.input.connected?U.input.y+128:0;
 DATA=only?0x500:U.sat[1];
 DATA=cursor_name();
 DATA=U.input.connected?U.input.x+128:1;
}
static void fade_showroom_raster(u16 darkness){
 U.fade_active=FRONTEND_FADE_ACTIVE;
 menu_mouse_irq_due=0;
 L(0xc00004)=0xc0680000UL;
 for(u16 i=4;i<16;i++)DATA=menu_fade_color(U.portrait_palette[i],darkness);
 for(u16 j=0;j<3;j++){
  u16 *record=U.irq_records+j*14;
  for(u16 i=0;i<4;i++)record[3+i]=menu_fade_color(ui_palette[52+j*4+i],darkness);
 }
 menu_irq_cursor=(u32)U.irq_records;menu_irq_remaining=3;
 CTRL=0x8a03;CTRL=0x8014;
}
static void fade_music(u16 elapsed,u16 total){
 u16 level=menu_fade_attenuation[(u32)elapsed*127/total];
 u16 before=acquire();
 MB[24]=level;
 release(before);
}
static void fade_prepare_highlights(u16 darkness){
 const u16 *src=menu_state.screen==MENU_MAIN?main_fade_effects:opponent_fade_effects;
 u16 words=src[1]-src[0];
 src+=src[darkness];
 u16 *dst=MUSIC_SHADOW;
 /* All stages have the same run headers and extent. Copy the contiguous
    block early so no cartridge guard reads are needed in the fade blank. */
 while(words>=16){
  __asm__ volatile(".rept 8\n move.l (%0)+,(%1)+\n .endr"
                   : "+a"(src),"+a"(dst) :: "memory","cc");
  words-=16;
 }
 while(words--)*dst++=*src++;
}
static void fade_highlights(u16 darkness){
 const u16 *patch=MUSIC_SHADOW;
 if(darkness){
  /* Source index 56 is unused by the background. It supplies a neutral
     output below the hardware highlight floor for the baked mask only. */
  L(0xc00004)=0xc0700000UL;
  DATA=(5-darkness)*0x222;
 }
 u16 runs=*patch++;
 while(runs--){
  u16 dest=*patch++,bytes=*patch++;
  transfer(patch,dest,bytes);
  patch+=bytes/2;
 }
}
static void fade_frontend(u16 direction,u16 scale,void (*raster)(u16)){
 if(direction==MENU_FADE_OUT&&menu_state.screen==MENU_OPPONENT_CAR){
  /* Keep the portrait/UI split running until the first faded raster takes over. */
  U.fade_active=FRONTEND_FADE_SHOWROOM_PREP;
 }else{
  U.fade_active=FRONTEND_FADE_ACTIVE;
  menu_mouse_irq_due=menu_irq_remaining=0;
  CTRL=0x8004;
 }
 u16 effects=menu_state.screen==MENU_MAIN||
             (menu_state.screen==MENU_OPPONENT&&U.opponent_shown<7);
 u16 results=menu_state.screen==MENU_RESULTS,selection=selection_cursor(),track=menu_state.screen==MENU_TRACK_PREVIEW;
 MenuFade fade={service,fade_cursor_poll,fade_cursor_draw,raster,
                scale==MENU_FADE_RACE?fade_music:0,
                results?RESULTS_CURSOR_WHITE:selection?46:track?34:MAIN_CURSOR_WHITE,
                results?RESULTS_CURSOR_BLUE:selection?47:track?35:MAIN_CURSOR_BLUE,0x8174,
                effects?fade_highlights:0,effects?fade_prepare_highlights:0,0};
 menu_fade_run(&fade,direction,scale);
 U.mouse_due=U.mouse_ready=0;
 if(direction==MENU_FADE_OUT){
  /* The render jobs have returned. Retire any unpublished DMA and keep
     input gated while the next owner takes over the black screen. */
  U.upload_state=U.prep_state=U.panel_pending=0;
  T[37]=T[38]=0;
  U.loading=T[33]=1;
 }
 U.fade_active=0;
 menu_state.fade_pending=direction==MENU_FADE_OUT;
}
static void fade_page(u16 direction,u16 scale){
 fade_frontend(direction,scale,menu_state.screen==MENU_OPPONENT_CAR?fade_showroom_raster:0);
}
void menu_results_fade(u16 direction,void (*raster)(u16)){
 fade_frontend(direction,MENU_FADE_NORMAL,raster);
 if(direction==MENU_FADE_IN)T[33]=0;
}
static void reveal(const volatile u16 *palette){
 blank();
 u16 sr;
 /* Keep palette, sprite table, and display enable in one VBlank transaction. */
 __asm__ volatile("move.w %%sr,%0\n move.w #0x2700,%%sr":"=d"(sr)::"memory","cc");
 if(palette){
  L(0xc00004)=0xc0000000UL;
  for(u16 i=0;i<64;i++)DATA=palette[i];
 }
 U.loading=0;menu_palette_vblank();menu_sprites();
 if(menu_state.fade_pending)U.fade_active=FRONTEND_FADE_ACTIVE;
 else CTRL=0x8174;
 T[33]=menu_state.fade_pending;T[1]=1;menu_state.generation++;
 __asm__ volatile("move.w %0,%%sr"::"d"(sr):"memory","cc");
 if(menu_state.fade_pending){fade_page(MENU_FADE_IN,MENU_FADE_NORMAL);T[33]=0;}
}
/* Both VDP plane bases require 8 KiB alignment. Keep A at C000; only B
   flips E000/A000. A's small portrait window is committed in VBlank. */
static u16 opponent_a(u16 bank){(void)bank;return 0xc000;}
static u16 opponent_b(u16 bank){return bank?0xa000:0xe000;}
typedef void (*MenuDecoder)(const u16 *,volatile u16 *,u16,u16);
typedef void (*MenuUpload)(const volatile u16 *,u16,u16);
static volatile u16 *opponent_page_data(u16 ident,MenuDecoder read){
 const MenuAsset *asset=opponent_assets+ident;
 volatile u16 *page=D+OP_DATA_WORD;
 read(asset->data,page,asset->words,OP_HISTORY_WORDS);
 return page;
}
static const volatile u16 *opponent_page_maps(const volatile u16 *page){
 return page+68+page[0]*16;
}
static void opponent_common_upload(MenuUpload upload){
 u16 low=D[0],high=D[1];
 const volatile u16 *patterns=D+4+D[2]*4;
 upload(patterns,0,low*32);
 upload(patterns+low*16,1414U*32,high*32);
}
static void opponent_page_upload(const volatile u16 *page,u16 bank,MenuUpload upload){
 upload(page+68,(OP_COMMON_TILES+bank*OP_BANK_STRIDE)*32,page[0]*32);
}
static void vdp_words(const u16 *source,u16 words){
 volatile u16 *port=(volatile u16*)0xc00000UL;u16 count=words-1;
 __asm__ volatile("1: move.w (%0)+,(%1)\n dbra %2,1b":"+a"(source),"+a"(port),"+d"(count)::"memory","cc");
}
static void transmission_rows(u16 bank,u16 manual){
 const u16 *source=U.transmission+manual*36;
 for(u16 row=0;row<3;row++){address((bank?0xab38:0xeb38)+row*128);vdp_words(source,12);source+=12;}
 U.panel_manual[bank]=manual;
}
static void menu_transmission_publish(void){
 if(U.loading||!car_page()||U.panel_active==65535||blank_line()>246)return;
 if(U.panel_pending&&!U.prep_state&&U.panel_manual[U.panel_pending-1]!=U.manual)transmission_rows(U.panel_pending-1,U.manual);
 if(T[39]==U.manual||blank_line()>246)return;
 transmission_rows(U.panel_active,U.manual);
 U.shown_manual=U.manual;T[15]=T[39]=U.manual;menu_state.generation++;
}
static void panel_commit(void){
 u16 bank=U.panel_pending-1;U.shown_manual=U.panel_manual[bank];CTRL=bank?0x8405:0x8407;U.panel_active=bank;U.panel_pending=0;
 T[2]=U.panel_car[bank];T[39]=U.panel_manual[bank];menu_state.generation++;
}
static u16 menu_car_ready(void){return !U.panel_pending||U.panel_manual[U.panel_pending-1]==U.manual;}
static void menu_car_commit(void){if(U.panel_pending&&U.panel_car[U.panel_pending-1]==U.upload_car)panel_commit();}
static void opponent_commit(void){
 u16 bank=U.prep_bank;
 /* The first full map is already uploaded. Reveal publishes its entire
    palette with interrupts masked. Active swaps patch the existing map. */
 if(!U.loading){
  L(0xc00004)=0xc0000000UL;
  vdp_words(U.opponent_palette[bank],32);
  const u16 *source=U.opponent_map[bank];
  for(u16 i=0;i<OP_A_SPANS;i++){const u16 *span=opponent_a_spans+i*3;address(0xc000+span[0]*128+span[1]*2);vdp_words(source,span[2]);source+=span[2];}
  CTRL=0x8400|(opponent_b(bank)>>13);
 }
 U.opponent_active=bank;U.opponent_shown=U.prep_id;T[36]=U.opponent_shown;menu_state.generation++;
}
static void prep_finished(void){
 if(U.prep_kind==2){if(U.opponent_desired==U.prep_id&&!U.quit)opponent_commit();}
 else if(U.prep_kind==1&&U.panel_pending&&U.desired==T[2]&&U.desired==U.panel_car[U.prep_bank]&&U.manual==U.panel_manual[U.prep_bank])panel_commit();
 U.prep_state=0;T[37]=0;
}
static void menu_upload_vblank(void){
 if(!U.prep_state||U.loading)return;
 if(U.prep_state==2){if(blank_line()<=244)prep_finished();return;}
 u16 line=blank_line();if(line>246)return;
 /* Car panels contain at most a pattern run plus one shadow-map strip,
    or three cached label rows. PAL can finish this bounded 3 KiB batch
    beyond the NTSC cutoff; admission still stops at counter 246. */
 u16 pal_car=M.region&&U.prep_kind==1;
 u16 budget=pal_car?3072:line<=232?3072:line<=240?2048:1024;
 while(U.prep_index<U.prep_count&&budget>256&&blank_line()<=246){
  MenuTransfer *part=U.prep+U.prep_index;u16 n=part->bytes-U.prep_offset;if(n>budget-128)n=(budget-128)&~1;
  transfer(part->source+U.prep_offset/2,part->dest+U.prep_offset,n);U.prep_offset+=n;budget-=n+128;
  if(U.prep_offset==part->bytes){U.prep_index++;U.prep_offset=0;}
 }
 if(U.prep_index==U.prep_count){U.prep_state=2;if(pal_car||blank_line()<=244)prep_finished();}
}
static void prep_begin(u16 kind,u16 bank,u16 id){
 if(U.prep_state)fail(18);U.prep_count=U.prep_index=U.prep_offset=0;U.prep_kind=kind;U.prep_bank=bank;U.prep_id=id;
}
static void prep_add(const volatile u16 *source,u16 dest,u16 bytes){
 if(!bytes)return;if(U.prep_count==66)fail(19);MenuTransfer *part=U.prep+U.prep_count++;part->source=source;part->dest=dest;part->bytes=bytes;
}
static void prep_submit(void){
 if(U.loading){for(u16 i=0;i<U.prep_count;i++)black_dma(U.prep[i].source,U.prep[i].dest,U.prep[i].bytes);if(U.prep_kind==2)opponent_commit();return;}
 __asm__ volatile("":::"memory");U.prep_state=U.prep_count?1:2;if(U.prep_kind!=1)while(U.prep_state)service();
}
static void opponent_page(u16 initial){
 u16 ident=U.opponent_desired,bank=initial?0:1-U.opponent_active;
 if(!initial&&U.opponent_shown==ident)return;
 prep_begin(2,bank,ident);
 if(U.opponent_cached[bank]==ident){prep_submit();return;}
 volatile u16 *page=opponent_page_data(ident,decode_with_history);
 u16 map=opponent_page_maps(page)-D;
 for(u16 i=0;i<32;i++)U.opponent_palette[bank][i]=page[4+i];
 opponent_page_upload(page,bank,prep_add);
 u16 shadow=0x7000+bank*0x1000;
 /* On entry bank zero already has the authored tile numbers. There
    is no previous map to compare and both planes are uploaded in full. */
 if(initial)job(10,shadow,4096,map,0,0);
 else job(11,map,OP_COMMON_TILES,shadow,0,bank*OP_BANK_STRIDE);
 submit();
 u16 at=0;for(u16 i=0;i<OP_A_SPANS;i++){const u16 *span=opponent_a_spans+i*3;for(u16 x=0;x<span[2];x++)U.opponent_map[bank][at++]=D[shadow+span[0]*64+span[1]+x];}
 if(initial)prep_add(D+shadow,opponent_a(bank),4096);
 if(U.opponent_cached[bank]==65535){prep_add(D+shadow+2048,opponent_b(bank),4096);}
 else{
  u16 runs=D[0xf9e2];if(runs>64)fail(20);
  for(u16 i=0;i<runs;i++){u16 index=D[i*2];if(index<2048)continue;u16 count=D[i*2+1],dest=index<2048?opponent_a(bank)+index*2:opponent_b(bank)+(index-2048)*2;prep_add(D+shadow+index,dest,count*2);}
 }
 U.opponent_cached[bank]=ident;prep_submit();T[1]=1;
}
static void menu_warning_vblank(void){
 if(U.loading||menu_state.screen!=MENU_MAIN||blank_line()>242)return;
 if(U.warning==U.warning_shown){
  if(U.warning_shown&&U.warning_hover!=U.warning_focus_shown){
   u16 stride=U.warning_hover?RACE_WARNING_COLUMNS:64;
   const volatile u16 *names=U.warning_hover?RACE_WARNING_CHOICE+(U.warning_hover-1)*RACE_WARNING_COLUMNS*RACE_WARNING_CHOICE_ROWS:
       RACE_WARNING_MAP+RACE_WARNING_CHOICE_ROW*64+RACE_WARNING_COLUMN;
   u16 dest=0xc000+(RACE_WARNING_ROW+RACE_WARNING_CHOICE_ROW)*128+RACE_WARNING_COLUMN*2;
   for(u16 row=0;row<RACE_WARNING_CHOICE_ROWS;row++){
    transfer(names,dest,RACE_WARNING_COLUMNS*2);
    names+=stride;dest+=128;
   }
   U.warning_focus_shown=U.warning_hover;
  }
  return;
 }
 u16 offset=RACE_WARNING_ROW*64;
 const volatile u16 *map=U.warning?RACE_WARNING_MAP:D+U.main_map_word+offset;
 transfer(map,0xc000+offset*2,RACE_WARNING_ROWS*128);
 if(U.warning){
  U.tail=RACE_WARNING_TAIL_COUNT;
#if RACE_WARNING_TAIL_COUNT
  transfer(race_warning_sat,0xf828,RACE_WARNING_TAIL_COUNT*8);
#endif
 }else{
  U.tail=U.main_tail;
  if(U.tail)transfer(U.static_sat,0xf828,U.tail*8);
 }
 U.warning_focus_shown=0;U.warning_shown=U.warning;T[43]=U.warning_shown;T[16]=65535;
}
static void main_race_request(void){
 U.race_requested=0;
 u16 source=editor_race_track_source();
 if(source!=RACE_TRACK_UNSAVED){
  if(source==RACE_TRACK_STOCK)editor_custom_active=0;
  U.target=MENU_RACE;U.quit=1;return;
 }
 focus(0);U.warning_hover=0;
 __asm__ volatile("":::"memory");U.warning=1;
}
static void static_page(void){
 if(menu_state.screen==MENU_OPPONENT){
  decode(opponent_common.data,D,opponent_common.words);
  /* The history is written after the common artwork while VDP DMA reads
     the artwork bank. The page decoder is started only after it completes. */
  u16 history=decode_begin(opponent_history.data,D+opponent_common.words,opponent_history.words,0);
  u16 ns=D[2];video_setup(0,D[3]);
  for(u16 i=0;i<ns*4;i++)U.static_sat[i]=D[4+i];U.tail=ns;
  opponent_common_upload(black_dma);sat_tail();
  decode_finish(history);
  U.opponent_desired=menu_state.opponent;U.opponent_shown=65535;U.opponent_cached[0]=U.opponent_cached[1]=65535;opponent_page(1);chrome();reveal(D+OP_DATA_WORD+4);return;
 }
 decode(main_asset.data,D,main_asset.words);
 /* Only a Main visit carrying a custom course can show the warning.
    Stage the art while uploading the page's independent tile banks. */
 u16 warning=editor_custom_active?decode_begin(RACE_WARNING_ART,RACE_WARNING_RAM,RACE_WARNING_ART_WORDS,0):0;
 u16 n=D[0],ns=D[1],scroll=D[2],sh=D[3];video_setup(scroll,sh);
 for(u16 i=0;i<ns*4;i++)U.static_sat[i]=D[68+i];U.tail=ns;u16 pos=68+ns*4;
 black_dma(D+pos,0,n*32);pos+=n*16;U.main_map_word=pos;U.main_tail=ns;
 black_dma(D+pos,0xc000,4096);black_dma(D+pos+2048,0xe000,4096);
 if(warning){
  decode_finish(warning);
  black_dma(RACE_WARNING_RAM,RACE_WARNING_TILE_BASE*32,RACE_WARNING_TILE_BYTES);
 }
 sat_tail();chrome();reveal(D+4);
}
static void portrait(void){
 for(u16 j=0;j<3;j++){u16 *r=U.irq_records+j*14;r[0]=r[7]=(104+j*4)<<8;r[1]=0xc000|((52+j*4)*2);r[2]=0;for(u16 i=0;i<4;i++)r[3+i]=ui_palette[52+j*4+i];}
 const MenuAsset *asset=portrait_assets+menu_state.opponent-1;decode(asset->data,D,asset->words);for(u16 i=0;i<16;i++)U.portrait_palette[i]=D[i];black_dma(D+16,1413U*32,3520);decode(curtain_asset.data,D,curtain_asset.words);black_dma(D,(1413U+110)*32,320);
 for(u16 i=0;i<36;i++)U.static_sat[i]=portrait_sat[i];for(u16 i=0;i<40;i++)U.static_sat[36+i]=curtain_sat[i];U.tail=19;sat_tail();
}
/* A published panel keeps its last complete car frame while a new
   selection is prepared. Only the unpublished pattern bank is reusable. */
static void discard_obsolete_car_frame(u16 car){
 if(!U.upload_state||U.upload_car==car)return;
 u16 sr;
 __asm__ volatile("move.w %%sr,%0\n move.w #0x2700,%%sr":"=d"(sr)::"memory","cc");
 if(U.upload_state&&U.upload_car!=car){
  U.upload_state=FRAME_FREE;
  U.car_bank^=1;
 }
 __asm__ volatile("move.w %0,%%sr"::"d"(sr):"memory","cc");
}
static void menu_make_ui(u16 car){
 while(U.prep_state)service();
 if(U.panel_pending)car_drain();else discard_obsolete_car_frame(car);
 u16 manual=U.manual,bank=U.panel_active==65535?0:1-U.panel_active;T[1]=2;T[17]=car;T[15]=manual;MARK(61);U.car_map_valid=0;
 U.shown=car;U.shown_manual=manual;prep_begin(1,bank,car);
 if(U.panel_car[bank]!=car){
  U.jobs=0;
  if(!U.common_valid)fail(22);job(3,0,UI_WORDS,0x6000,0,0);submit();
  label(car_data+car_text[car],car_text_size[car],88,12);
  const u8 *runs=car_data+car_graph[car];for(u16 x=0;x<39;x++){u16 n=*runs++;for(u16 i=0;i<n;i++){u16 y=*runs++,h=*runs++;vspan(28+x,13+y,h);}}submit();
  car_drain();job(5,0,0,0,0,1);submit();U.unique=D[0xf9e1];if(U.unique>CAR_UI_DYNAMIC_STRIDE)fail(5);
  for(u16 y=0;y<14;y++){for(u16 x=0;x<40;x++){u16 id=D[0x5400+y*40+x];MUSIC_SHADOW[(y+15)*64+x]=id&0x8000?(CAR_UI_DYNAMIC_BASE+bank*CAR_UI_DYNAMIC_STRIDE+(id&32767))|0x6000:id;}service();}
  /* The prepared bits and their panel tag must describe the same request.
     A transmission change during prep is patched by the VBlank publisher. */
  for(u16 row=0;row<3;row++)for(u16 x=0;x<12;x++)MUSIC_SHADOW[(22+row)*64+28+x]=U.transmission[manual*36+row*12+x];
  prep_add(D+0x4000,(CAR_UI_DYNAMIC_BASE+bank*CAR_UI_DYNAMIC_STRIDE)*32,U.unique*32);
  /* The inactive bank also accepts unchanged names and hidden columns.
     One prepared strip avoids thirteen DMA setups; label names above are
     already included. Keep the DRAM pattern pool owned until it drains. */
  prep_add(MUSIC_SHADOW+15*64,(bank?0xa000:0xe000)+0x780,1792);
 }else for(u16 row=0;row<3;row++)prep_add(U.transmission+manual*36+row*12,(bank?0xab38:0xeb38)+row*128,24);
 U.panel_car[bank]=car;U.panel_manual[bank]=manual;U.panel_pending=bank+1;
 const Mesh *mesh=car_mesh[car];
 /* The SSP restores faces while the VDP uploads disjoint panel banks. */
 decode_job(mesh->svp_faces,D+SHOWROOM_COLUMNS,mesh->face_count*8,0);
 job(13,SHOWROOM_FACES,mesh->face_count,SHOWROOM_COLUMNS,0,0);
 u16 request=submit_begin();prep_submit();decode_finish(request);U.batches++;T[4]=U.batches;MARK(63);T[1]=1;
}
static void initial_car_commit(void){
 if(!U.upload_state)fail(21);black_dma(D+0x2800,U.upload_tile*32,U.upload_bytes);black_dma(U.ui_names,CAR_MAP_BASE+CAR_MAP_ROW*128,1536);
 T[12]=U.upload_angle;U.vehicles++;T[5]=U.vehicles;menu_car_commit();MARK(65);U.upload_state=FRAME_FREE;
}
static void car_setup(void){
 video_setup(0,0);L(0xc00004)=0x40000010;DATA=0;DATA=4;L(0xc00004)=0xc0000000;for(u16 i=0;i<64;i++)DATA=ui_palette[i];
 L(0xc00004)=0xc05c0000UL;DATA=ui_palette[50];DATA=ui_palette[51];
 for(u16 i=0;i<2048;i++)MUSIC_SHADOW[i]=0;black_dma(MUSIC_SHADOW,CAR_MAP_BASE,4096);
 u16 op=menu_state.screen==MENU_OPPONENT_CAR,n=op?OPROOM_PATTERNS:ROOM_PATTERNS;decode(room_data,D,ROOM_WORDS);
 if(op){decode(oproom_data,D+0x7800,OPROOM_WORDS);for(u16 i=600;i;i--)D[n*16+i-1]=D[ROOM_PATTERNS*16+i-1];for(u16 i=0;i<160;i++)D[ROOM_PATTERNS*16+i]=D[0x7800+i];for(u16 i=0;i<10;i++)D[n*16+D[0x78a0+i*2]]=D[0x78a1+i*2];}
 for(u16 y=0;y<15;y++)for(u16 x=0;x<40;x++)MUSIC_SHADOW[y*64+x]=D[n*16+y*40+x];black_dma(D,0,n*32);black_dma(MUSIC_SHADOW,0xe000,4096);black_dma(MUSIC_SHADOW,0xa000,4096);chrome();if(op)portrait();
 decode(transmission_asset.data,D,transmission_asset.words);black_dma(D,357U*32,transmission_asset.words*2);for(u16 i=0;i<72;i++)U.transmission[i]=transmission_names[i];
 decode(common_data,D+0x6000,UI_COMMON_WORDS);U.common_valid=1;
 decode(car_static_config.data,D,car_static_config.words);job(10,0x8600,560,CAR_UI_STATIC_TILES,0,0);submit();
 for(u16 i=0;i<CAR_UI_STATIC_TILES;i++)job(10,0x4000+i*16,16,0x6000+D[i]*16,0,0);submit();black_dma(D+0x4000,384*32,CAR_UI_STATIC_TILES*32);
 for(u16 y=0;y<14;y++)for(u16 x=0;x<40;x++){u16 name=D[0x8600+y*40+x];MUSIC_SHADOW[(y+15)*64+x]=name==65535?0:name;}
 black_dma(MUSIC_SHADOW+15*64,0xe780,1792);black_dma(MUSIC_SHADOW+15*64,0xa780,1792);U.shown=65535;T[2]=65535;U.panel_active=65535;U.panel_pending=0;
 U.panel_car[0]=U.panel_car[1]=U.panel_manual[0]=U.panel_manual[1]=65535;U.shown_paint=U.paint;make_ui(U.desired);vehicle();initial_car_commit();reveal(0);
}
/* Called only after the outgoing owner has completed its SSP request and
   drained DMA. Reset the shared protocol records, not persistent art caches.
   The incoming renderer/editor initializes its own arenas before use. */
static void svp_context(u16 owner){
 for(u16 i=0;i<8;i++)D[0xf900+i]=0;
 D[0xf910]=0;
 for(u16 i=0;i<30;i++)D[0xf920+i]=0;
 for(u16 i=0;i<32;i++)D[0xf9e0+i]=0;
 actor_reset();(void)owner;
 U.sequence=U.jobs=U.upload_state=U.upload_offset=U.upload_bytes=0;
 U.common_valid=U.car_map_valid=U.prep_state=U.panel_pending=0;U.shown=U.shown_manual=65535;
}
static void editor_music(void){sample();for(u16 i=0;i<4;i++)feed();}
static u16 editor_page(u16 screen){
 UiInput saved=U.input;
 u16 replay=0;
 U.ready=0;W(0xff00c4)=3;T[32]=screen;menu_state.screen=screen;
 menu_state.background_service=editor_music;svp_context(MENU_EDITOR);
 if(screen==MENU_OPTIONS){
  u16 resume=menu_state.saved_replay;
  u16 mouse_state=resume?menu_state.result_replay_mouse:
      saved.connected?(RESULTS_REPLAY_MOUSE_CONNECTED|saved.buttons):0;
  replay=editor_options_run("Version 1.1-1 (" __DATE__ ")",&saved.x,&saved.y,&mouse_state,resume);
  menu_state.saved_replay=replay?SAVED_REPLAY_OPEN:SAVED_REPLAY_INACTIVE;
  menu_state.result_replay_mouse=mouse_state;
  saved.connected=(mouse_state&RESULTS_REPLAY_MOUSE_CONNECTED)!=0;saved.buttons=mouse_state&15;
  saved.pad=pad_read();menu_state.cursor_x=saved.x;menu_state.cursor_y=saved.y;
 }else{editor_run(menu_track_index);menu_state.editor_seen=1;saved.x=menu_state.cursor_x;saved.y=menu_state.cursor_y;saved.pad=pad_read();}
 menu_state.background_service=0;
 for(u16 i=0;i<sizeof(CarUI)/2;i++)((u16*)&U)[i]=0;
 U.input=saved;U.angle=128;U.loading=1;T[33]=1;CTRL=0x8134;CTRL=0x8004;
 svp_context(MENU_MAIN);W(0xff00c4)=1;U.ready=1;U.target=replay?MENU_REPLAY:MENU_MAIN;
 __asm__ volatile("move.w #0x2000,%%sr":::"memory","cc");
 return replay;
}
#include "h40_opponent_completion.h"
#include "h40_track_preview_run.inc"
#include "h40_intro.inc"
void car_ui_menu(void){
 __asm__ volatile("move.w #0x2700,%%sr":::"memory","cc");
 u16 cold=menu_state.magic!=MENU_STATE_MAGIC;
 if(cold){for(u16 i=0;i<sizeof(MenuState)/2;i++)((u16*)&menu_state)[i]=0;menu_state.magic=MENU_STATE_MAGIC;menu_state.player_car=2;menu_track_index=3;menu_state.opponent=1;menu_state.player_manual=menu_state.opponent_manual=0;menu_state.cursor_x=160;menu_state.cursor_y=112;}
 else if(menu_state.result_replay==RESULTS_REPLAY_INACTIVE&&!menu_state.saved_replay)menu_state.fade_pending=1;
 if(menu_state.result_replay==RESULTS_REPLAY_INACTIVE)complete_opponent();
 for(u16 i=0;i<sizeof(CarUI)/2;i++)((u16*)&U)[i]=0;for(u16 i=0;i<4608/2;i++)((u16*)MUSIC_MENU_RAM)[i]=0;
 for(u16 i=0;i<60;i++)T[i]=0;T[39]=65535;T[0]=0xca12;U.shown=65535;U.angle=128;M.region=(*(volatile u8*)0xa10001&0x40)?1:0;menu_active=1;ui_input_reset(&U.input,320,224);U.input.pad=pad_read();U.input.x=menu_state.cursor_x;U.input.y=menu_state.cursor_y;mouse_init();U.loading=1;T[33]=1;CTRL=0x8134;CTRL=0x8004;W(0xff00c4)=1;L(0xff00c0)=0x4d555349;u16 song=menu_state.result_pending?(menu_state.result_view==1?3:2):1;svp_context(MENU_MAIN);
 if(cold){editor_directory_begin();intro_run();svp_context(MENU_MAIN);U.input.pad=pad_read();U.quit=0;}
 start(song,!cold||!INTRO_MUSIC);W(0xff00c4)=1;INTRO_MUSIC=0;menu_state.screen=menu_state.result_pending?MENU_RESULTS:MENU_MAIN;U.ready=menu_state.result_pending?0:1;U.loading=1;CTRL=0x8134;__asm__ volatile("move.w #0x2000,%%sr":::"memory","cc");
 if(menu_state.saved_replay){if(editor_page(MENU_OPTIONS))goto race;menu_state.screen=MENU_MAIN;}
 for(;;){
  U.target=menu_state.screen;U.quit=0;U.blink_count=U.blink_phase=0;
  U.focus=menu_state.screen==MENU_MAIN?menu_state.main_focus:menu_state.screen==MENU_OPPONENT?menu_state.opponent_focus:menu_state.car_focus;
  black();
  if(menu_state.screen==MENU_RESULTS){
   if(!U.scores.track_name){
    menu_state.background_service=editor_music;results_score_load(&U.scores);menu_state.background_service=0;
    U.scores.place=RESULTS_RANK_NONE;
    if(!menu_state.score_checked&&U.scores.track.track<SAVE_SCORE_TRACKS&&menu_state.player_finish)
     for(u16 i=0;i<SAVE_SCORE_COUNT;i++)if(!U.scores.rows[i].ticks||menu_state.player_finish<U.scores.rows[i].ticks){U.scores.place=i;break;}
   }
   if(!menu_state.opponent)menu_state.score_view=1;
   U.scores.caret=U.scores.submit=U.scores.held=U.scores.repeat=U.scores.prompt_valid=0;
   for(u16 i=0;i<8;i++)U.scores.name[i]=' ';
   U.scores.name[8]=0;
   U.scores.prompt=menu_state.score_view&&!menu_state.score_checked&&U.scores.place<RESULTS_RANK_NONE;
   if(menu_state.score_view)menu_state.result_actions=menu_state.opponent?1:2;
   U.focus=menu_state.result_replay==RESULTS_REPLAY_RETURN&&menu_state.result_actions==1?1:0;
   U.shown_manual=65535;T[32]=MENU_RESULTS;
   u16 scene=!menu_state.opponent?RESULTS_RANK_SCENE:menu_state.result_view?(menu_state.opponent-1)*2+(menu_state.result_view==2):12;
   menu_results_run(scene);black();
   if(U.target==MENU_REPLAY){
    menu_state.result_replay=RESULTS_REPLAY_OPEN;
    menu_state.result_replay_mouse=U.input.connected?(RESULTS_REPLAY_MOUSE_CONNECTED|U.input.buttons):0;
    break;
   }
   menu_state.result_pending=0;menu_state.result_replay=RESULTS_REPLAY_INACTIVE;
   if(U.target==MENU_RACE)break;
   menu_state.screen=MENU_MAIN;U.quit=0;U.target=MENU_MAIN;U.loading=1;T[33]=1;
   menu_irq_remaining=menu_mouse_irq_due=0;svp_context(MENU_MAIN);start(1,0);continue;
  }
  if(menu_state.screen==MENU_TRACK_PREVIEW){
   for(u16 i=44;i<52;i++)T[i]=0;
   track_preview_page();fade_page(MENU_FADE_OUT,MENU_FADE_NORMAL);black();
   if(U.target==MENU_EDITOR){editor_page(MENU_EDITOR);U.target=MENU_TRACK_PREVIEW;}
   menu_state.screen=U.target;continue;
  }
  if(car_page()){u16 op=menu_state.screen==MENU_OPPONENT_CAR;U.desired=op?menu_state.opponent_car:menu_state.player_car;U.manual=op?menu_state.opponent_manual:menu_state.player_manual;U.paint=op?menu_state.opponent_paint:menu_state.player_paint;car_setup();}else static_page();
  if(menu_state.screen==MENU_MAIN)editor_directory_begin();
  while(!U.quit){if(car_page()){if(U.shown!=U.desired){U.shown_paint=U.paint;make_ui(U.desired);}else{U.shown_paint=U.paint;vehicle();}}else if(menu_state.screen==MENU_OPPONENT&&U.opponent_shown!=U.opponent_desired)opponent_page(0);else service();sample();feed();if(menu_state.screen==MENU_MAIN&&!U.quit){if(U.race_requested)main_race_request();else editor_directory_prefetch();}}
  if(menu_state.screen==MENU_MAIN)menu_state.main_focus=U.focus;else if(menu_state.screen==MENU_OPPONENT)menu_state.opponent_focus=U.focus;else{menu_state.car_focus=U.focus;save_car();U.upload_state=FRAME_FREE;}
  fade_page(MENU_FADE_OUT,menu_state.screen==MENU_MAIN&&U.target==MENU_RACE?MENU_FADE_RACE:MENU_FADE_NORMAL);
  black();
  if(U.target==MENU_RACE)break;
  if((U.target==MENU_EDITOR||U.target==MENU_OPTIONS)&&editor_page(U.target))break;
  menu_state.screen=U.target;
 }
race:
 __asm__ volatile("move.w #0x2700,%%sr":::"memory","cc");U.ready=0;T[43]=0;menu_state.fade_pending=0;svp_context(MENU_RACE);stop();CTRL=0x8104;
 /* Driving and replay playback both use race sound. Driver startup also
    silences the music patch levels before the paused viewer appears. */
 original_audio_init(M.region?50:60);menu_car_index=menu_state.player_car;menu_opponent_index=menu_state.opponent?menu_state.opponent-1:0;menu_state.screen=MENU_RACE;menu_active=0;W(0xff00c4)=2;T[1]=5;
}

/* Results borrow the accepted player while retaining shared UI/music state. */
ResultsScores *menu_results_scores(void){return &U.scores;}
void menu_results_begin(void){
 ui_name_prompts(0,U.result_prompt_buttons);
 ui_name_prompts(1,U.result_prompt_buttons+1);
 U.ready=1;
}
u16 menu_results_cancelled(void){return U.quit;}
u16 menu_results_leaving_set(void){return U.target!=MENU_REPLAY;}
void menu_results_service(void){service();}
void menu_results_dma(u32 source,u16 dest,u16 bytes){transfer((const volatile u16*)source,dest,bytes);}
/* The service-only music transport lives in MenuState, not this map scratch. */
u16 *menu_results_scratch(void){return MUSIC_SHADOW;}
u16 *menu_results_control_maps(void){return U.ui_names;}
u16 *menu_results_clip_map(void){return U.zero_map;}
void menu_results_published(u16 index,u16 pose,u16 tail,u16 prompt){
 u16 first=U.loading,form=menu_results_actions_shown();
 u16 redraw=first||U.shown_manual!=form||U.tail!=tail||T[42]!=prompt;
 U.loading=0;T[33]=menu_state.fade_pending;T[42]=prompt;U.tail=tail;
 if(first||U.shown_manual!=form){if(form==1)focus(1);U.shown_manual=form;if(first)U.corner_loaded=0;}
 if(redraw){T[16]=65535;menu_sprites();}
 menu_state.generation++;T[40]=index;T[41]=pose;
}

void menu_results_clear(void){for(u16 i=0;i<512;i++)MUSIC_SHADOW[i]=0;for(u32 at=0;at<65536UL;at+=1024){transfer(MUSIC_SHADOW,(u16)at,1024);service();if(U.quit)break;}}
