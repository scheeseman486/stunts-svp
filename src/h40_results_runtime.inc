#include "editor.h"
#include "editor_font.h"
#include "editor_name_layout.h"
/* Accepted portrait player adapter: music/input hooks are shared with H40. */
static u16 stats_alias[3][300],quote_alias[456],stats_unique;
extern u16 __results_data_start[],__results_data_end[],__results_data_load[];
extern u16 __results_bss_start[],__results_bss_end[];

/* Build one monochrome line, then expand each final pixel only once. The four
   DOS diagonal outline passes are the union of the adjacent mask rows shifted
   left/right; white ink is applied last. Guard words preserve edge clipping. */
static void result_text(u16 base,u16 top,const char *text,s16 x,u16 font,u16 columns,u16 outline){
 u16 *mask=menu_results_scratch()+1024;
 for(u16 i=0;i<8*18;i++)mask[i]=0;
 for(;*text;text++){
  const u8 *glyph=editor_glyph(font,(u8)*text);s16 px=x+16;
  if(px>=0&&px<columns*8+32)for(u16 y=0;y<8;y++){u32 bits=(u32)glyph[y]<<(24-(px&15));u32 *at=(u32*)(mask+y*18+px/16);*at|=bits;}
  x+=editor_advances[font][(u8)*text];menu_results_service();if(cancelled())return;
 }
 for(u16 i=0;i<8*18;i++)D[i]=mask[i];
 overlay(0);CFG[0]=base;CFG[1]=columns;CFG[2]=top;CFG[3]=outline;CFG[6]=1;CFG[7]=font?0:scene_index>=12?2:1;
 M[12]=0x8000|request();exchange(M[12]);
}
static void stats_line(u16 row,const char *text){
 u16 width=0;for(const char *p=text;*p;p++)width+=editor_advances[0][(u8)*p];
 result_text(0xb400,6+row*10,text,(320-width)/2-40,0,30,1);
}
static char *stats_uint(char *p,u32 value){char digits[10];u16 n=0;do{digits[n++]='0'+value%10;value/=10;}while(value);while(n)*p++=digits[--n];*p=0;return p;}
static char *stats_copy(char *p,const char *text){while(*text)*p++=*text++;*p=0;return p;}
static void result_time(char *p,u16 frames){
 u32 hundredths=(u32)frames*5;p=stats_uint(p,hundredths/6000);*p++=':';
 u16 seconds=hundredths/100%60;*p++='0'+seconds/10;*p++='0'+seconds%10;
 *p++='.';*p++='0'+hundredths%100/10;*p++='0'+hundredths%10;*p=0;
}
static void stats_time(u16 row,const char *label,u16 frames){
 char line[64],*p=stats_copy(line,label);
 if(frames)result_time(p,frames);else stats_copy(p,"Did not finish");
 stats_line(row,line);
}
static void stats_number(u16 row,const char *label,u32 value,const char *unit){char line[64],*p=stats_copy(line,label);p=stats_uint(p,value);stats_copy(p,unit);stats_line(row,line);}
static void result_intern(u16 source,u16 destination,u16 count,u16 *aliases,u16 reset){
 overlay(0);CFG[0]=source;CFG[1]=count;CFG[2]=0x1400;CFG[3]=reset;CFG[4]=destination;CFG[5]=stats_unique;CFG[6]=0;
 M[12]=0x8000|request();exchange(M[12]);stats_unique=CFG[31];if(stats_unique>256)fail(21);
 for(u16 i=0;i<count;i++)aliases[i]=D[0x1400+i];
}
static void results_statistics(const PortraitScene *s){
 M[46]=6;(void)s;decode(results_stats[scene_index],results_stats_words[scene_index],4800,EMPTY,0xb400);
 if(cancelled())return;for(u16 f=0;f<(scene_index>=12?2:1);f++){
  u16 base=0x3000+f*0x200;decode(results_stats_alternate[scene_index][f],results_stats_alternate_words[scene_index][f],480,EMPTY,base);
 }
 u16 row=0;stats_time(row++,"Elapsed time: ",menu_state.player_finish?menu_state.player_finish-menu_state.penalty:0);
 if(menu_state.penalty)stats_time(row++,"Penalty time: ",menu_state.penalty);
 if(menu_state.opponent)stats_time(row++,menu_state.result_view==2?"Opponent winning time: ":"Opponent time: ",menu_state.opponent_finish);
 stats_number(row++,"Average speed: ",menu_state.result_duration?(menu_state.result_distance/menu_state.result_duration)>>8:0," Mph");
 if(menu_state.impact_speed)stats_number(row++,"Impact speed: ",menu_state.impact_speed>>8," Mph");
 stats_number(row++,"Top speed: ",menu_state.top_speed>>8," Mph");if(menu_state.jumps)stats_number(row,"Jumps: ",menu_state.jumps,"");

 M[46]=7;stats_unique=0;result_intern(0xb400,0xb400,300,stats_alias[0],1);if(cancelled())return;
 for(u16 f=1;f<(scene_index>=12?3:2);f++){
  for(u16 i=0;i<270;i++)stats_alias[f][i]=stats_alias[0][i];
  result_intern(0x3000+(f-1)*0x200,0xb400,30,stats_alias[f]+270,0);if(cancelled())return;
 }
 M[44]=stats_unique;
}
static u16 quote_width(const char *text){u16 width=0;while(*text)width+=editor_advances[1][(u8)*text++];return width;}
static void quote_line(const char *text,u16 y,u16 columns){
 result_text(0x5000,y,text,0,1,columns,0);
}
/* The DOS ranking occupies the top half of the results window. Its text
   colours use bank 2 so saved rows can use black and a new record can use red. */
