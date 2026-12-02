/* Actual 68000/VDP/input/SRAM integration. Captures only emulator output. */
#include "shared.h"
#include "libretro.h"
#include <stdbool.h>
#include <stdint.h>
typedef struct {unsigned pad,address,value,width,mouse,x,y;} Step;
static Step steps[512];static unsigned step_count,step_index,pressed_pad,mouse_buttons;
static unsigned editor_at,active_at,frames_at,input_at,menu_input_at,redraw_at,error_at;
static unsigned buffered_at,press_sample_start,press_step=0xffffffffU;
static unsigned release_left,release_start,age,video_format,mouse_x,mouse_y;
static bool mouse_move;static const char *region;
static uint8_t last_video[640*576*4];static unsigned last_w,last_h;
static unsigned race_state,race_limit,race_tick,race_records;
static FILE *race_output;
static unsigned refresh_index,blackout_count,blackout_open,blackout_steps[512];
static double blackout_begin,blackout_ms[512];
static unsigned render_count,render_steps[512],batch_count,unsafe_batches,batch_open;
static unsigned render_start_frame,render_start_line,render_start_step,render_commits,render_advances[512],render_batches[512],render_lines[512],render_inputs[512];
static unsigned menu_patch_count,menu_patch_frame,unsafe_menu_patches;static double menu_patch_begin,max_menu_patch_ms;
static double render_begin,render_ms[512],batch_begin,max_batch_ms;
static double prepare_ms[512];static unsigned prepare_lines[512];
static void (*original_write)(unsigned,unsigned),(*original_io_write)(unsigned,unsigned);
static unsigned editor_svp_commands;
static unsigned unsafe_svp_commands,verified_svp_jobs,svp_kind,svp_count,svp_request,svp_kind_jobs[3];
static bool svp_pending;
static uint16_t svp_before[65536];
static const uint8_t *input_rom;static size_t input_rom_bytes;
static double svp_begin,svp_elapsed,svp_kind_max[3],render_svp_begin,render_svp_ms[512];
static unsigned render_svp_start,render_svp_jobs[512],render_help_cached[512];
static unsigned help_plan_word=0xfa00;
static uint16_t help_plan_saved[448];static bool help_plan_ready;
static unsigned help_plan_preserved_renders;
static double help_phases[512][5];
static unsigned (*original_io_read)(unsigned);
static unsigned dram_word(unsigned at){return *(uint16 *)(svp->dram+at*2);}
static unsigned rom_word(unsigned at){if(at*2+1>=input_rom_bytes)exit(10);return input_rom[at*2]*256+input_rom[at*2+1];}
static void svp_verify(void) {
    if(svp_kind==0) {
        for(unsigned i=0;i<1792;i++)if(dram_word(0xee00+i)!=svp_before[i])exit(11);
        for(unsigned i=0;i<640;i++)if(dram_word(0xf500+i)!=svp_before[0xe200+i])exit(12);
    } else if(svp_kind==1) {
        uint16_t counts[640];memcpy(counts,svp_before+0xe200,sizeof(counts));
        unsigned base=svp_before[0xf9e2];
        for(unsigned y=0;y<16;y++)for(unsigned x=0;x<28;x++) {
            unsigned i=y*28+x,at=(y+7)*64+x+6,a=svp_before[at],b=svp_before[help_plan_word+i];
            if(dram_word(at)!=b||dram_word(at+1792))exit(13);
            unsigned old=(a&2047)-base,next=(b&2047)-base;
            if(old<640){if(!counts[old])exit(14);counts[old]--;}if(next<640)counts[next]++;
            if(dram_word(0xe600+i*2)!=a||dram_word(0xe601+i*2)!=b)exit(15);
        }
        unsigned title=svp_before[0xf9e3]|((svp_before[0xf9e4]&15)<<16);
        for(unsigned y=0;y<3;y++)for(unsigned x=0;x<14;x++) {
            unsigned i=448+y*14+x,at=(y+3)*64+x+24,a=svp_before[at],b=rom_word(title+y*40+x)|0x6000;
            if(dram_word(at)!=b)exit(13);
            unsigned old=(a&2047)-base,next=(b&2047)-base;
            if(old<640){if(!counts[old])exit(14);counts[old]--;}if(next<640)counts[next]++;
            if(dram_word(0xe600+i*2)!=a||dram_word(0xe601+i*2)!=b)exit(15);
        }
        for(unsigned i=0;i<640;i++)if(dram_word(0xe200+i)!=counts[i])exit(16);
    } else {
        for(unsigned tile=0;tile<svp_count;tile++) {
            unsigned source=svp_before[0xe600+tile*2]|((svp_before[0xe601+tile*2]&15)<<16),mask=rom_word(source++),previous[2]={0,0};
            for(unsigned i=0;i<16;i++){if(mask&(0x8000>>i))previous[i&1]=rom_word(source++);if(dram_word(0xdc00+tile*16+i)!=previous[i&1]){printf("SVP tile mismatch tile=%u word=%u mask=%x ROM=%x got=%x expected=%x\n",tile,i,mask,source,dram_word(0xdc00+tile*16+i),previous[i&1]);exit(17);}}
        }
    }
    for(unsigned i=0;i<65536;i++) {
        bool allowed=svp_kind==0?(i>=0xee00&&i<0xf780):svp_kind==2?(i>=0xdc00&&i<0xdc00+svp_count*16):
            ((i>=0xe200&&i<0xe480)||(i>=0xe600&&i<0xe9d4)||(i<3584&&(i%1792)/64>=7&&(i%1792)/64<23&&(i%64)>=6&&(i%64)<34)||(i<1792&&i/64>=3&&i/64<6&&i%64>=24&&i%64<38));
        if(!allowed&&dram_word(i)!=svp_before[i]){printf("Unexpected SVP write %x kind %u\n",i,svp_kind);exit(18);}
    }
    double now=refresh_index*(double)lines_per_frame*3420+m68k.cycles;
    double ms=(now-svp_begin)*1000/(!strcmp(region,"pal")?53203424:53693175);
    svp_elapsed+=ms;if(ms>svp_kind_max[svp_kind])svp_kind_max[svp_kind]=ms;
    svp_kind_jobs[svp_kind]++;verified_svp_jobs++;svp_pending=false;
}
static unsigned observe_io_read(unsigned address) {
    unsigned value=original_io_read(address);
    if(svp_pending&&(address&0xfffffe)==0xa15000){if(value!=svp_request)exit(19);svp_verify();}
    return value;
}
static unsigned baked_at[3],baked_start[3],baked_counts[512][3];
static unsigned input_first[512],input_complete[512],input_visible[512],tap_frame;
static bool one_refresh,render_open;
static const char *render_dump_prefix;
static void dump(const char *prefix);
static void observe_io(unsigned address,unsigned data);
static unsigned byte(unsigned a){return READ_BYTE(work_ram,a&65535);}
static unsigned word(unsigned a){return (byte(a)<<8)|byte(a+1);}
static void observe_write(unsigned address,unsigned data) {
    if(address==0xc00004&&(data==0x9c76||data==0x9c77)) {
        double now=refresh_index*(double)lines_per_frame*3420+m68k.cycles;
        if(data==0x9c76){menu_patch_begin=now;menu_patch_frame=refresh_index;if(v_counter<224)unsafe_menu_patches++;}
        else {double ms=(now-menu_patch_begin)*1000/(!strcmp(region,"pal")?53203424:53693175);if(ms>max_menu_patch_ms)max_menu_patch_ms=ms;menu_patch_count++;if(v_counter<224||refresh_index!=menu_patch_frame)unsafe_menu_patches++;}
    }
    if(address==0xc00004&&word(active_at)) {
        double now=refresh_index*(double)lines_per_frame*3420+m68k.cycles,hz=!strcmp(region,"pal")?53203424:53693175;
        if(data==0x9c70){render_open=true;render_svp_begin=svp_elapsed;render_svp_start=verified_svp_jobs;render_help_cached[render_count]=0;render_begin=now;render_start_frame=refresh_index;render_start_line=v_counter;render_start_step=step_index;render_commits=0;for(unsigned i=0;i<3;i++)baked_start[i]=baked_at[i]?word(baked_at[i]):0;}
        if(data==0x9c7b||data==0x9c7c){render_help_cached[render_count]=data==0x9c7b?1:2;help_phases[render_count][1]=(now-render_begin)*1000/hz;}
        if(data==0x9c7d)help_phases[render_count][0]=(now-render_begin)*1000/hz;
        if(data==0x9c7e)help_phases[render_count][2]=(now-render_begin)*1000/hz;
        if(data==0x9c7f)help_phases[render_count][3]=(now-render_begin)*1000/hz;
        if(data==0x9c79)help_phases[render_count][4]=(now-render_begin)*1000/hz;
        if(data==0x9c71&&render_count<512){
            render_svp_ms[render_count]=svp_elapsed-render_svp_begin;render_svp_jobs[render_count]=verified_svp_jobs-render_svp_start;
            if(help_plan_word==0xfa00) {
                if(render_help_cached[render_count]==2){for(unsigned i=0;i<448;i++)help_plan_saved[i]=dram_word(help_plan_word+i);help_plan_ready=true;}
                else if(help_plan_ready){for(unsigned i=0;i<448;i++)if(help_plan_saved[i]!=dram_word(help_plan_word+i))exit(20);help_plan_preserved_renders++;}
            }
        }
        if(data==0x9c7a&&!render_commits&&render_count<512){prepare_ms[render_count]=(now-render_begin)*1000/hz;prepare_lines[render_count]=v_counter;}
        if(data==0x9c71&&render_count<512){render_open=false;for(unsigned i=0;i<3;i++)baked_counts[render_count][i]=baked_at[i]?(word(baked_at[i])-baked_start[i])&65535:0;if(render_start_step<512)input_visible[render_start_step]=refresh_index+1;render_ms[render_count]=(now-render_begin)*1000/hz;render_steps[render_count]=step_index;render_advances[render_count]=refresh_index-render_start_frame;render_batches[render_count]=render_commits;render_inputs[render_count]=render_start_step;render_lines[render_count++]=render_start_line;}
        if(data==0x9c71&&render_dump_prefix){char path[1024];snprintf(path,sizeof(path),"%s-render-%03u",render_dump_prefix,render_count);dump(path);}
        if(data==0x9c72&&(reg[1]&64)){batch_begin=now;batch_open=1;if(v_counter<224)unsafe_batches++;}
        if(data==0x9c73&&batch_open){double ms=(now-batch_begin)*1000/hz;if(ms>max_batch_ms)max_batch_ms=ms;batch_count++;render_commits++;batch_open=0;if(v_counter<224)unsafe_batches++;}
    }
    if(address==0xc00004&&(data&0xff00)==0x8100&&(word(active_at)||(!race_limit&&step_count>1&&steps[1].address!=active_at&&step_index>0))) {
        double now=refresh_index*(double)lines_per_frame*3420+m68k.cycles;
        if((reg[1]&64)&&!(data&64)){blackout_begin=now;blackout_open=1;}
        if(blackout_open&&(data&64)) {
            if(blackout_count<512){blackout_ms[blackout_count]=(now-blackout_begin)*1000/(!strcmp(region,"pal")?53203424:53693175);blackout_steps[blackout_count++]=step_index;}
            blackout_open=0;
        }
    }
    original_write(address,data);
    if(address==0xc00004&&data==0x9c1f&&race_output) {
        race_tick=word(race_state+320);
        if(race_tick<=race_limit) {
            for(unsigned i=0;i<1120;i++)fputc(byte(race_state+i),race_output);
            race_records++;
        }
        osd_input_update();
    }
}
static void observe_io(unsigned address,unsigned data) {
    if(word(active_at)&&(address&0xfffffe)==0xa15000) {
        editor_svp_commands++;svp_kind=dram_word(0xf9e0);svp_count=dram_word(0xf9e1);
        if((data&0xf000)!=0x5000||svp_kind>2||svp_pending||(svp_kind==2&&(!svp_count||svp_count>64))){unsafe_svp_commands++;exit(20);}
        memcpy(svp_before,svp->dram,sizeof(svp_before));svp_pending=true;svp_request=data;
        svp_begin=refresh_index*(double)lines_per_frame*3420+m68k.cycles;
    }
    original_io_write(address,data);
}
static bool environment(unsigned cmd,void *data) {
    if(cmd==RETRO_ENVIRONMENT_GET_SYSTEM_DIRECTORY||cmd==RETRO_ENVIRONMENT_GET_SAVE_DIRECTORY||cmd==RETRO_ENVIRONMENT_GET_CORE_ASSETS_DIRECTORY){*(const char **)data="/tmp";return true;}
    if(cmd==RETRO_ENVIRONMENT_GET_VARIABLE){struct retro_variable *v=data;v->value=!strcmp(v->key,"genesis_plus_gx_region_detect")?region:NULL;return v->value!=NULL;}
    if(cmd==RETRO_ENVIRONMENT_GET_VARIABLE_UPDATE){*(bool *)data=false;return true;}
    if(cmd==RETRO_ENVIRONMENT_GET_CAN_DUPE){*(bool *)data=true;return true;}
    if(cmd==RETRO_ENVIRONMENT_SET_PIXEL_FORMAT){video_format=*(unsigned *)data;return true;}
    return false;
}
static void video(const void *pixels,unsigned w,unsigned h,size_t pitch) {
    if(!pixels||w>640||h>576)return;last_w=w;last_h=h;
    for(unsigned y=0;y<h;y++)for(unsigned x=0;x<w;x++) {
        unsigned r,g,b;
        if(video_format==RETRO_PIXEL_FORMAT_XRGB8888){uint32_t p=((const uint32_t *)((const char *)pixels+y*pitch))[x];r=p>>16&255;g=p>>8&255;b=p&255;}
        else {uint16_t p=((const uint16_t *)((const char *)pixels+y*pitch))[x];
            if(video_format==RETRO_PIXEL_FORMAT_RGB565){r=(p>>11&31)*255/31;g=(p>>5&63)*255/63;b=(p&31)*255/31;}
            else {r=(p>>10&31)*255/31;g=(p>>5&31)*255/31;b=(p&31)*255/31;}}
        unsigned at=(y*w+x)*3;last_video[at]=r;last_video[at+1]=g;last_video[at+2]=b;
    }
}
static void audio(int16_t a,int16_t b){(void)a;(void)b;}
static size_t batch(const int16_t *p,size_t n){(void)p;return n;}
static void poll(void){}
static int16_t controls(unsigned port,unsigned device,unsigned index,unsigned id) {
    (void)index;
    if(port==0&&device==RETRO_DEVICE_JOYPAD) {
        unsigned pad=pressed_pad;
        if(race_limit&&step_index==step_count)pad=64|(race_tick>=20&&race_tick<40?4:race_tick>=40&&race_tick<60?8:0);
        unsigned bit= id==RETRO_DEVICE_ID_JOYPAD_UP?1:id==RETRO_DEVICE_ID_JOYPAD_DOWN?2:
            id==RETRO_DEVICE_ID_JOYPAD_LEFT?4:id==RETRO_DEVICE_ID_JOYPAD_RIGHT?8:
            id==RETRO_DEVICE_ID_JOYPAD_B?16:id==RETRO_DEVICE_ID_JOYPAD_A?32:
            id==RETRO_DEVICE_ID_JOYPAD_Y?64:id==RETRO_DEVICE_ID_JOYPAD_START?128:0;
        return !!(pad&bit);
    }
    if(port!=1||device!=RETRO_DEVICE_MOUSE)return 0;
    unsigned ui=word(active_at)?input_at:menu_input_at;
    if(id==RETRO_DEVICE_ID_MOUSE_X)return mouse_move?(int)mouse_x-(short)word(ui+14):0;
    if(id==RETRO_DEVICE_ID_MOUSE_Y)return mouse_move?(int)mouse_y-(short)word(ui+16):0;
    if(id==RETRO_DEVICE_ID_MOUSE_LEFT)return mouse_buttons&1;
    if(id==RETRO_DEVICE_ID_MOUSE_RIGHT)return !!(mouse_buttons&2);
    return 0;
}
static void dump(const char *prefix) {
    char path[1024];snprintf(path,sizeof(path),"%s.vram",prefix);FILE *f=fopen(path,"wb");if(!f)exit(2);
    for(unsigned at=0;at<65536;at+=2){unsigned v=*(uint16 *)(vram+at);fputc(v>>8,f);fputc(v,f);}fclose(f);
    snprintf(path,sizeof(path),"%s.cram",prefix);f=fopen(path,"wb");for(unsigned at=0;at<128;at+=2){unsigned v=*(uint16 *)(cram+at);fputc(v>>8,f);fputc(v,f);}fclose(f);
    snprintf(path,sizeof(path),"%s.registers",prefix);f=fopen(path,"wb");fwrite(reg,1,32,f);fclose(f);
    snprintf(path,sizeof(path),"%s.ppm",prefix);f=fopen(path,"wb");fprintf(f,"P6\n%u %u\n255\n",last_w,last_h);fwrite(last_video,3,last_w*last_h,f);fclose(f);
    snprintf(path,sizeof(path),"%s.srm",prefix);f=fopen(path,"wb");fwrite(retro_get_memory_data(RETRO_MEMORY_SAVE_RAM),1,65536,f);fclose(f);
    snprintf(path,sizeof(path),"%s.track",prefix);f=fopen(path,"wb");for(unsigned i=0;i<1802;i++)fputc(byte(editor_at+i),f);fclose(f);
}
int main(int argc,char **argv) {
    if(argc!=8)return 2;region=!strcmp(argv[2],"pal")?"pal":"ntsc-u";
    FILE *f=fopen(argv[3],"r");if(!f)return 2;
    char line[1024];if(!fgets(line,sizeof(line),f)||sscanf(line,"%x %x %x %x %x %x %x %x %x %x %x",&editor_at,&active_at,&frames_at,&input_at,&menu_input_at,&redraw_at,&error_at,&buffered_at,&baked_at[0],&baked_at[1],&baked_at[2])<7)return 2;
    one_refresh=getenv("EDITOR_ONE_REFRESH")!=NULL;
    /* Frozen pre-persistence ROM used E000 inside the dialog arena. */
    if(getenv("EDITOR_LEGACY_HELP_PLAN"))help_plan_word=0xe000;
    if(getenv("EDITOR_RENDER_DUMPS"))render_dump_prefix=argv[4];
    while(step_count<512&&fgets(line,sizeof(line),f)) {
        if(sscanf(line,"%x %x %x %u %u %u %u",&steps[step_count].pad,&steps[step_count].address,&steps[step_count].value,&steps[step_count].width,&steps[step_count].mouse,&steps[step_count].x,&steps[step_count].y)!=7)return 2;step_count++;
    }
    fclose(f);f=fopen(argv[1],"rb");if(!f)return 2;fseek(f,0,SEEK_END);size_t n=ftell(f);fseek(f,0,SEEK_SET);void *rom=malloc(n);if(fread(rom,1,n,f)!=n)return 2;fclose(f);
    retro_set_environment(environment);retro_set_video_refresh(video);retro_set_audio_sample(audio);retro_set_audio_sample_batch(batch);
    input_rom=rom;input_rom_bytes=n;
    retro_set_input_poll(poll);retro_set_input_state(controls);retro_init();struct retro_game_info game={argv[1],rom,n,NULL};if(!retro_load_game(&game))return 2;
    retro_set_controller_port_device(0,RETRO_DEVICE_JOYPAD);retro_set_controller_port_device(1,atoi(argv[7])?RETRO_DEVICE_MOUSE:RETRO_DEVICE_NONE);retro_reset();
    original_write=m68k.memory_map[0xc0].write16;m68k.memory_map[0xc0].write16=observe_write;
    original_io_write=m68k.memory_map[0xa1].write16;m68k.memory_map[0xa1].write16=observe_io;
    original_io_read=m68k.memory_map[0xa1].read16;m68k.memory_map[0xa1].read16=observe_io_read;
    if(sscanf(argv[6],"race:%x:%u",&race_state,&race_limit)==2) {
        char path[1024];snprintf(path,sizeof(path),"%s.states",argv[4]);race_output=fopen(path,"wb");if(!race_output)return 2;
    }
    size_t save_size=retro_get_memory_size(RETRO_MEMORY_SAVE_RAM);
    if(strcmp(argv[5],"-")){f=fopen(argv[5],"rb");if(!f)return 2;fseek(f,0,SEEK_END);size_t saved=ftell(f);fseek(f,0,SEEK_SET);if(saved>save_size)return 2;memset(retro_get_memory_data(RETRO_MEMORY_SAVE_RAM),255,save_size);if(fread(retro_get_memory_data(RETRO_MEMORY_SAVE_RAM),1,saved,f)!=saved)return 2;fclose(f);}
    unsigned stable=0,frame;
    for(frame=0;frame<12000;frame++) {
        pressed_pad=mouse_buttons=0;mouse_move=false;
        if(release_left) {
            if(!word(active_at)||((word(frames_at)-release_start)&65535)>=2)release_left--;
        } else if(step_index<step_count&&(!one_refresh||press_step==step_index||(!word(redraw_at)&&!render_open))) {
            Step *s=steps+step_index;if(press_step!=step_index){press_step=step_index;press_sample_start=word(frames_at);tap_frame=frame;input_first[step_index]=frame+1;}
            if(one_refresh?frame==tap_frame:(!word(active_at)||((word(frames_at)-press_sample_start)&65535)<2))pressed_pad=s->pad;
            if(s->mouse) {
                /* GX replaces relative motion each refresh. Keep supplying
                   the remaining delta until the game's next mouse poll. */
                mouse_x=s->x;mouse_y=s->y;mouse_move=true;
                unsigned ui=word(active_at)?input_at:menu_input_at;
                if(age>2&&abs((short)word(ui+14)-(int)s->x)<3&&abs((short)word(ui+16)-(int)s->y)<3)mouse_buttons=s->mouse;
            }
        }
        refresh_index=frame;retro_run();
        if(word(error_at)){printf("Editor renderer error %u\n",word(error_at));break;}
        if(release_left)continue;
        if(step_index<step_count) {
            Step *s=steps+step_index;age++;
            unsigned value=s->width==1?byte(s->address):word(s->address);
            if(age>=2&&value==s->value){input_complete[step_index]=frame+1;step_index++;age=0;release_left=4;release_start=word(frames_at);}
        } else if((reg[1]&64)&&(!word(active_at)||!word(redraw_at))&&(!race_limit||race_tick>=race_limit)) {
            if(++stable==10)break;
        }
    }
    bool ok=step_index==step_count&&stable==10&&frame<12000;
    dump(argv[4]);
    if(race_output)fclose(race_output);
    printf("{\"passed\":%s,\"steps\":%u,\"completed\":%u,\"frames\":%u,\"editor_frames\":%u,\"sram_export_bytes\":%zu,\"mode_h40\":%s,\"width\":%u,\"height\":%u,\"race_records\":%u,\"blackouts\":[",ok?"true":"false",step_count,step_index,frame,word(frames_at),save_size,(reg[12]&1)?"true":"false",last_w,last_h,race_records);
    for(unsigned i=0;i<blackout_count;i++)printf("%s{\"step\":%u,\"ms\":%.3f}",i?",":"",blackout_steps[i],blackout_ms[i]);
    printf("],\"renders\":[");for(unsigned i=0;i<render_count;i++)printf("%s{\"step\":%u,\"input_step\":%u,\"ms\":%.3f,\"prepare_ms\":%.3f,\"prepare_line\":%u,\"refreshes_crossed\":%u,\"commits\":%u,\"start_line\":%u,\"baked_decodes\":%u,\"baked_misses\":%u,\"baked_hits\":%u,\"svp_jobs\":%u,\"svp_ms\":%.3f,\"help_cache\":%u}",i?",":"",render_steps[i],render_inputs[i],render_ms[i],prepare_ms[i],prepare_lines[i],render_advances[i],render_batches[i],render_lines[i],baked_counts[i][0],baked_counts[i][1],baked_counts[i][2],render_svp_jobs[i],render_svp_ms[i],render_help_cached[i]);
    printf("],\"help_phases\":[");for(unsigned i=0;i<render_count;i++)printf("%s[%.3f,%.3f,%.3f,%.3f,%.3f]",i?",":"",help_phases[i][0],help_phases[i][1],help_phases[i][2],help_phases[i][3],help_phases[i][4]);
    printf("],\"help_plan_preserved_renders\":%u,\"input_events\":[",help_plan_preserved_renders);for(unsigned i=0;i<step_count;i++)printf("%s{\"step\":%u,\"pad\":%u,\"first_frame\":%u,\"complete_frame\":%u,\"visible_frame\":%u}",i?",":"",i,steps[i].pad,input_first[i],input_complete[i],input_visible[i]);
    printf("],\"vblank_batches\":%u,\"unsafe_batches\":%u,\"max_batch_ms\":%.3f,\"buffered_input_events\":%u,\"menu_patches\":%u,\"unsafe_menu_patches\":%u,\"max_menu_patch_ms\":%.3f,\"editor_svp_commands\":%u,\"unsafe_svp_commands\":%u,\"verified_svp_jobs\":%u,\"svp_kind_jobs\":[%u,%u,%u],\"svp_kind_max_ms\":[%.3f,%.3f,%.3f]}",batch_count,unsafe_batches,max_batch_ms,buffered_at?word(buffered_at):0,menu_patch_count,unsafe_menu_patches,max_menu_patch_ms,editor_svp_commands,unsafe_svp_commands,verified_svp_jobs,svp_kind_jobs[0],svp_kind_jobs[1],svp_kind_jobs[2],svp_kind_max[0],svp_kind_max[1],svp_kind_max[2]);
    if(!ok&&step_index<step_count)printf(" Step %u addr %x got %x wanted %x age %u\n",step_index,steps[step_index].address,steps[step_index].width==1?byte(steps[step_index].address):word(steps[step_index].address),steps[step_index].value,age);
    retro_unload_game();retro_deinit();free(rom);return ok?0:1;
}
