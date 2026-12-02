/* Replay frontend linked to pinned GX objects. Normally observation-only;
   H40_SVP_HANDOFF_POISON explicitly enables scratch fault injection. */
#include "../src/save_store.h"
#include "shared.h"
#include "libretro.h"
#include <stdbool.h>
#include <assert.h>
#undef FILE
#undef fopen
#undef fclose
#undef fwrite
#undef fread
#undef fseek
#undef ftell
#undef feof
#undef rewind
#undef fprintf
static const char *region;
static unsigned trace_start=~0u;
static uint16_t common_reference[8960];static unsigned common_valid;
static uint8_t gold_ui[11][2][17920];static unsigned ui_checks,intra_blackouts,decode_checks,map_checks,check_kind,check_dest,check_count,check_plan,check_shadow,expected_runs;static uint16_t expected_words[65536],expected_plan[128];static uint8_t *rom_bytes;
static unsigned frame,mask[30000],mouse_kind;
static unsigned event_frame[1024],event_address[1024],event_value[1024],event_count,event_at;
static int mx[30000],my[30000],mb[30000];
static unsigned last_marker;
static unsigned pending,first,ctrl_code,ctrl_address,active_dma,black_dma,cram_count,irq_bad;
static unsigned dma_margin=999,max_dma_line,selector_checks,black_frames,visible_loads,focus_pending;
static double master,last_poll,poll_max,focus_begin,focus_max,last_commit[2][11],cadence[2][11];
static double mouse_begin,mouse_last,mouse_max_gap,mouse_max_duration;static unsigned mouse_packets,mouse_reads,mouse_writes,mouse_busy,mouse_first_line=999,mouse_last_line,mouse_refresh_checks,mouse_missed_refreshes;
static unsigned opponent_commit_first=999,opponent_commit_last,opponent_commit_words;
static unsigned early_commit,early_writes,cursor_writes,cursor_last_line,selector_last_line,manual_last_line,mouse_top;
static int mouse_stall=-1,mouse_nibble;static unsigned mouse_phase,mouse_attempt_reads,mouse_max_reads;
static unsigned(*read_io8)(unsigned);static void(*write_io8)(unsigned,unsigned);
static void(*write_io16)(unsigned,unsigned);
static unsigned result_check_base,result_check_words,result_text_checks;static uint16_t result_expected[4800];
static unsigned result_check_alternates;static uint16_t result_alternate[2][480];
static unsigned result_command,result_cache_resets,result_cache_collections,result_teardown;
static unsigned mouse_masked_black_packets;
static unsigned ui_debug_address;
static unsigned replay_words, replay_last_line, replay_cursor_words, replay_cursor_last_line, replay_cursor_limit;
static unsigned pause_words, pause_last_line, pause_cursor_words, pause_cursor_last_line;
static bool progress_only;
static unsigned progress_active,progress_phases,progress_polls,progress_busy,progress_words,progress_last_line;
static double progress_begin,progress_previous,progress_gap,progress_duration,progress_shake_begin,progress_shake_duration;
static unsigned progress_shaking,progress_crashes,progress_shake_x,progress_shake_y,progress_shake_positions;
static unsigned views[2][11],page,loading,last_focus,cram_at_frame,portrait_frames;
static void(*write_vdp)(unsigned,unsigned);static unsigned(*read_vdp)(unsigned);
static unsigned ram(unsigned a){return *(uint16*)(work_ram+(a&65535));}
static unsigned ui_debug(unsigned i){return ui_debug_address?ram(ui_debug_address+2*i):0;}
static unsigned rom_word(unsigned a){return rom_bytes[a*2]*256+rom_bytes[a*2+1];}
static unsigned dram(unsigned a){return *(uint16*)(svp->dram+a*2);}
/* An outgoing owner must finish its mailbox/batch and DMA before these
   caller-saved words can be reused. Preserve B00 and Bf0..ff: dispatcher
   request/batch/overlay bookkeeping is live between commands. Never alter
   IRAM, PM registers, hardware stack, shared DRAM or persistent menu state.
   Compare identical native replays with/without poison, frame by frame. */