typedef struct {u16 base,columns,x,y,w,h;} RankCanvas;
static volatile u16 rank_window_ready;
static void rank_ink(const RankCanvas *canvas,const char *text,u16 x,u16 y,u16 font,u16 ink){
 static const u16 lanes[]={0,1,16,17,256,257,272,273,4096,4097,4112,4113,4352,4353,4368,4369};
 u16 stride=canvas->columns*16,columns=canvas->columns*2;
 for(;*text&&x<canvas->x+canvas->w;text++){
  const u8 *glyph=editor_glyph(font,(u8)*text);
  u16 left=(x-canvas->x)/4,shift=4-(x&3);
  for(u16 row=0;row<8;row++){
   u16 v=y+row-canvas->y,bits=(u16)glyph[row]<<shift;
   if(v>=canvas->h||!bits)continue;
   volatile u16 *dst=D+canvas->base+(v/8)*stride+(v&7)*2+(left/2)*16+(left&1);
   for(u16 col=left;bits&&col<left+3&&col<columns;col++){
    u16 runs=bits>>8;
    if(runs){u16 mask=lanes[runs];*dst=(*dst&~(mask*15))|(mask*ink);}
    bits=(bits<<4)&0xfff;
    dst+=(col&1)?15:1;
   }
  }
  x+=editor_advances[font][(u8)*text];
 }
}
static void rank_heading(const RankCanvas *canvas,const char *text,u16 x,u16 y){
 for(s16 dy=-1;dy<=1;dy+=2)for(s16 dx=-1;dx<=1;dx+=2)rank_ink(canvas,text,x+dx,y+dy,0,1);
 rank_ink(canvas,text,x,y,0,15);
 menu_results_service();
}
static void rank_centered_heading(const RankCanvas *canvas,const char *text,u16 y){
 u16 width=0;for(const char *p=text;*p;p++)width+=editor_advances[0][(u8)*p];
 rank_heading(canvas,text,(320-width)/2,y);
}
const char *menu_score_fields(const SaveScore *score,char opponent[12],char time[10]){
 result_time(time,score->ticks);
 opponent[0]=0;
 if(score->opponent&&score->opponent<=6&&score->opponent_car<11){
  char *p=opponent;if(score->won)*p++='(';
  p=stats_copy(p,results_rank_opponents[score->opponent-1]);*p++='/';
  p=stats_copy(p,results_rank_car_short[score->opponent_car]);
  if(score->won){*p++=')';*p=0;}
 }
 return score->car<11?results_rank_car_names[score->car]:"";
}
static void results_rank_table(const RankCanvas *canvas){
 const ResultsScores *table=menu_results_scores();
 char title[36];char *end=stats_copy(title,"FASTEST TIMES for '");
 end=stats_copy(end,table->track_name);stats_copy(end,"'");
 rank_centered_heading(canvas,title,17);
 rank_heading(canvas,"NAME",16,27);rank_heading(canvas,"CAR",120,27);
 rank_heading(canvas,"OPP.",224,27);rank_heading(canvas,"TIME",272,27);
 if(table->track.track>=SAVE_SCORE_TRACKS){
  rank_centered_heading(canvas,"Save this track first",62);return;
 }
 for(u16 row=0;row<SAVE_SCORE_COUNT;row++){
  const SaveScore *score=table->rows+row;
  u16 y=37+10*row,ink=menu_state.score_highlight==row+1?5:1;
  char opponent[12],time[10];
  const char *car=menu_score_fields(score,opponent,time);
  if(score->ticks){
   rank_ink(canvas,score->name,16,y,1,ink);
   rank_ink(canvas,car,120,y,1,ink);
   rank_ink(canvas,opponent,224,y,1,ink);
  }else{
   rank_ink(canvas,"........................................",16,y,1,ink);
   rank_ink(canvas,".......................",120,y,1,ink);
   rank_ink(canvas,"../....",224,y,1,ink);
  }
  rank_ink(canvas,time,272,y,1,ink);menu_results_service();
 }
}
/* Plane B retains the evaluation, including the shared statistics. Each
   Window table is prepared off-screen and switched as a unit in VBlank. */