static unsigned handoff_owner,handoff_count,handoff_poison;
static FILE *handoff_log,*handoff_frames;
static void handoff_request(unsigned request){
 if(!getenv("H40_SVP_HANDOFF_AUDIT"))return;
 unsigned owner=ram(0xc4);if(owner==1&&ram(0x140)==6)owner=6;
 if(owner==4||owner==handoff_owner)return;
 assert(owner==1||owner==2||owner==3||owner==6);
 unsigned batch=svp->ssp1601.mem.bank.RAM1[0xf0];
 if(handoff_owner&&handoff_owner!=6)assert(!batch);
 assert(!dma_length);
 if(owner!=2){
  assert(!dram(0xf910));
  for(unsigned i=0;i<8;i++)assert(!dram(0xf900+i));
  for(unsigned i=0;i<30;i++)assert(!dram(0xf920+i));
  assert(dram(0xf940)==65535&&dram(0xf941)==65535);
  assert(!dram(0xf942)&&!dram(0xf943)&&!dram(0xf94c));
 }
 fprintf(handoff_log,"%u %u %u %04x %04x %04x %04x\n",frame,handoff_owner,owner,request,svp->ssp1601.mem.bank.RAM1[0xff],batch,dram(0xf910));
 if(handoff_owner&&handoff_poison){
  unsigned seed=0x9e37^handoff_count;
  for(unsigned i=0;i<240;i++){
   seed=(seed*25173+13849)&65535;
   unsigned value=handoff_poison==1?0x8000:handoff_poison==2?65535:seed;
   svp->ssp1601.mem.bank.RAM0[i]=value;
   if(i)svp->ssp1601.mem.bank.RAM1[i]=value;
  }
 }
 handoff_owner=owner;handoff_count++;
}
static void handoff_frame(void){
 if(!handoff_frames)return;
 /* Hash only emulated VDP state, never a desktop/window capture. */
 unsigned hash=2166136261u;
 for(unsigned i=0;i<65536;i++)hash=(hash^vram[i])*16777619u;
 for(unsigned i=0;i<128;i++)hash=(hash^((uint8*)cram)[i])*16777619u;
 for(unsigned i=0;i<128;i++)hash=(hash^((uint8*)vsram)[i])*16777619u;
 for(unsigned i=0;i<32;i++)hash=(hash^reg[i])*16777619u;
 fprintf(handoff_frames,"%u %08x %u %u %u\n",frame,hash,ram(0xc4),ram(0x140),ram(0x142));
}
static unsigned result_bit(unsigned row,int x){return row<8&&x>=-16&&x<256?((dram(row*18+(x+16)/16)>>(15-((x+16)&15)))&1):0;}
static void result_text_finish(void){
 if(!result_check_words)return;
 for(unsigned i=0;i<result_check_words;i++)if(dram(result_check_base+i)!=result_expected[i]){printf("RESULT TEXT MISMATCH frame=%u word=%x got=%04x expected=%04x\n",frame,result_check_base+i,dram(result_check_base+i),result_expected[i]);exit(15);}
 for(unsigned f=0;f<result_check_alternates;f++)for(unsigned i=0;i<480;i++)assert(dram(0x3000+f*0x200+i)==result_alternate[f][i]);
 result_check_words=0;result_text_checks++;
}
static void i16(unsigned a,unsigned d){
 if(a==0xa15000){
  if(ram(0xc4)==4){
   /* Only the shared asset decoder may run, during the black setup. */
   assert(!progress_active&&!(reg[1]&64)&&dram(0xf9e0)==0x8001&&dram(0x9000)==9);
  }
  if(progress_only){write_io16(a,d);return;}
  assert(!(ram(0xc4)==2 && ui_debug(0))); /* Frozen pause owns only VDP UI writes. */
  result_text_finish();
  handoff_request(d);
  /* The final overlay restore masks IRQs and ends the active-menu lifetime.
     It is distinct from ordinary result overlay swaps, whose CFG0 is nonzero. */
  if(ram(0xc4)==1&&ram(0x140)==6){
   if((d&0xffc0)==0x0040&&!dram(0xfc10))result_teardown=1;
   if((d&0xf000)==0x5000)result_teardown=0;
  }else result_teardown=0;
  if(ram(0xc4)==1&&ram(0x140)==6){
   if((result_command&0xffc0)==0x1000){assert(svp->ssp1601.mem.bank.RAM1[0x61]==0);result_cache_resets++;}
   if((result_command&0xffc0)==0x4000){
    unsigned queued=0;
    for(unsigned i=0;i<2048;i++)if((dram(0xec10+i)&0x12)==2&&dram(0xf410+i)!=65535)queued++;
    if(queued!=svp->ssp1601.mem.bank.RAM1[0x62]){printf("CACHE QUEUE MISMATCH frame=%u declared=%u actual=%u clock=%x\n",frame,svp->ssp1601.mem.bank.RAM1[0x62],queued,svp->ssp1601.mem.bank.RAM1[0x61]);exit(16);}
    result_cache_collections++;
   }
   result_command=d;
  }else result_command=0;
  if(ram(0xc4)==1&&ram(0x140)==6&&(d&0xffc0)==0x8000&&dram(0xfc16)==1){
   unsigned base=dram(0xfc10),cols=dram(0xfc11),top=dram(0xfc12),outline=dram(0xfc13),height=outline?10:8;
   assert(cols<=30&&top+height<=96);result_check_base=base;result_check_words=((top+height+7)/8)*cols*16;assert(result_check_words<=4800);
   for(unsigned i=0;i<result_check_words;i++)result_expected[i]=dram(base+i);
   result_check_alternates=dram(0xfc17);assert(result_check_alternates<=2);for(unsigned f=0;f<result_check_alternates;f++)for(unsigned i=0;i<480;i++)result_alternate[f][i]=dram(0x3000+f*0x200+i);
   for(unsigned y=0;y<height;y++)for(unsigned x=0;x<cols*8;x++){
    unsigned white=result_bit(outline?y-1:y,x),black=outline&&(result_bit(y,(int)x-1)||result_bit(y,(int)x+1)||result_bit(y-2,(int)x-1)||result_bit(y-2,(int)x+1));
    if(!white&&!black)continue;unsigned at=((top+y)/8)*cols*16+(x/8)*16+((top+y)&7)*2+(x&7)/4,shift=(3-(x&3))*4,ink=white?(outline?2:13):13;
    result_expected[at]=(result_expected[at]&~(15<<shift))|(ink<<shift);
    if(at>=4320)for(unsigned f=0;f<result_check_alternates;f++)result_alternate[f][at-4320]=(result_alternate[f][at-4320]&~(15<<shift))|(ink<<shift);
   }
  }
 }
 write_io16(a,d);
}
static void prepare_check(void){
 if(dram(0x9000)==3&&dram(0x9001)==0x6000){for(unsigned i=0;i<8960;i++)common_reference[i]=dram(i);common_valid=2;}
 if(common_valid==1&&ram(0xc4)==1&&(ram(0x140)==1||ram(0x140)==3))for(unsigned i=0;i<8960;i++)if(dram(0x6000+i)!=common_reference[i]){printf("COMMON CLOBBER frame=%u at=%x got=%x expected=%x kind=%u\n",frame,0x6000+i,dram(0x6000+i),common_reference[i],dram(0x9000));exit(6);}

 check_kind=0;if((dram(0xf9e0)&32767)!=1)return;unsigned kind=dram(0x9000);if(kind!=9&&kind!=10&&kind!=11)return;
 check_kind=kind;check_dest=dram(0x9001);check_count=dram(0x9002);unsigned source=dram(0x9003);
 if(kind==9){
  unsigned in=((dram(0x9004)&15)<<16)|source,history=dram(0x9005),at=0;
  assert(history<=check_dest&&history+check_count<32768);
  for(unsigned i=check_dest-history;i<check_dest;i++)expected_words[i]=dram(i);
  while(at<check_count){
   unsigned tag=rom_word(in++),n=(tag&16383)+1,k=tag>>14;
   assert(k<3&&at+n<=check_count);
   unsigned value=k?rom_word(in++):0;
   assert(k!=2||(value&&value<=history+at));
   while(n--){expected_words[check_dest+at]=k==0?rom_word(in++):k==1?value:expected_words[check_dest+at-value];at++;}
  }
 }
 if(kind==10)for(unsigned i=0;i<check_count;i++)expected_words[check_dest+i]=dram(source+i);
 if(kind==11){check_shadow=source;check_plan=dram(0x9004);expected_runs=0;unsigned delta=dram(0x9005);for(unsigned row=0;row<64;row++){unsigned first=64,last=0;for(unsigned x=0;x<64;x++){unsigned i=row*64+x;expected_words[i]=dram(check_dest+i);if((expected_words[i]&2047)>=check_count&&(expected_words[i]&2047)<1280)expected_words[i]+=delta;if(expected_words[i]!=dram(check_shadow+i)){if(first==64)first=x;last=x;}}if(first!=64){expected_plan[expected_runs*2]=row*64+first;expected_plan[expected_runs*2+1]=last-first+1;expected_runs++;}}}
}
static void finish_check(void){if(common_valid==2)common_valid=1;if(check_kind==9&&check_dest==0x6000){for(unsigned i=0;i<8960;i++)common_reference[i]=dram(0x6000+i);common_valid=1;}
 if(check_kind==9||check_kind==10){for(unsigned i=0;i<check_count;i++)assert(dram(check_dest+i)==expected_words[check_dest+i]);if(check_kind==9)decode_checks++;}
 if(check_kind==11){assert(dram(0xf9e2)==expected_runs);for(unsigned i=0;i<expected_runs*2;i++)assert(dram(check_plan+i)==expected_plan[i]);for(unsigned i=0;i<4096;i++)assert(dram(check_shadow+i)==expected_words[i]);map_checks++;}check_kind=0;
}
static void check_bottom(void){
 unsigned car=ram(0x104),manual=ram(0x14e);assert(car<11&&manual<2);unsigned base=(reg[4]&7)<<13;
 for(unsigned y=0;y<14;y++)for(unsigned x=0;x<40;x++){unsigned name=*(uint16*)(vram+base+(y+15)*128+x*2);assert((name&0xf800)==0x6000);for(unsigned j=0;j<16;j++){unsigned want=gold_ui[car][manual][(y*40+x)*32+j*2]*256+gold_ui[car][manual][(y*40+x)*32+j*2+1];unsigned got=*(uint16*)(vram+(name&2047)*32+j*2);if(got!=want){printf("UI mismatch frame=%u car=%u manual=%u row=%u col=%u word=%u base=%x tile=%u got=%x want=%x\n",frame,car,manual,y,x,j,base,name&2047,got,want);exit(5);}}}ui_checks++;
}
static double now(void){return frame*(double)lines_per_frame*3420+m68k.cycles;}
static unsigned line(void){return (v_counter+(m68k.cycles-mcycles_vdp)/3420)%lines_per_frame;}
static void marker(unsigned m){last_marker=m;
 if(m==92&&ram(0xc4)==4){assert(ram(0xc4)==4&&!dma_length&&!dram(0xf910)&&!svp->ssp1601.mem.bank.RAM1[0xf0]);progress_active=1;progress_phases++;progress_previous=0;}
 if(m==93&&ram(0xc4)==4){assert(progress_active&&!progress_busy);progress_active=0;}
 if(m==96&&ram(0xc4)==4){assert(progress_active&&!progress_shaking);progress_shaking=1;progress_crashes++;progress_shake_begin=now();progress_shake_x=ram(0x158);progress_shake_y=ram(0x15a);progress_shake_positions=0;}
 if(m==97&&ram(0xc4)==4){assert(progress_shaking&&progress_shake_positions==3);unsigned stat=zram[0x1e06]?0xb0:0xa0;assert(!zram[0x1e04]&&!zram[0x1e00+stat+9]);progress_shaking=0;progress_shake_duration=now()-progress_shake_begin;assert(progress_shake_duration*1000/master>=1700&&progress_shake_duration*1000/master<2000);}
 if(m==94&&ram(0xc4)==4){assert(progress_active&&ram(0xc4)==4&&!progress_busy);progress_busy=1;progress_begin=now();if(progress_previous&&progress_begin-progress_previous>progress_gap)progress_gap=progress_begin-progress_previous;progress_previous=progress_begin;}
 if(m==95&&ram(0xc4)==4){if(!(progress_busy&&line()<224)){printf("PROGRESS MOUSE END frame=%u line=%u hv=%x duration_ms=%.6f\n",frame,line(),vdp_hvc_r(m68k.cycles),(now()-progress_begin)*1000/master);fflush(stdout);assert(0);}progress_busy=0;progress_polls++;double duration=now()-progress_begin;if(duration>progress_duration)progress_duration=duration;}
 if(progress_only){
  if(ram(0xc4)==4){
   if(m==66)prepare_check();
   if(m==67)finish_check();
  }
  return;
 }
 if(frame>=trace_start&&(m==61||m==63||m==64||m==65||m==66||m==67||(m>=75&&m<=82)||(m>=88&&m<=91)||m==69))
  printf("TRACE frame=%u line=%u hv=%04x marker=%u page=%u shown=%u desired=%u prep=%u pending=%u kind=%u words=%u time_ms=%.6f\n",frame,line(),vdp_hvc_r(m68k.cycles),m,ram(0x140),ram(0x104),ram(0x106),ram(0x14a),ram(0x14c),dram(0x9000),dram(0x9002),now()*1000/master);
 if(m==88&&ram(0xc4)==1){assert(!mouse_busy);mouse_busy=1;mouse_nibble=-1;mouse_attempt_reads=0;mouse_begin=now();unsigned at=line();mouse_top=(m68k_get_reg(M68K_REG_SR)&0x700)==0x400;if(mouse_top){if(at>=2){printf("LATE MOUSE START frame=%u page=%u line=%u marker=%u PC=%x\n",frame,ram(0x140),at,last_marker,m68k_get_reg(M68K_REG_PC));exit(14);}}else assert(at>=128&&at<=188);if(mouse_last&&mouse_begin-mouse_last>mouse_max_gap)mouse_max_gap=mouse_begin-mouse_last;mouse_last=mouse_begin;if(at<mouse_first_line)mouse_first_line=at;}
 if(m==90&&ram(0xc4)==1){assert(mouse_top&&!early_commit);early_commit=1;}if(m==91){assert(early_commit);if(ram(0x134)&&!ram(0x142)){if(*(uint16*)(vram+0xf800)!=ram(0x132)+128||*(uint16*)(vram+0xf806)!=ram(0x130)+128){printf("CURSOR MISMATCH frame=%u page=%u line=%u got=%u,%u expected=%u,%u\n",frame,ram(0x140),line(),*(uint16*)(vram+0xf806),*(uint16*)(vram+0xf800),ram(0x130)+128,ram(0x132)+128);exit(13);}}early_commit=0;}
 if(m==89&&ram(0xc4)==1){assert(mouse_busy);mouse_busy=0;mouse_packets++;assert(mouse_attempt_reads<=129);if(mouse_attempt_reads>mouse_max_reads)mouse_max_reads=mouse_attempt_reads;double duration=now()-mouse_begin;if(duration>mouse_max_duration)mouse_max_duration=duration;unsigned at=line();assert(at<224&&!(at>=92&&at<116));if(at>mouse_last_line)mouse_last_line=at;}
if(m==66)prepare_check();if(m==67)finish_check();
 if(m==65&&(page==1||page==3)&&!loading){unsigned p=page==3,c=ram(0x104);assert(c<11);double t=now();for(unsigned other=0;other<11;other++)if(other!=c)last_commit[p][other]=0;if(last_commit[p][c]){cadence[p][c]+=t-last_commit[p][c];views[p][c]++;}last_commit[p][c]=t;}
 if(m==60&&!loading&&ram(0x110)!=last_focus){last_focus=ram(0x110);focus_pending=1;focus_begin=now();}
 if(m==69){double t=now();if(last_poll&&t-last_poll>poll_max)poll_max=t-last_poll;last_poll=t;}
 if(m==73&&focus_pending){double d=now()-focus_begin;if(d>focus_max)focus_max=d;focus_pending=0;}
}
static void mouse_io_check(unsigned a){if((a&0xffffff)==0xa10005&&ram(0xc4)==4){assert(progress_busy&&line()<224&&!(status&8));}if(!progress_only&&(a&0xffffff)==0xa10005&&ram(0xc4)==1&&ram(0x100)==0xca12&&mouse_packets){unsigned at=line();assert(mouse_busy&&at<224&&!(at>=92&&at<116));unsigned sr=m68k_get_reg(M68K_REG_SR)&0x700;if(sr!=(mouse_top?0x400:0)){if(sr==0x700&&!mouse_top&&result_teardown&&ram(0x142)&&!(reg[1]&64))mouse_masked_black_packets++;else{printf("MOUSE MASK frame=%u PC=%x line=%u SR=%x top=%u page=%u loading=%u reg1=%x marker=%u\n",frame,m68k_get_reg(M68K_REG_PC),at,sr,mouse_top,ram(0x140),ram(0x142),reg[1],last_marker);exit(17);}}}}
static unsigned ir(unsigned a){mouse_io_check(a);unsigned value=read_io8(a);if((a&0xffffff)==0xa10005&&mouse_busy){mouse_reads++;mouse_attempt_reads++;if(mouse_stall>=0&&mouse_nibble==mouse_stall)value=(value&~0x10)|((mouse_phase&0x20)?0:0x10);}return value;}
static void iw(unsigned a,unsigned d){mouse_io_check(a);if((a&0xffffff)==0xa10005&&mouse_busy){mouse_writes++;if(d!=0x60){mouse_nibble++;mouse_phase=d;}}write_io8(a,d);}
static unsigned vr(unsigned a){if((a&0xfffffc)==0xc00004)pending=0;return read_vdp(a);}
static void vw(unsigned a,unsigned d){
 if(progress_only&&ram(0xc4)!=4){write_vdp(a,d);return;}
 unsigned dma=0,start=0,actual_address=ctrl_address,actual_code=ctrl_code,trace_bytes=0,trace_dest=0;
 if((a&0xfffffc)==0xc00004){
  if((d&0xc000)==0x8000){pending=0;if((d>>8)==0x81&&!(d&64)){common_valid=0;if((ram(0x140)==1||ram(0x140)==3)&&ram(0x104)!=ram(0x106))intra_blackouts++;if(ram(0x140)==2&&ram(0x144)!=ram(0x148))intra_blackouts++;memset(last_commit,0,sizeof(last_commit));focus_pending=0;}if((d>>8)==0x9c)marker(d&255);}
  else if(!pending){first=d;pending=1;}
  else{pending=0;ctrl_code=((first>>14)&3)|((d>>2)&0x3c);ctrl_address=(first&0x3fff)|((d&3)<<14);
   if((d&0x80)&&(reg[1]&16)){if(reg[1]&64){dma=1;active_dma++;start=line();trace_bytes=((reg[20]<<8)|reg[19])*2;trace_dest=ctrl_address;if(!(start>=224&&(status&8))){printf("ACTIVE DMA frame=%u line=%u dest=%x bytes=%u marker=%u page=%u loading=%u\n",frame,start,trace_dest,trace_bytes,last_marker,ram(0x140),ram(0x142));exit(12);}}else black_dma++;}}
 }
 if ((a&0xfffffc)==0xc00000 && (actual_code&15)==1 && actual_address==0xfc00)
  replay_cursor_limit = (*(uint16_t*)(vram+0xfc00)>=139 && d>=139) ? 8 : 6;
 write_vdp(a,d);
 if ((a&0xfffffc)==0xc00000 && ((actual_code&15)==1 || (actual_code&15)==3) &&
     ram(0xc4)==2 && ui_debug(0)) {
  unsigned at=line();
  assert(!(reg[12]&1)); /* H32 viewport and overlay */
  if(actual_address>=0xfc00 && actual_address<0xfc08 && at<=6 && !(status&8)){
   pause_cursor_words++;
   if(at>pause_cursor_last_line)pause_cursor_last_line=at;
  }else{
   assert((status&8) && at>=224);
   pause_words++;
   if(at>pause_last_line)pause_last_line=at;
  }
 }
 if ((a&0xfffffc)==0xc00000 && (actual_code&15)==1 &&
     ram(0xc4)==2 && (reg[1]&64) && ui_debug(20)) {
  unsigned at=line();
  if (!((status&8) && at>=224 && !(reg[12]&1))) {
   printf("REPLAY TIMING frame=%u line=%u status=%x mode=%x dest=%x\n",frame,at,status,reg[12],actual_address);
   abort();
  }
  replay_words++;
  if(at>replay_last_line)replay_last_line=at;
 }
 if ((a&0xfffffc)==0xc00000 && (actual_code&15)==1 && (reg[1]&64) &&
     ram(0xc4)==2 && ui_debug(17)==1 && (actual_address>=0xfc00 && actual_address<0xfc08) &&
     !(status&8)) {
  unsigned at=line();
  if (at>replay_cursor_limit) {
   printf("LATE REPLAY CURSOR frame=%u line=%u limit=%u\n",frame,at,replay_cursor_limit);
   abort();
  }
  replay_cursor_words++;
  if(at>replay_cursor_last_line)replay_cursor_last_line=at;
 }
 if((a&0xfffffc)==0xc00000&&((actual_code&15)==1||(actual_code&15)==5)&&(reg[1]&64)&&ram(0xc4)==4){if(!((status&8)&&line()>=224)){printf("PROGRESS LATE VRAM frame=%u line=%u hv=%04x status=%x dest=%x marker=%u\n",frame,line(),vdp_hvc_r(m68k.cycles),status,actual_address,last_marker);assert(0);}progress_words++;if(line()>progress_last_line)progress_last_line=line();}
 if(dma){unsigned end=line();if(frame>=trace_start)printf("TRACE_DMA frame=%u start=%u end=%u dest=%04x bytes=%u time_ms=%.6f\n",frame,start,end,trace_dest,trace_bytes,now()*1000/master);if(dma_length||end<224){printf("DMA overrun frame=%u start=%u end=%u remaining=%u\n",frame,start,end,dma_length);exit(2);}if(end>max_dma_line)max_dma_line=end;unsigned margin=lines_per_frame-1-end;if(margin<dma_margin)dma_margin=margin;}
 if((a&0xfffffc)==0xc00000&&(actual_code&15)==1&&(reg[1]&64)&&ram(0xc4)==1&&line()<224){
 unsigned at=line(),valid=0;assert(early_commit);early_writes++;
 if(actual_address>=0xf800&&actual_address<0xf808){if(at>6){printf("LATE CURSOR frame=%u line=%u\n",frame,at);exit(9);}cursor_writes++;if(at>cursor_last_line)cursor_last_line=at;valid=1;}
 if((actual_address>=0xf808&&actual_address<0xf828)||(actual_address>=1412*32&&actual_address<1413*32)||(ram(0x140)==6&&actual_address>=5*32&&actual_address<6*32)||(ram(0x140)==9&&actual_address>=2020*32&&actual_address<2021*32)){assert(at<48);if(at>selector_last_line)selector_last_line=at;valid=1;}
 unsigned base=(reg[4]&7)<<13;for(unsigned bank=0;bank<2;bank++)for(unsigned row=22;row<25;row++){unsigned begin=(bank?0xa000:0xe000)+row*128+56;if(actual_address>=begin&&actual_address<begin+24){assert(at<174);if(at>manual_last_line)manual_last_line=at;valid=1;}}(void)base;
 if(!valid){printf("UNSAFE EARLY WRITE frame=%u line=%u address=%x\n",frame,at,actual_address);exit(8);}
 }
 if((a&0xfffffc)==0xc00000&&(actual_code&15)==1&&(reg[1]&64)&&ram(0xc4)==1&&ram(0x140)==2&&actual_address>=0xc000&&actual_address<0xd000){unsigned at=line();assert(at>=224);if(at<opponent_commit_first)opponent_commit_first=at;if(at>opponent_commit_last)opponent_commit_last=at;opponent_commit_words++;}
 if((a&0xfffffc)==0xc00000&&(actual_code&15)==1)ctrl_address=(ctrl_address+reg[15])&65535;
 if((a&0xfffffc)==0xc00000&&(ctrl_code&15)==3){unsigned hv=vdp_hvc_r(m68k.cycles);if((reg[1]&64)&&line()<224){unsigned h=hv&255;cram_count++;if((ram(0x140)==6?((hv>>8)<31||(hv>>8)>96||(((hv>>8)&15)!=0&&((hv>>8)&15)!=15)):((hv>>8)<103||(hv>>8)>112))||h<0xa5){irq_bad++;if(irq_bad<8)printf("Bad CRAM frame=%u slot=%u HV=%04x\n",frame,ctrl_address/2,hv);}if(ram(0x140)==6)assert(ctrl_address/2<32);else assert(ctrl_address/2>=52&&ctrl_address/2<64);}ctrl_address=(ctrl_address+reg[15])&65535;}
}
static bool env(unsigned cmd,void *data){switch(cmd){case RETRO_ENVIRONMENT_GET_VARIABLE:{struct retro_variable*v=data;v->value=0;if(!strcmp(v->key,"genesis_plus_gx_region_detect")){v->value=region;return true;}return false;}case RETRO_ENVIRONMENT_GET_VARIABLE_UPDATE:*(bool*)data=false;return true;case RETRO_ENVIRONMENT_GET_CAN_DUPE:*(bool*)data=true;return true;case RETRO_ENVIRONMENT_SET_PIXEL_FORMAT:return true;case RETRO_ENVIRONMENT_GET_SYSTEM_DIRECTORY:case RETRO_ENVIRONMENT_GET_SAVE_DIRECTORY:*(const char**)data="work/play";return true;default:return false;}}
static void video(const void*d,unsigned w,unsigned h,size_t p){(void)d;(void)w;(void)h;(void)p;}
static void sample(int16_t l,int16_t r){(void)l;(void)r;}static size_t audio(const int16_t*d,size_t n){(void)d;return n;}static void poll(void){}
static int16_t buttons(unsigned p,unsigned d,unsigned i,unsigned b){(void)i;if(p==1&&d==RETRO_DEVICE_MOUSE&&mouse_kind)return b==0?mx[frame]:b==1?my[frame]:b==2?mb[frame]&1:b==3?!!(mb[frame]&2):b==5?mouse_kind==2:0;return !p&&!!(mask[frame]&(1<<b));}
static void seed_test_scores(void){
 /* Same board as Core.seed_test_scores in the input frontend. */
 uint8_t bank[SAVE_SCORE_RECORD_BYTES]={0xa8,1};
 for(unsigned i=0;i<5;i++)bank[13+i*8]=i+1;
 uint32_t crc=0xffffffffu;
 for(unsigned i=1;i<sizeof(bank);i++){
  if(i==10||i==11)continue;
  crc^=bank[i];
  for(unsigned bit=0;bit<8;bit++)crc=(crc>>1)^(0xedb88320u&-(crc&1u));
 }
 crc=~crc;bank[10]=crc>>8;bank[11]=crc;
 uint8_t *save=retro_get_memory_data(RETRO_MEMORY_SAVE_RAM);assert(save);
 static const char tag[]=SAVE_LAYOUT_TAG;
 for(unsigned i=0;i<SAVE_LAYOUT_TAG_BYTES;i++)save[2*(SAVE_LAYOUT_TAG_OFFSET+i)+1]=tag[i];
 for(unsigned track=0;track<SAVE_SCORE_STOCK_TRACKS;track++)for(unsigned i=0;i<sizeof(bank);i++)
  save[2*(SAVE_SCORES_START+SAVE_SCORE_RECORD_BYTES*track+i)+1]=bank[i];
}
int main(int argc,char**argv){
 progress_only=getenv("H40_PROGRESS_ONLY")!=NULL;
 if(getenv("H40_SVP_HANDOFF_AUDIT")){
  handoff_log=fopen(getenv("H40_SVP_HANDOFF_AUDIT"),"w");assert(handoff_log);
  setvbuf(handoff_log,0,_IOLBF,0);
  const char *frames=getenv("H40_SVP_HANDOFF_FRAMES");assert(frames);handoff_frames=fopen(frames,"w");assert(handoff_frames);
  const char *poison=getenv("H40_SVP_HANDOFF_POISON");handoff_poison=poison?atoi(poison):0;assert(handoff_poison<=3);
 }
 assert(argc==6);if(getenv("H40_TRANSITION_TRACE"))trace_start=atoi(getenv("H40_TRANSITION_TRACE"));if(getenv("H40_MOUSE_STALL")){mouse_stall=atoi(getenv("H40_MOUSE_STALL"));assert(mouse_stall>=0&&mouse_stall<9);}setvbuf(stdout,0,_IONBF,0);region=!strcmp(argv[2],"pal")?"pal":"ntsc-u";master=!strcmp(argv[2],"pal")?53203424:53693175;mouse_kind=atoi(argv[5]);
 FILE*f=fopen(argv[3],"r");assert(f);unsigned count=0;while(count<30000&&fscanf(f,"%u %d %d %d",mask+count,mx+count,my+count,mb+count)==4)count++;fclose(f);assert(count);
 f=fopen(argv[1],"rb");assert(f);fseek(f,0,SEEK_END);size_t n=ftell(f);rewind(f);void*rom=malloc(n);assert(fread(rom,1,n,f)==n);fclose(f);rom_bytes=rom;
 unsigned debug=(rom_word(0x3047)<<16)|rom_word(0x3048);
 if (debug>=0xff0100 && debug<0xffe000) ui_debug_address=debug;
 const char *cars[]={"ANSX","AUDI","COUN","FGTO","JAGU","LANC","LM02","P962","PC04","PMIN","VETT"};for(unsigned i=0;i<11;i++)for(unsigned manual=0;manual<2;manual++){char path[1024];snprintf(path,sizeof(path),"%s/%s%s.raw",argv[4],cars[i],manual?"-manual":"");FILE*g=fopen(path,"rb");assert(g&&fread(gold_ui[i][manual],1,17920,g)==17920);fclose(g);}

 retro_set_environment(env);retro_set_video_refresh(video);retro_set_audio_sample(sample);retro_set_audio_sample_batch(audio);retro_set_input_poll(poll);retro_set_input_state(buttons);retro_init();struct retro_game_info game={argv[1],rom,n,0};assert(retro_load_game(&game));if(mouse_kind){retro_set_controller_port_device(0,RETRO_DEVICE_JOYPAD);retro_set_controller_port_device(1,RETRO_DEVICE_MOUSE);retro_reset();}
 if(getenv("H40_SEED_TEST_SCORES"))seed_test_scores();
 read_io8=m68k.memory_map[0xa1].read8;write_io8=m68k.memory_map[0xa1].write8;m68k.memory_map[0xa1].read8=ir;m68k.memory_map[0xa1].write8=iw;
 write_io16=m68k.memory_map[0xa1].write16;m68k.memory_map[0xa1].write16=i16;
 write_vdp=m68k.memory_map[0xc0].write16;read_vdp=m68k.memory_map[0xc0].read16;m68k.memory_map[0xc0].write16=vw;m68k.memory_map[0xc0].read16=vr;
 const char *events=getenv("H40_RESULT_EVENTS");if(events){FILE *e=fopen(events,"r");assert(e);while(event_count<1024&&fscanf(e,"%u %x %x",event_frame+event_count,event_address+event_count,event_value+event_count)==3){assert(event_address[event_count]>=0xff0000&&!(event_address[event_count]&1)&&event_value[event_count]<=65535);event_count++;}assert(feof(e));fclose(e);}
 for(frame=0;frame<count;frame++){
  while(event_at<event_count&&event_frame[event_at]==frame){*(uint16*)(work_ram+(event_address[event_at]&65535))=event_value[event_at];event_at++;}
  page=ram(0x140);loading=ram(0x142);if(ram(0xc4)!=1){last_poll=0;mouse_last=0;}
  unsigned packets_before=mouse_packets;cram_at_frame=cram_count;retro_run();
  if(!progress_only){
  if(ram(0xc4)==1&&!result_teardown&&page==ram(0x140)&&!loading&&!ram(0x142)&&(reg[1]&64)){unsigned packets=mouse_packets-packets_before;assert(packets<=1);if(packets!=1){if(mouse_missed_refreshes<8)printf("MISSED MOUSE frame=%u PC=%x marker=%u phase=%u\n",frame,m68k_get_reg(M68K_REG_PC),last_marker,ram(0x102));mouse_missed_refreshes++;}mouse_refresh_checks++;}if(page==3&&!loading&&ram(0x140)==3&&!ram(0x142)&&(reg[1]&64)){if(cram_count-cram_at_frame!=12){printf("Incomplete portrait palette frame=%u writes=%u\n",frame,cram_count-cram_at_frame);return 7;}portrait_frames++;}if(ram(0)==0x4641){printf("FATAL frame=%u PC=%x marker=%u SSP=%x XST=%x\n",frame,m68k_get_reg(M68K_REG_PC),last_marker,svp->ssp1601.gr[6].byte.h,svp->ssp1601.gr[11].byte.h);return 3;}if(ram(0xc4)==1&&ram(0x100)==0xca12){assert(!ram(0x114));if(zram[0x1e00]==0x4d&&!zram[0x1e03])assert(!zram[0x1e08]);if(ram(0x142)){black_frames++;if(reg[1]&64)visible_loads++;}else if(reg[1]&64){unsigned ink=*(uint16*)(vram+(ram(0x140)==6?5:ram(0x140)==9?2020:1412)*32)>>12;if(ink!=4&&ink!=8){printf("INVALID SELECTOR frame=%u mode=%u page=%u load=%u reg1=%x ink=%u\n",frame,ram(0xc4),ram(0x140),ram(0x142),reg[1],ink);return 4;}selector_checks++;if(ram(0x140)==1||ram(0x140)==3)check_bottom();}}
  }
  if(progress_active){assert(ram(0xc4)==4&&zram[0x1e00]==0x53&&!zram[0x1e04]);}
  if(progress_shaking){assert(ram(0x158)==progress_shake_x);unsigned delta=(ram(0x15a)-progress_shake_y)&1023;assert(delta==0||delta==3||delta==1021);if(delta==1021)progress_shake_positions|=1;if(delta==3)progress_shake_positions|=2;}
  handoff_frame();
 }
 assert(!mouse_missed_refreshes);
 if(progress_only)assert(!progress_active&&(!progress_phases||progress_words));
 if(handoff_log){fclose(handoff_log);fclose(handoff_frames);printf("SVP HANDOFF owners=%u poison=%u masked_black_io=%u\n",handoff_count,handoff_poison,mouse_masked_black_packets);}
 result_text_finish();printf("RESULT TEXT batches=%u cache_resets=%u cache_collections=%u\n",result_text_checks,result_cache_resets,result_cache_collections);
 printf("PROGRESS phases=%u polls=%u words=%u last_line=%u max_gap_ms=%.6f duration_ms=%.6f\n",progress_phases,progress_polls,progress_words,progress_last_line,progress_gap*1000/master,progress_duration*1000/master);
 printf("EARLY writes=%u cursor_words=%u cursor_last=%u selector_last=%u manual_last=%u\n",early_writes,cursor_writes,cursor_last_line,selector_last_line,manual_last_line);
 printf("MOUSE refresh_checks=%u missed_refreshes=%u packets=%u reads=%u writes=%u first_line=%u last_line=%u max_duration_ms=%.6f max_gap_ms=%.6f\n",mouse_refresh_checks,mouse_missed_refreshes,mouse_packets,mouse_reads,mouse_writes,mouse_first_line,mouse_last_line,mouse_max_duration*1000/master,mouse_max_gap*1000/master);
 printf("VALIDATION ui_checks=%u decoder_checks=%u map_checks=%u intra_blackouts=%u\n",ui_checks,decode_checks,map_checks,intra_blackouts);assert(!intra_blackouts);
 printf("END PC=%x marker=%u SSP=%x XST=%x pending=%u\n",m68k_get_reg(M68K_REG_PC),last_marker,svp->ssp1601.gr[6].byte.h,svp->ssp1601.gr[11].byte.h,*(uint16*)(svp->dram+0xf910*2));
 printf("{\"replay_words\":%u,\"replay_last_line\":%u,\"replay_cursor_words\":%u,\"replay_cursor_last_line\":%u,",
        replay_words,replay_last_line,replay_cursor_words,replay_cursor_last_line);
 printf("\"pause_words\":%u,\"pause_last_line\":%u,\"pause_cursor_words\":%u,\"pause_cursor_last_line\":%u,",pause_words,pause_last_line,pause_cursor_words,pause_cursor_last_line);
 printf("\"progress_crashes\":%u,\"progress_shake_ms\":%.6f,",progress_crashes,progress_shake_duration*1000/master);
 printf("\"progress_phases\":%u,\"progress_polls\":%u,\"progress_vdp_words\":%u,\"progress_last_vram_line\":%u,\"progress_max_poll_gap_ms\":%.6f,\"progress_max_packet_ms\":%.6f,",progress_phases,progress_polls,progress_words,progress_last_line,progress_gap*1000/master,progress_duration*1000/master);
 printf("\"cache_resets_verified\":%u,\"cache_collections_verified\":%u,\"result_text_batches\":%u,\"opponent_commit_first_line\":%u,\"opponent_commit_last_line\":%u,\"opponent_commit_words\":%u,\"early_writes\":%u,\"early_cursor_words\":%u,\"early_cursor_last_line\":%u,\"early_selector_last_line\":%u,\"early_manual_last_line\":%u,\"mouse_stall_phase\":%d,\"mouse_max_reads_per_packet\":%u,\"mouse_refresh_checks\":%u,\"mouse_missed_refreshes\":%u,\"mouse_packets\":%u,\"mouse_reads\":%u,\"mouse_writes\":%u,\"mouse_first_line\":%u,\"mouse_last_line\":%u,\"mouse_max_duration_ms\":%.6f,\"mouse_max_gap_ms\":%.6f,",result_cache_resets,result_cache_collections,result_text_checks,opponent_commit_first,opponent_commit_last,opponent_commit_words,early_writes,cursor_writes,cursor_last_line,selector_last_line,manual_last_line,mouse_stall,mouse_max_reads,mouse_refresh_checks,mouse_missed_refreshes,mouse_packets,mouse_reads,mouse_writes,mouse_first_line,mouse_last_line,mouse_max_duration*1000/master,mouse_max_gap*1000/master);
 printf("\"passed\":%s,\"frames\":%u,\"active_dma\":%u,\"black_dma\":%u,\"dma_latest_line\":%u,\"dma_margin_lines\":%u,\"cram_writes\":%u,\"bad_cram_writes\":%u,\"selector_checks\":%u,\"black_load_frames\":%u,\"max_poll_gap_ms\":%.6f,\"max_focus_sat_ms\":%.6f,\"cars\":[",irq_bad?"false":"true",frame,active_dma,black_dma,max_dma_line,dma_margin,cram_count,irq_bad,selector_checks,black_frames,poll_max*1000/master,focus_max*1000/master);
 for(unsigned p=0;p<2;p++)for(unsigned c=0;c<11;c++)printf("%s{\"opponent_mode\":%u,\"car\":%u,\"frames\":%u,\"fps\":%.6f}",p||c?",":"",p,c,views[p][c],cadence[p][c]?views[p][c]*master/cadence[p][c]:0);printf("]}\n");retro_unload_game();retro_deinit();free(rom);return irq_bad?1:0;
}