enum { RANK_WINDOW=0x7000, RANK_PATTERNS=0x0c00,
       PROMPT_PATTERNS=0x3400, RANK_FRAME=0x5c00, RANK_TILE_CAPACITY=320,
       PROMPT_MAP_WORD=0x2a00, RANK_PATCH_WORD=SAT_WORD+320,
       RANK_SIDES_WORD=0x2bc0, PROMPT_MAP_FULL=0xb400, RANK_PATCH_FULL=0xb800 };
enum { NAME_COLUMNS=28, NAME_ROWS=NAME_WINDOW_HEIGHT/8, NAME_FIRST_COL=9, NAME_COLS=22,
       NAME_FIRST_ROW=11, NAME_ROWS_EDITABLE=5, NAME_FOOTER_COL=7,
       NAME_FOOTER_COLS=26, NAME_FOOTER_ROW=NAME_FOOTER_Y/8,
       NAME_FIXED_TILES=NAME_COLS*NAME_ROWS_EDITABLE+NAME_FOOTER_COLS,
       /* Quote scratch is idle while the ranking prompt owns the window. */
       NAME_EDIT_STAGE=CLIP_WORD };
static volatile u16 prompt_ready,prompt_maps_ready;
static u16 rank_tiles;
static char visible_name[9];
static u16 visible_caret,visible_name_valid;
static const RankCanvas name_canvas={0x3000,NAME_COLUMNS,48,NAME_WINDOW_TOP,224,NAME_WINDOW_HEIGHT};
static u16 results_display_index(Frame *f){return window_base?RESULTS_RANK_SCENE:f->index;}
static u16 results_display_tail(Frame *f){return window_base?0:f->scene->status_sprite;}
u16 menu_results_map_pending(void){
 return upload_pending==UPLOAD_NAME_EDIT||rank_patch_pending||
        (prompt_maps_ready&&window_prompt&&!menu_results_scores()->prompt);
}
static void results_publish_name_map(u16 source,u16 x,u16 y,u16 columns,u16 rows){
 for(u16 row=0;row<rows;row++,source+=columns)
  dma(0x300000UL+(u32)source*2,RANK_WINDOW+(y+row)*128+x*2,columns*2);
}
static u16 results_switch_window(Frame *f,u16 first){
 ResultsScores *scores=menu_results_scores();
 u16 show=rank_window_ready&&menu_state.score_view;
 u16 prompt=show&&prompt_ready&&scores->prompt;
 if(!first&&controls_visible!=menu_state.result_actions)return 0;
 if(!first&&(prompt!=window_prompt||rank_patch_pending)){
  u16 line=W(0xc00008)>>8;
  if(region_rate==60&&line>=229)line+=6;
  /* The name map and refreshed sprites can share this blank. Leave room
     for the sprite DMA when the mouse and cursor were serviced first. */
  if(line>237||(!prompt_maps_ready&&prompt!=window_prompt))return 0;
 }
 if(prompt!=window_prompt)
  dma(0x300000UL+(u32)(prompt?PROMPT_MAP_FULL:RANK_PATCH_FULL)*2,RANK_WINDOW+6*128,NAME_ROWS*128);
 u16 patched=rank_patch_pending;
 if(patched){
  dma(0x306000UL,RANK_WINDOW+2*128,12*128);
  rank_patch_pending=0;
 }
 if(show==window_base&&prompt==window_prompt)return patched;
 window_base=show;window_prompt=prompt;
 CTRL=show?0x9280:0x9200;
 if(!first)menu_results_published(results_display_index(f),f->pose,results_display_tail(f),prompt);
 return !first;
}
static void results_run_batch(Batch *batch,u16 kind){
 if(!batch->runs)return;
 active_batch=batch;transfer_at=transfer_offset=0;transfer_count=batch->runs;
 __asm__ volatile("" ::: "memory");upload_pending=kind;
 while(upload_pending&&!cancelled())menu_results_service();
 if(cancelled())upload_pending=0;
}
static void results_overlay_copy(u16 source,u16 dest,u16 bytes){
 if(!visible){
  dma(0x300000UL+(u32)source*2,dest,bytes);
  menu_results_service();
  return;
 }
 Batch *batch=&batches[0];
 batch->pixels=0;batch->stage=source;batch->runs=1;
 batch->source[0]=0;batch->dest[0]=dest;batch->bytes[0]=bytes;
 results_run_batch(batch,1);
}
static void results_prepare_rank(u16 patterns,u16 initial){
 const RankCanvas canvas={0x3000,38,8,16,304,96};
 decode(results_quote_background[RESULTS_RANK_SCENE],results_quote_words[RESULTS_RANK_SCENE],38*12*16,EMPTY,canvas.base);
 results_rank_table(&canvas);
 /* Compact the changed tiles. Untouched paper is shared across every row
    and both windows, so the ranking needs no per-entry allocator or rehash. */
 u16 total=0;
 volatile u32 *packed=(volatile u32*)(D+canvas.base);
 for(u16 i=0;i<38*12;i++){
  u16 paper=rank_window_paper[i>=38*11];
  const u32 *pattern=(const u32*)(rank_window_frame+((paper&2047)-RANK_FRAME/32)*16);
  const volatile u32 *tile=(const volatile u32*)(D+canvas.base+i*16);
  u16 word=0;
  while(word<8&&tile[word]==pattern[word])word++;
  if(word==8)quote_alias[i]=paper;
  else{
   if(total==RANK_TILE_CAPACITY)fail(23);
   quote_alias[i]=0xc000|(patterns/32+total++);
   for(u16 w=0;w<8;w++)*packed++=tile[w];
  }
  if(!(i&31))menu_results_service();
 }
 if(cancelled())return;
 if(initial){dma((u32)rank_window_frame,RANK_FRAME,RANK_WINDOW_FRAME_BYTES);rank_tiles=total;}
 if(total)results_overlay_copy(canvas.base,patterns,total*32);
 if(cancelled())return;
 if(!initial){
  for(u16 y=0;y<12;y++){
   volatile u16 *row=D+canvas.base+y*64;
   row[0]=rank_window_edges[80+2*y];row[39]=rank_window_edges[81+2*y];
   for(u16 x=0;x<38;x++)row[x+1]=quote_alias[y*38+x];
   for(u16 x=40;x<64;x++)row[x]=0;
  }
  __asm__ volatile("" ::: "memory");rank_patch_pending=1;
  while(rank_patch_pending&&!cancelled())menu_results_service();
  return;
 }
 volatile u32 *clear=(volatile u32*)(D+canvas.base);
 for(u16 i=0;i<27*32;i++)*clear++=0;
 const u16 *edge=rank_window_edges;
 for(u16 y=0;y<14;y++){
  volatile u16 *names=D+canvas.base+y*64;
  for(u16 x=0;x<40;x++)names[x]=y>=2&&x>=1&&x<39?quote_alias[(y-2)*38+x-1]:*edge++;
  menu_results_service();
 }
 if(menu_state.opponent)for(u16 y=23;y<27;y++)for(u16 x=0;x<10;x++)
  D[canvas.base+y*64+x]=rank_window_button[(y-23)*10+x];
 results_overlay_copy(canvas.base,RANK_WINDOW,27*128);
 for(u16 y=0;y<NAME_ROWS;y++){
  const volatile u16 *row=D+canvas.base+(y+6)*64;
  for(u16 x=0;x<NAME_COLUMNS;x++)D[RANK_PATCH_WORD+y*NAME_COLUMNS+x]=row[x+6];
  for(u16 x=0;x<6;x++){
   D[RANK_SIDES_WORD+y*12+x]=row[x];
   D[RANK_SIDES_WORD+y*12+x+6]=row[x+34];
  }
 }
 rank_window_ready=!cancelled();
}
static u16 name_ink(u16 ink){return ink==0?1:ink==4?5:ink;}
static void popup_fill(u16 x,u16 y,u16 w,u16 h,u16 c){
 const RankCanvas *a=&name_canvas;
 u16 left=x-a->x,top=y-a->y,right=left+w,bottom=top+h;
 u32 ink=(u32)name_ink(c)*0x11111111UL;
 for(u16 tile=left&~7;tile<right;tile+=8){
  u32 mask=0xffffffffUL;
  if(tile<left)mask>>=(left-tile)*4;
  if(tile+8>right)mask&=0xffffffffUL<<((tile+8-right)*4);
  for(u16 row=top;row<bottom;){
   u16 end=(row&~7)+8;
   if(end>bottom)end=bottom;
   volatile u32 *out=(volatile u32 *)(D+a->base+((row/8)*a->columns+tile/8)*16+(row&7)*2);
   if(mask==0xffffffffUL)for(;row<end;row++)*out++=ink;
   else for(;row<end;row++,out++)*out=(*out&~mask)|(ink&mask);
  }
 }
}
static void popup_text(const char *s,u16 x,u16 y,u16 ink,u16 font){rank_ink(&name_canvas,s,x,y,font,name_ink(ink));}
static void popup_glyph(u8 ch,u16 x,u16 y,u16 ink){char s[2]={ch,0};popup_text(s,x,y,ink,0);}
static u16 popup_source(u16 x,u16 y){return name_canvas.base+((y-6)*NAME_COLUMNS+x-6)*16;}
static u16 popup_tiles(u16 x,u16 y){
 if(y>=NAME_FIRST_ROW&&y<NAME_FIRST_ROW+NAME_ROWS_EDITABLE&&x>=NAME_FIRST_COL&&x<NAME_FIRST_COL+NAME_COLS)
  return (x-NAME_FIRST_COL)*NAME_ROWS_EDITABLE+y-NAME_FIRST_ROW;
 if(y==NAME_FOOTER_ROW&&x>=NAME_FOOTER_COL&&x<NAME_FOOTER_COL+NAME_FOOTER_COLS)
  return NAME_COLS*NAME_ROWS_EDITABLE+x-NAME_FOOTER_COL;
 return EMPTY;
}
static void popup_draw_fields(const char *name,u16 caret,u16 valid){
 popup_fill(NAME_CELL_X,88,NAME_COLS*8,40,0);
 popup_fill(NAME_FOOTER_COL*8,NAME_FOOTER_ROW*8,NAME_FOOTER_COLS*8,8,0);
 name_cells(name,caret,editor_advances[0],popup_fill,popup_glyph);
 name_hints(valid,popup_text);
}
static void popup_pack_columns(u16 first,u16 end){
 volatile u32 *out=(volatile u32 *)(D+NAME_EDIT_STAGE+first*NAME_ROWS_EDITABLE*16);
 for(u16 x=first;x<end;x++)for(u16 y=NAME_FIRST_ROW;y<NAME_FIRST_ROW+NAME_ROWS_EDITABLE;y++){
  const volatile u32 *source=(const volatile u32 *)(D+popup_source(NAME_FIRST_COL+x,y));
  for(u16 word=0;word<8;word++)*out++=source[word];
 }
}
static void results_prepare_prompt(void){
 ResultsScores *scores=menu_results_scores();
 for(u16 i=0;i<9;i++)visible_name[i]=scores->name[i];
 visible_caret=0;visible_name_valid=0;scores->prompt_valid=0;
 popup_fill(48,NAME_WINDOW_TOP,224,NAME_WINDOW_HEIGHT,0);
 popup_fill(52,NAME_WINDOW_TOP+4,217,1,4);popup_fill(52,NAME_WINDOW_BOTTOM-4,217,1,4);
 popup_fill(52,NAME_WINDOW_TOP+5,1,NAME_WINDOW_HEIGHT-9,4);
 popup_fill(268,NAME_WINDOW_TOP+5,1,NAME_WINDOW_HEIGHT-9,4);
 popup_text("You've got a high score!",NAME_PANEL_X+8,NAME_PANEL_Y+8,15,0);
 popup_text("Please input your name.",NAME_PANEL_X+8,NAME_PANEL_Y+18,15,0);
 popup_draw_fields(visible_name,0,0);
 popup_pack_columns(0,NAME_COLS);
 results_overlay_copy(NAME_EDIT_STAGE,PROMPT_PATTERNS,
                      NAME_COLS*NAME_ROWS_EDITABLE*32);
 results_overlay_copy(popup_source(NAME_FOOTER_COL,NAME_FOOTER_ROW),PROMPT_PATTERNS+popup_tiles(NAME_FOOTER_COL,NAME_FOOTER_ROW)*32,NAME_FOOTER_COLS*32);
 for(u16 y=6;y<6+NAME_ROWS;y++)for(u16 x=6;x<6+NAME_COLUMNS;x++)
  if(popup_tiles(x,y)!=EMPTY)for(u16 i=0;i<16;i++)D[popup_source(x,y)+i]=0;
 result_intern(name_canvas.base,name_canvas.base,NAME_ROWS*NAME_COLUMNS,quote_alias,1);
 if(stats_unique+NAME_FIXED_TILES>256)fail(23);
 results_overlay_copy(name_canvas.base,PROMPT_PATTERNS+NAME_FIXED_TILES*32,stats_unique*32);
 for(u16 y=6;y<6+NAME_ROWS;y++){
  for(u16 x=6;x<6+NAME_COLUMNS;x++){
   u16 tile=popup_tiles(x,y);
   if(tile==EMPTY)tile=NAME_FIXED_TILES+quote_alias[(y-6)*NAME_COLUMNS+x-6];
   D[PROMPT_MAP_WORD+(y-6)*NAME_COLUMNS+x-6]=0xc000|(PROMPT_PATTERNS/32+tile);
  }
 }
 prompt_ready=!cancelled();
}
/* Statistics are cache-pinned by first publication. Their temporary tile
   raster becomes two contiguous Window patches, installed by one VBlank DMA. */
static void results_assemble_name_maps(void){
 for(u16 y=0;y<NAME_ROWS;y++){
  volatile u16 *normal=D+RANK_PATCH_FULL+y*64,*dialog=D+PROMPT_MAP_FULL+y*64;
  const volatile u16 *sides=D+RANK_SIDES_WORD+y*12;
  for(u16 x=0;x<6;x++){
   normal[x]=dialog[x]=sides[x];normal[x+34]=dialog[x+34]=sides[x+6];
  }
  for(u16 x=0;x<NAME_COLUMNS;x++){
   normal[x+6]=D[RANK_PATCH_WORD+y*NAME_COLUMNS+x];
   dialog[x+6]=D[PROMPT_MAP_WORD+y*NAME_COLUMNS+x];
  }
  for(u16 x=40;x<64;x++)normal[x]=dialog[x]=0;
  menu_results_service();
 }
 __asm__ volatile("" ::: "memory");prompt_maps_ready=1;
}
static void results_update_prompt(void){
 ResultsScores *scores=menu_results_scores();
 if(scores->submit){
  u16 accepted=scores->submit==NAME_ACCEPT;
  menu_state.score_checked=1;
  scores->prompt=0;
  while(window_prompt&&!cancelled())menu_results_service();
  if(accepted&&!cancelled()&&results_score_save(scores)){
   menu_state.score_highlight=scores->place+1;
   results_prepare_rank(PROMPT_PATTERNS,0);
  }
  return;
 }
 char name[9];
 u16 sr;
 __asm__ volatile("move.w %%sr,%0\n move.w #0x2700,%%sr":"=d"(sr)::"memory","cc");
 for(u16 i=0;i<9;i++)name[i]=scores->name[i];
 u16 caret=scores->caret;
 __asm__ volatile("move.w %0,%%sr"::"d"(sr):"memory","cc");
 u32 dirty=0;
 for(u16 i=0;i<8;i++)if(name[i]!=visible_name[i]||(caret!=visible_caret&&(i==caret||i==visible_caret))){
  u16 first=(NAME_CELL_X+i*NAME_CELL_STEP)/8-NAME_FIRST_COL;
  u16 last=(NAME_CELL_X+i*NAME_CELL_STEP+NAME_CELL_W-1)/8-NAME_FIRST_COL;
  dirty|=((1UL<<(last-first+1))-1)<<first;
 }
 if(!dirty)return;
 u16 valid=save_name_valid(name);
 Batch *batch=&batches[0];batch->pixels=0;batch->stage=NAME_EDIT_STAGE;batch->runs=0;
 for(u16 x=0;x<NAME_COLS;){
  if(!(dirty&(1UL<<x))){x++;continue;}
  u16 first=x++;
  while(x<NAME_COLS&&(dirty&(1UL<<x)))x++;
  u16 left=(NAME_FIRST_COL+first)*8,right=(NAME_FIRST_COL+x)*8;
  popup_fill(left,NAME_FIRST_ROW*8,right-left,NAME_ROWS_EDITABLE*8,0);
  for(u16 i=0;i<8;i++){
   u16 cell=NAME_CELL_X+i*NAME_CELL_STEP;
   if(cell>=right||cell+NAME_CELL_W<=left)continue;
   name_letter(name[i],cell,i==caret,editor_advances[0],popup_fill,popup_glyph);
   if(i==caret)name_arrows(cell,popup_fill);
  }
  popup_pack_columns(first,x);
  u16 run=batch->runs++,offset=first*NAME_ROWS_EDITABLE*32;
  batch->source[run]=offset;
  batch->dest[run]=PROMPT_PATTERNS+offset;
  batch->bytes[run]=(x-first)*NAME_ROWS_EDITABLE*32;
 }
 if(valid!=visible_name_valid){
  popup_fill(NAME_FOOTER_COL*8,NAME_FOOTER_Y,NAME_FOOTER_COLS*8,8,0);
  name_footer(valid,popup_text);
  u16 run=batch->runs++;
  batch->source[run]=NAME_COLS*NAME_ROWS_EDITABLE*32;
  batch->dest[run]=PROMPT_PATTERNS+batch->source[run];
  batch->bytes[run]=NAME_FOOTER_COLS*32;
  volatile u16 *out=D+NAME_EDIT_STAGE+batch->source[run]/2;
  const volatile u16 *source=D+popup_source(NAME_FOOTER_COL,NAME_FOOTER_ROW);
  for(u16 i=0;i<NAME_FOOTER_COLS*16;i++)*out++=*source++;
 }
 name_edit_valid=valid;
 results_run_batch(batch,UPLOAD_NAME_EDIT);
 for(u16 i=0;i<9;i++)visible_name[i]=name[i];
 visible_caret=caret;visible_name_valid=valid;
}
static void results_quote(const PortraitScene *s){
 if(cancelled())return;M[46]=8;u16 columns=results_quote_columns[scene_index];if(!columns)return;
 decode(results_quote_background[scene_index],results_quote_words[scene_index],columns*12*16,EMPTY,0x5000);
 if(scene_index==RESULTS_RANK_SCENE){
  result_intern(0x5000,0x5000,columns*12,quote_alias,1);return;
 }
 char output[80],word[32];u16 output_length=0,line_width=0,word_length=0,y=4;
 for(u16 segment=0;segment<(menu_state.result_view==3?1:3);segment++){
  const char *text=menu_state.result_view==3?results_neutral[menu_state.opponent-1]:results_dialogue[menu_state.opponent-1][menu_state.result_view==2][segment][segment==0?menu_state.result_opening:segment==1?menu_state.result_middle:menu_state.result_closing];
  for(;;){u8 ch=*text++;if(ch&&ch!=' '){if(word_length<31)word[word_length++]=ch;continue;}word[word_length]=0;u16 width=quote_width(word);
   if(width+line_width<s->overlay_base-16&&output_length+word_length<80){for(u16 j=0;j<word_length;j++)output[output_length++]=word[j];line_width+=width;}
   else{output[output_length]=0;quote_line(output,y,columns);y+=8;u16 first=word[0]==' '?1:0;output_length=0;for(u16 j=first;j<word_length;j++)output[output_length++]=word[j];output[output_length]=0;line_width=quote_width(output);}
   word[0]=' ';word_length=1;if(!ch)break;
  }
 }
 if(output_length){output[output_length]=0;quote_line(output,y,columns);}
 if(y+8>96)fail(22);M[45]=y+8;
 if(cancelled())return;M[46]=9;result_intern(0x5000,0x5000,columns*12,quote_alias,1);
}
static void results_ids(const PortraitScene *s){
 if(cancelled())return;M[46]=10;const u16 *source=portrait_scenes[scene_index].ids;for(u16 i=0;i<s->patterns;i++)D[0xc400+i]=source[i];
 u16 quote_base=results_quote_base[scene_index],stats_base=results_stats_base[scene_index],count=results_quote_columns[scene_index]*12;
 for(u16 i=0;i<count;i++)D[0xc400+quote_base+i]=0x5000+quote_alias[i]*16;
 for(u16 i=0;i<300;i++)D[0xc400+stats_base+i]=0xb400+stats_alias[menu_state.result_actions][i]*16;
 loaded_result_scene.ids=(const u16*)0x318800UL;
}
static void results_stats_maps(const PortraitScene *s){
 (void)s;
}
static void results_restore_form(void){
 controls_prepared=menu_state.result_actions;
 decode(scene->packed,scene->packed_words,4416,EMPTY,MAP_WORD);
 if(controls_prepared){
  decode(results_control_maps[scene_index][controls_prepared],results_control_words[scene_index][controls_prepared],320,EMPTY,0x4000);
  for(u16 plane=0;plane<2;plane++)for(u16 y=0;y<4;y++)for(u16 x=0;x<40;x++)D[MAP_WORD+plane*2048+(23+y)*64+x]=D[0x4000+plane*160+y*40+x];
 }
}
u16 menu_results_actions_shown(void){return controls_visible;}
static void results_save_controls(u16 form){
 u16 *out=menu_results_control_maps()+form*160;
 for(u16 y=23;y<27;y++)for(u16 x=0;x<40;x++)*out++=D[MAP_WORD+2048+y*64+x];
}
static void results_prepare_controls(void){
 results_save_controls(controls_prepared);
 if(scene_index<=12&&controls_prepared==0){
  u16 stats_base=results_stats_base[scene_index];
  for(u16 i=270;i<300;i++)D[0xc400+stats_base+i]=0xb400+stats_alias[1][i]*16;
  decode(results_control_maps[scene_index][1],results_control_words[scene_index][1],320,EMPTY,0x4000);
  if(!plan_map(0x4000,40,4,40,160,MAP_WORD+23*64,scene->ids,0,1))return;
  results_save_controls(1);
  for(u16 i=270;i<300;i++)D[0xc400+stats_base+i]=0xb400+stats_alias[0][i]*16;
  const u16 *names=menu_results_control_maps();
  for(u16 y=23;y<27;y++)for(u16 x=0;x<40;x++)D[MAP_WORD+2048+y*64+x]=*names++;
 }
 controls_ready=1;
}
/* Only VBlank owns the visible strip. Cache-pinned names are independent of
   the portrait frame queue; the other bank is repaired before publication. */
static u16 results_show_controls(Frame *f){
 if(!controls_ready)return 0;
 u16 form=menu_state.result_actions,bank=f->map_base==0xc000,changed=form!=controls_visible;
 if(controls_map_form[bank]!=form){
  const u16 *names=menu_results_control_maps()+form*160;
  for(u16 y=23;y<27;y++,names+=40)dma((u32)names,f->map_base+0x2000+y*128,80);
  controls_map_form[bank]=form;
 }
 controls_visible=form;return changed;
}
#include "h40_menu_fade.h"

static void results_fade_raster(u16 darkness){
 Frame *f=visible;
 if(!f||window_base)return;
 cram(0);
 for(u16 i=0;i<32;i++)DATA=menu_fade_color(f->clip->palettes[i],darkness);
 if(!f->bands||!f->budget)return;
 const u16 *patch=f->clip->palettes+32;
 for(u16 band=0;band<f->bands;band++){
  u16 *record=f->records+band*f->stride;
  ++patch;
  for(u16 i=0;i<f->budget;i++)record[3+i]=menu_fade_color(*patch++,darkness);
 }
 portrait_irq_cursor=f->records;
 portrait_irq_remaining=f->bands;
 portrait_irq_active=f->handler;
 portrait_irq_handler=portrait_irq_first;
 CTRL=0x8a00;CTRL=0x8014;
}

void menu_results_run(u16 index){
 __asm__ volatile("move.w #0x2700,%%sr":::"memory","cc");
 const u16 *source=__results_data_load;for(u16 *p=__results_data_start;p<__results_data_end;p++)*p=*source++;
 for(u16 *p=__results_bss_start;p<__results_bss_end;p++)*p=0;
 portrait_irq_handler=portrait_irq_idle;region_rate=W(0xa10000)&0x40?50:60;
 controls_map_form[0]=controls_map_form[1]=EMPTY;controls_visible=controls_prepared=menu_state.result_actions;desired_epoch=working_epoch=1;desired_mode=0;D[0xfffe]=1;CFG[0]=0x4800;D[0xf9e0]=0x4000;
 /* VBlank also writes the VDP control port. Install the entire initial
    display state before giving the IRQ ownership of that port. */
 portrait_video_setup();
 palette(portrait_scenes[index].clips[0].palettes,0,32);
 palette(portrait_scenes[0].palette,32,32);
 {const u16 black=0;palette(&black,33,1);}
 menu_results_begin();
 __asm__ volatile("move.w #0x2000,%%sr":::"memory","cc");
 exchange(0x5000|request());portrait_video_init();
 u16 qualifying=!menu_state.score_checked&&menu_results_scores()->place<RESULTS_RANK_NONE;
 CTRL=0x831c;
 results_prepare_rank(RANK_PATTERNS,1);
 if(qualifying&&!cancelled()){
  results_prepare_prompt();
  if(menu_results_scores()->prompt&&!cancelled()){
   results_publish_name_map(PROMPT_MAP_WORD,6,6,NAME_COLUMNS,NAME_ROWS);
   window_prompt=1;
  }
 }
 /* Unused ranking addresses and the entire name atlas on non-qualifying
    results are available to the portrait cache. */
 for(u16 tile=RANK_PATTERNS/32+rank_tiles;tile<PROMPT_PATTERNS/32;tile++)D[FLAGS_WORD+tile]=0;
 if(!qualifying)for(u16 tile=PROMPT_PATTERNS/32;tile<RANK_FRAME/32;tile++)D[FLAGS_WORD+tile]=0;
 if(!cancelled()&&open_scene(index,0)&&prepare_ui()&&present(0,0)){
  if(menu_state.fade_pending)menu_results_fade(MENU_FADE_IN,results_fade_raster);
  if(prompt_ready)results_assemble_name_maps();
  u16 step=0;u32 next=shown_refresh+region_rate/5;
  while(!cancelled()){
   if(menu_state.score_view){
    if(window_prompt)results_update_prompt();
    menu_results_service();next=refreshes+region_rate/5;
   }
   else if(scene->sequence_length>1&&!(menu_state.result_view==3&&controls_visible)){step=(step+1)%scene->sequence_length;sequence_position=step;if(!present(scene->sequence[step]-1,next))break;next=shown_refresh+region_rate/5;}
   else menu_results_service();
  }
 }
 if(visible&&menu_results_leaving_set())menu_results_fade(MENU_FADE_OUT,results_fade_raster);
 __asm__ volatile("move.w #0x2700,%%sr":::"memory","cc");
 CTRL=0x8004;CTRL=0x9200;upload_pending=0;visible=0;portrait_irq_handler=portrait_irq_idle;
 CFG[0]=0;exchange(0x0040|request());
 __asm__ volatile("move.w #0x2000,%%sr":::"memory","cc");
}
