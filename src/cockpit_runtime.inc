/* Included by genesis.c, sharing its port/DMA helpers and interrupt owner.
   Static decode is a display-disabled H32 load. Literal animation has its
   own admitted physical VBlank. Needle DMA shares a bounded world-upload
   budget and never admits an additional H40 window. */
#include "cockpit.h"
#include "menu.h"
#include "play_camera.h"
#include "renderer_viewport.h"
#include "cockpit_assets.h"
u16 cockpit_active, cockpit_screen_top=32;
static u16 cockpit_loaded_pose, cockpit_requested_dot, cockpit_frame_dot;
static u16 cockpit_queued_dot, cockpit_last_dot;
static u16 cockpit_requested_pose, cockpit_frame_pose, cockpit_queued_pose;
typedef struct {const CockpitNeedle *speed,*rpm;u16 knob,timer,digital;} CockpitHud;
static CockpitHud cockpit_requested_hud,cockpit_frame_hud,cockpit_queued_hud,cockpit_loaded_hud;
#ifdef H40_OPTIONS
#include "pmin_tach.h"
#include "vett_tach.h"
#include "ansx_tach.h"
#include "audi_tach.h"
#include "fgto_tach.h"
#include "jagu_tach.h"
#include "lanc_tach.h"
#include "lm02_tach.h"
#include "p962_tach.h"
#include "pc04_tach.h"
typedef struct {
    const CockpitNeedle *rpm, *speed;
    const u8 *rpm_lookup, *speed_lookup;
    const u16 *knob_x, *knob_y, *dots;
    u16 rpm_count, speed_count, rpm_tile, speed_tile, rpm_attr, speed_attr;
    u16 knob_r, knob_n, knob_tile, knob_shape;
} AnalogDashboard;
#define ANALOG_GAUGES(car, prefix) {prefix##_rpm_frames,prefix##_speed_frames, \
    prefix##_rpm_lookup,prefix##_speed_lookup,prefix##_knob_x,prefix##_knob_y,prefix##_dots, \
    car##_RPM_COUNT,car##_SPEED_COUNT,car##_RPM_TILE,car##_SPEED_TILE,car##_RPM_ATTR,car##_SPEED_ATTR, \
    car##_KNOB_R,car##_KNOB_N,car##_KNOB_TILE,car##_KNOB_SHAPE}
#define TACH_ONLY(car, prefix) {prefix##_rpm_frames,0,prefix##_rpm_lookup,0,prefix##_knob_x,prefix##_knob_y,prefix##_dots, \
    car##_RPM_COUNT,0,car##_RPM_TILE,0,car##_RPM_ATTR,0,car##_KNOB_R,car##_KNOB_N,car##_KNOB_TILE,car##_KNOB_SHAPE}
static const AnalogDashboard analog_dashboards[]={ANALOG_GAUGES(ANSX,ansx),ANALOG_GAUGES(AUDI,audi),ANALOG_GAUGES(FGTO,fgto),
    TACH_ONLY(JAGU,jagu),
    ANALOG_GAUGES(LANC,lanc),ANALOG_GAUGES(LM02,lm02),TACH_ONLY(P962,p962),ANALOG_GAUGES(PC04,pc04)};
#undef TACH_ONLY
_Static_assert(P962_RPM_STEP==JAGU_RPM_STEP && P962_WORLD_LIMIT==JAGU_WORLD_LIMIT &&
               P962_MASK_LEFT==JAGU_MASK_LEFT && P962_DASH_SPRITES==JAGU_DASH_SPRITES, "raised masked dashboard geometry");
#undef ANALOG_GAUGES
_Static_assert(LANC_RPM_STEP==ANSX_RPM_STEP && LANC_SPEED_STEP==ANSX_SPEED_STEP, "LANC analogue gauge scale");
_Static_assert(LM02_RPM_STEP==ANSX_RPM_STEP && LM02_SPEED_STEP==ANSX_SPEED_STEP, "LM02 analogue gauge scale");
_Static_assert(PC04_RPM_STEP==ANSX_RPM_STEP && PC04_SPEED_STEP==ANSX_SPEED_STEP, "PC04 analogue gauge scale");
_Static_assert(PC04_WORLD_LIMIT==LANC_WORLD_LIMIT, "PC04 120px viewport allocation");
_Static_assert(LM02_WORLD_LIMIT==LANC_WORLD_LIMIT, "shared 120px viewport allocation");
static const AnalogDashboard *analog_dashboard(void){
    return &analog_dashboards[cockpit_active-DASH_ANSX];
}
static u16 race_timer_x,race_timer_y;
#include "h40_race_hud.inc"
#endif
void cockpit_instruments(const CockpitInstruments *sample) {
#ifdef H40_OPTIONS
    RaceHud hud = {sample->timer_seconds_plus_one, sample->penalty_seconds_plus_one,
                   sample->player_indicator, sample->opponent_indicator, sample->race_message};
    /* The VBlank consumer reads the caption, arrows and time together. */
    if (!race_hud_matches(&race_hud_requested,&hud)) {
        u16 sr;
        __asm__ volatile("move.w %%sr,%0\n move.w #0x2700,%%sr":"=d"(sr)::"memory","cc");
        race_hud_requested=hud;
        race_hud_dirty=1;
        __asm__ volatile("move.w %0,%%sr"::"d"(sr):"memory","cc");
    }
#else
    cockpit_requested_hud.timer=sample->timer_seconds_plus_one;
#endif
#ifdef H40_OPTIONS
    if(cockpit_active>=DASH_PMIN){
        u16 pose = cockpit_requested_pose % 3;
        cockpit_requested_pose = pose + (sample->show_gearbox ? 3 : 0);
        s16 x=sample->knob_x, y=sample->knob_y;
        if(x<0)x=0;if(x>63)x=63;if(y<0)y=0;if(y>63)y=63;
        if (cockpit_active >= DASH_ANSX) {
            const AnalogDashboard *g=analog_dashboard();
            u16 rpm=sample->rpm/(h40_masked_raised_dashboard(cockpit_active) ? JAGU_RPM_STEP : cockpit_active==DASH_FGTO ? FGTO_RPM_STEP :
                                 cockpit_active==DASH_AUDI ? AUDI_RPM_STEP : ANSX_RPM_STEP);
            u16 speed=sample->speed/(cockpit_active==DASH_FGTO ? FGTO_SPEED_STEP :
                                     cockpit_active==DASH_AUDI ? AUDI_SPEED_STEP : ANSX_SPEED_STEP);
            if(rpm>=g->rpm_count)rpm=g->rpm_count-1;
            cockpit_requested_hud.rpm=&g->rpm[g->rpm_lookup[pose*g->rpm_count+rpm]];
            if(g->speed){
                if(speed>=g->speed_count)speed=g->speed_count-1;
                cockpit_requested_hud.speed=&g->speed[g->speed_lookup[pose*g->speed_count+speed]];
            }
            cockpit_requested_hud.knob=sample->gear<0 ? g->knob_r : sample->gear==0 ? g->knob_n :
                (g->knob_x[x]<<8)|g->knob_y[y];
        } else if (cockpit_active == DASH_VETT) {
            u16 rpm = sample->rpm / VETT_RPM_STEP;
            if (rpm >= VETT_RPM_COUNT) rpm = VETT_RPM_COUNT-1;
            cockpit_requested_hud.rpm = &vett_rpm_frames[vett_rpm_lookup[pose*VETT_RPM_COUNT+rpm]];
            cockpit_requested_hud.digital = (pose << 12) | vett_bcd[sample->speed >> 8];
            cockpit_requested_hud.knob = sample->gear<0 ? VETT_KNOB_R : sample->gear==0 ? VETT_KNOB_N :
                (vett_knob_x[x]<<8)|vett_knob_y[y];
        } else {
            u16 rpm=sample->rpm >> 7;
            if(rpm>=PMIN_RPM_COUNT)rpm=PMIN_RPM_COUNT-1;
            cockpit_requested_hud.rpm=&pmin_rpm_frames[pmin_rpm_lookup[pose*PMIN_RPM_COUNT+rpm]];
            cockpit_requested_hud.knob=sample->gear<0?PMIN_KNOB_R:sample->gear==0?PMIN_KNOB_N:
                (pmin_knob_x[x]<<8)|pmin_knob_y[y];
        }
        return;
    }
#endif
    u16 speed=sample->speed/640,rpm=sample->rpm>>7;
    if(speed>=COCKPIT_SPEED_COUNT)speed=COCKPIT_SPEED_COUNT-1;
    if(rpm>=COCKPIT_RPM_COUNT)rpm=COCKPIT_RPM_COUNT-1;
    cockpit_requested_hud.speed=&cockpit_speed_frames[(cockpit_requested_pose%3)*COCKPIT_SPEED_COUNT+speed];
    cockpit_requested_hud.rpm=&cockpit_rpm_frames[(cockpit_requested_pose%3)*COCKPIT_RPM_COUNT+rpm];
    if(sample->show_gearbox)cockpit_requested_pose=cockpit_requested_pose%3+3;
    else cockpit_requested_pose%=3;
    s16 x=sample->knob_x,y=sample->knob_y;
    if(x<0)x=0;if(x>63)x=63;if(y<0)y=0;if(y>63)y=63;
    cockpit_requested_hud.knob=sample->gear<0?COCKPIT_KNOB_R:sample->gear==0?COCKPIT_KNOB_N:
        (cockpit_knob_x[x]<<8)|cockpit_knob_y[y];
}
#ifdef H40_OPTIONS
static void dashboard_prepare_pose(void);
#endif
static u16 cockpit_hud_budget(void) {
#ifdef H40_OPTIONS
    if(cockpit_active>=DASH_ANSX && analog_dashboard()->speed && (cockpit_queued_hud.speed!=cockpit_loaded_hud.speed ||
                                    cockpit_queued_hud.rpm!=cockpit_loaded_hud.rpm))
        return cockpit_queued_hud.speed->bytes+cockpit_queued_hud.rpm->bytes+768;
    if(cockpit_active>=DASH_PMIN && cockpit_queued_hud.rpm!=cockpit_loaded_hud.rpm)
        return cockpit_queued_hud.rpm->bytes+256;
    if(cockpit_active==DASH_VETT)
        return cockpit_queued_hud.digital!=cockpit_loaded_hud.digital ||
               (cockpit_loaded_pose>=3 && cockpit_queued_hud.knob!=cockpit_loaded_hud.knob) ? 256 : 0;
    if(cockpit_active>=DASH_PMIN)return cockpit_loaded_pose>=3 && cockpit_queued_hud.knob!=cockpit_loaded_hud.knob ? 32 : 0;
#endif
    if(!cockpit_active)return 0;
    if(cockpit_queued_hud.speed==cockpit_loaded_hud.speed && cockpit_queued_hud.rpm==cockpit_loaded_hud.rpm &&
       cockpit_queued_hud.knob==cockpit_loaded_hud.knob && cockpit_queued_hud.timer==cockpit_loaded_hud.timer)return 0;
    /* Duplicate endpoint images share ROM data. Shape/position and gear-only
       changes need just the bounded SAT write, not two additional DMAs. */
    u16 timer_budget=cockpit_queued_hud.timer!=cockpit_loaded_hud.timer?3648:0;
    return timer_budget+(cockpit_queued_hud.speed->image!=cockpit_loaded_hud.speed->image ||
           cockpit_queued_hud.rpm->image!=cockpit_loaded_hud.rpm->image ? 1536 : 256);
}
static void cockpit_needle_sprite(const CockpitNeedle *f,u16 tile,u16 link) {
    DATA=f->y+128;DATA=f->shape|link;DATA=COCKPIT_NEEDLE_PALETTE|tile;DATA=f->x+128;
}
/* Caller owns an admitted H40 blank, or display-disabled H32 at initial load.
   Images and their tightly cropped SAT shapes become visible atomically. */
static void cockpit_hud_publish(void) {
#ifdef H40_OPTIONS
    if(cockpit_active>=DASH_PMIN){
        const CockpitNeedle *rpm=cockpit_queued_hud.rpm;
        u16 vett=cockpit_active==DASH_VETT;
        const AnalogDashboard *g=cockpit_active>=DASH_ANSX ? analog_dashboard() : 0;
        u16 tile=g ? g->rpm_tile : vett ? VETT_RPM_TILE : PMIN_RPM_TILE;
        if(!cockpit_loaded_hud.rpm || rpm->image!=cockpit_loaded_hud.rpm->image)
            dma_artwork((u32)rpm->image,tile*32u,rpm->bytes);
        if(vett){
            u16 reading=cockpit_queued_hud.digital;
            const u16 *places=vett_digit_tiles + (reading >> 12)*33;
            vram(0xfc10);
            for(u16 i=0;i<3;i++,places+=11){
                DATA=VETT_DIGIT_Y;DATA=3+i;
                DATA=places[(reading >> 8)&15];DATA=vett_digit_x[i];
                reading <<= 4;
            }
        } else if(g && g->speed){
            const CockpitNeedle *speed=cockpit_queued_hud.speed;
            if(!cockpit_loaded_hud.speed || speed->image!=cockpit_loaded_hud.speed->image)
                dma_artwork((u32)speed->image,g->speed_tile*32u,speed->bytes);
            vram(0xfc10);
            DATA=speed->y+128;DATA=speed->shape|3;
            DATA=g->speed_attr|g->speed_tile;DATA=speed->x+128;
        } else vram(0xfc00+(RACE_HUD_FIRST-1)*8);
        DATA=rpm->y+128;DATA=rpm->shape|RACE_HUD_FIRST;
        DATA=(g ? g->rpm_attr : vett ? VETT_RPM_ATTR : 0x8000)|tile;DATA=rpm->x+128;
        u16 xy=cockpit_queued_hud.knob;
        vram(0xfc08);DATA=(xy&255)+128;DATA=(g ? g->knob_shape : 0x500)|2;
        DATA=g ? g->knob_tile : vett ? VETT_KNOB_TILE : PMIN_KNOB_TILE;DATA=(xy>>8)+128;
        fifo();cockpit_loaded_hud=cockpit_queued_hud;return;
    }
#endif
    const CockpitNeedle *s=cockpit_queued_hud.speed,*r=cockpit_queued_hud.rpm;
    if(!cockpit_loaded_hud.speed || s->image!=cockpit_loaded_hud.speed->image)dma_artwork((u32)s->image,(u16)(COCKPIT_SPEED_TILE*32UL),s->bytes);
    if(!cockpit_loaded_hud.rpm || r->image!=cockpit_loaded_hud.rpm->image)dma_artwork((u32)r->image,(u16)(COCKPIT_RPM_TILE*32UL),r->bytes);
    u16 xy=cockpit_queued_hud.knob;
    vram(0xfc08);DATA=(xy&255)+128;DATA=0x502;DATA=COCKPIT_KNOB_ATTRIBUTE;DATA=(xy>>8)+128;
    cockpit_needle_sprite(s,COCKPIT_SPEED_TILE,3);
#ifdef H40_OPTIONS
    cockpit_needle_sprite(r,COCKPIT_RPM_TILE,h40_replaying?0:RACE_HUD_FIRST);
#else
    cockpit_needle_sprite(r,COCKPIT_RPM_TILE,cockpit_queued_hud.timer?4:0);
    if(cockpit_queued_hud.timer!=cockpit_loaded_hud.timer){
        if(cockpit_queued_hud.timer){
            u16 seconds=cockpit_queued_hud.timer-1,minutes=seconds/60;
            u16 tens=minutes<10?10:(minutes/10)%10,units=minutes%10;
            const u16 *tiles[4]={timer_minutes+16*(10*tens+units),timer_colon_left+16*units,
                timer_colon_right+16*((seconds%60)/10),timer_seconds+16*(seconds%60)};
            vram(COCKPIT_TIMER_TILE*32u);
            for(u16 i=0;i<4;i++){
                for(u16 w=0;w<16;w++)DATA=tiles[i][w];
            }
            vram(0xfc20);DATA=COCKPIT_TIMER_Y+128;DATA=0xc00;DATA=0x8000|COCKPIT_TIMER_TILE;DATA=COCKPIT_TIMER_X+128;
        }
    }
#endif
    fifo();cockpit_loaded_hud=cockpit_queued_hud;
}
static const RendererViewport cockpit_vehicle_views[11]={
    {0,256},{0,256},{COCKPIT_VIEW_LEFT,COCKPIT_VIEW_WIDTH},{0,256},
    {0,256},{0,256},{0,256},{0,256},{0,256},{0,256},{0,256}
};
#ifndef COCKPIT_CAMERA_SELECTED
#define COCKPIT_CAMERA_SELECTED scene_first_person
#endif
static u16 cockpit_selection(void) {
#ifdef H40_OPTIONS
    return COCKPIT_CAMERA_SELECTED ? h40_dashboard_layout(menu_car_index) : DASH_NONE;
#else
    return menu_car_index==2 && COCKPIT_CAMERA_SELECTED;
#endif
}
u16 cockpit_layout_changed(void) {
    return cockpit_active != cockpit_selection();
}
void cockpit_select(void) {
    cockpit_active=cockpit_selection();
#ifdef H40_OPTIONS
    race_timer_x=cockpit_active ? COCKPIT_TIMER_X : 112;
    race_timer_y=cockpit_active ? COCKPIT_TIMER_Y : 36;
    if(h40_raised_dashboard(cockpit_active))cockpit_screen_top=16;
    else
#endif
    cockpit_screen_top=cockpit_active==2 ? 8 : cockpit_active ? 0 : 32;
    cockpit_loaded_pose=cockpit_requested_pose=cockpit_frame_pose=cockpit_queued_pose=0;
}
#ifndef GAMEPLAY_VIEW_HEIGHT
#define GAMEPLAY_VIEW_HEIGHT 160
#endif
void cockpit_frame_viewport(void) {
    const RendererViewport *view=&cockpit_vehicle_views[cockpit_active?menu_car_index:0];
    u16 top=cockpit_active && cockpit_active!=2?16:0, height=cockpit_active==2?136:cockpit_active?128:GAMEPLAY_VIEW_HEIGHT;
    u16 mask_left=0;
#ifdef H40_OPTIONS
    if(h40_raised_dashboard(cockpit_active))top=8;
    if(h40_masked_raised_dashboard(cockpit_active))mask_left=JAGU_MASK_LEFT;
    if(h40_dashboard_120px(cockpit_active))height=120;
    if(cockpit_active==DASH_PMIN)mask_left=PMIN_MASK_LEFT;
#endif
    if(!renderer_viewport_publish_masked(view,top,height,mask_left)) {
        RESULT=0x4641494c;MARK(255);for(;;){}
    }
}
void cockpit_steer(s16 angle) {
    s16 n=angle/8;
    if(n < -30)n=-30;if(n>30)n=30;
    cockpit_requested_dot=cockpit_dot_xy[30+n];
#ifdef H40_OPTIONS
    if(cockpit_active>=DASH_ANSX)cockpit_requested_dot=analog_dashboard()->dots[30+n];
    if(cockpit_active==DASH_VETT)cockpit_requested_dot=vett_dots[30+n];
    if(cockpit_active==2)cockpit_requested_dot=pmin_dots[30+n];
#endif
    cockpit_requested_pose=n < -7 ? 1 : n>7 ? 2 : 0;
}
void cockpit_capture(void) {
    cockpit_frame_dot=cockpit_requested_dot;cockpit_frame_pose=cockpit_requested_pose;
    cockpit_frame_hud=cockpit_requested_hud;
}
void cockpit_queue(void) {
    cockpit_queued_dot=cockpit_frame_dot;cockpit_queued_pose=cockpit_frame_pose;
    cockpit_queued_hud=cockpit_frame_hud;
#ifdef H40_OPTIONS
    dashboard_prepare_pose();
#endif
}
#ifndef COCKPIT_TRANSITION_WORDS
/* The reference cartridge retains the inline RLE16. */
typedef struct { const u16 *next;u16 left,value,repeat; } CockpitDecoder;
static u16 cockpit_decode(CockpitDecoder *d) {
    if(!d->left) {
        u16 token=*d->next++;d->left=token&127;d->repeat=token&128;
        if(d->repeat)d->value=*d->next++;
    }
    d->left--;return d->repeat?d->value:*d->next++;
}
static void cockpit_unpack_vram(const u16 *p,u16 words) {
    while(words) {
        u16 token=*p++,count=token&127;words-=count;
        if(token&128) {
            u16 value=*p++;while(count--)DATA=value;
        } else while(count--)DATA=*p++;
    }
}
#endif
#ifdef H40_OPTIONS
#include "pmin_cockpit.inc"
#endif
void cockpit_load(void) {
    if(!cockpit_active)return;
    MARK(80);
#ifdef H40_OPTIONS
    if(cockpit_active>=DASH_PMIN){dashboard_load(&dashboards[cockpit_active-DASH_PMIN]);MARK(81);return;}
#endif
#ifdef COCKPIT_TRANSITION_WORDS
    /* The current pose has its own ROM DMA path. Its first install overlaps
       the immutable pattern/name decompression, with the display disabled. */
    u32 artwork=transition_art_begin(cockpit_transition_packed,COCKPIT_TRANSITION_WORDS);
#else
    for(u16 i=0;i<COCKPIT_STATIC_RUNS;i++) {
        const u16 *entry=cockpit_static_directory+i*3;
        vram(entry[0]);cockpit_unpack_vram(cockpit_static_rle+entry[1],entry[2]);
    }
#endif
    vram(COCKPIT_RAW_ADDRESS);
    for(u16 i=0;i<COCKPIT_RAW_BYTES/2;i++)DATA=cockpit_pose_patterns[0][i];
#if COCKPIT_RAW_SECOND_BYTES
    vram(0x9000);
    for(u16 i=0;i<COCKPIT_RAW_SECOND_BYTES/2;i++)DATA=cockpit_pose_patterns[0][COCKPIT_RAW_BYTES/2+i];
#endif
#ifdef COCKPIT_TRANSITION_WORDS
    transition_art_finish(artwork);
    CTRL=0x8114;
    for(u16 i=0;i<COCKPIT_STATIC_RUNS;i++) {
        const u16 *entry=cockpit_static_directory+i*3;
        dma_artwork((u32)ART_DECODE_DRAM+entry[1]*2u,entry[0],entry[2]*2u);
    }
    CTRL=0x8104;
    const volatile u16 *names=ART_DECODE_DRAM+COCKPIT_NAMES_WORD;
#else
    CockpitDecoder names={cockpit_names_rle,0,0,0};
#endif
    for(u16 y=0;y<28;y++) {
        u16 row[32];
#ifdef COCKPIT_TRANSITION_WORDS
        for(u16 x=0;x<32;x++)row[x]=*names++;
#else
        for(u16 x=0;x<32;x++)row[x]=cockpit_decode(&names);
#endif
        for(u16 half=0;half<2;half++)for(u16 x=0;x<32;) {
            if(!row[x]){x++;continue;}
            vram(0xc000+y*128+half*64+x*2);
            do {
                u16 name=row[x],offset=y*64+half*32+x;
                DATA=name;
                #ifdef H40_OPTIONS
                if(y>=3 && y<18) {
                    offset-=2*64;
#else
                if(y>=2 && y<18) {
#endif
                    W(0x30a000UL+(u32)offset*2)=name;
                    W(0x30aa00UL+(u32)offset*2)=name;
                }
                x++;
            }while(x<32 && row[x]);
        }
    }
    /* CRAM writes can produce coloured dots even with display disabled.
       Meet a fresh physical blank before changing palettes; never use the
       status bit, which is also asserted by the loading curtain itself. */
    while((W(0xc00008)>>8)!=176){}
    while((W(0xc00008)>>8)!=224){}
    for(u16 i=0;i<sizeof(cockpit_cram)/2;) {
        u16 address=cockpit_cram[i++]*2,count=cockpit_cram[i++];
        L(0xc00004)=0xc0000000UL|((u32)address<<16);
        while(count--)DATA=cockpit_cram[i++];
    }
    vram(0xff20);for(u16 i=0;i<16;i++)DATA=cockpit_dot[i];

    cockpit_steer(0);
    CockpitInstruments initial={0};cockpit_instruments(&initial);
    cockpit_capture();cockpit_queue();cockpit_last_dot=0xffff;
    cockpit_loaded_hud.speed=cockpit_loaded_hud.rpm=0;
    /* Initial pattern load is PIO while the curtain is down. ROM DMA is
       reserved for admitted runtime blanks. */
    const CockpitNeedle *frames[2]={cockpit_queued_hud.speed,cockpit_queued_hud.rpm};
    const u16 tiles[2]={COCKPIT_SPEED_TILE,COCKPIT_RPM_TILE};
    for(u16 j=0;j<2;j++) {
        vram((u16)(tiles[j]*32UL));for(u16 i=0;i<frames[j]->bytes/2;i++)DATA=frames[j]->image[i];
    }
    cockpit_loaded_hud=cockpit_queued_hud;
    cockpit_hud_publish();
    fifo();MARK(81);
}
void cockpit_reload(void) {
    /* Retain the panorama, its resident phase banks and both scroll tables.
       Only the foreground ownership changes. No active H40 work is involved. */
    while((W(0xc00008)>>8)!=176){}
    while((W(0xc00008)>>8)!=224){}
    CTRL=0x8104;
    CTRL=0x8d38; /* First new image owns bank one, as at initial startup. */
    MARK(84);
    cockpit_select();cockpit_frame_viewport();
#ifdef H40_OPTIONS
    race_hud_loaded.message=65535;
    race_hud_dirty=1;
#endif
    vram(0xfc00);for(u16 i=0;i<4;i++)DATA=0;
    /* Packing copies the preceding complete name snapshot before replacing
       its own half. Seed both snapshots and visible halves consistently;
       their logical row differs between the raised and normal layouts. */
    u16 first=cockpit_active?2:4,last=cockpit_active?18:24,top=cockpit_active?2:0;
    if(cockpit_active==2){first=1;top=0;}
#ifdef H40_OPTIONS
    if(h40_raised_dashboard(cockpit_active)){first=3;last=h40_masked_raised_dashboard(cockpit_active) ? 19 : 18;top=1;}
#endif
    vram(0xc000);
    for(u16 y=0;y<28;y++)for(u16 x=0;x<64;x++) {
        DATA=0xa7f8;
        if(y>=first && y<last) {
            u16 offset=(y-first+top)*64+x;
            W(0x30a000UL+(u32)offset*2)=0xa7f8;
            W(0x30aa00UL+(u32)offset*2)=0xa7f8;
        }
    }
    if(cockpit_active)cockpit_load();
#ifdef H40_OPTIONS
    if(h40_dashboard_layout(menu_car_index)>=DASH_PMIN)
        race_hud_patterns(race_hud_glyph(0),race_hud_intro_tiles?race_start_patterns:race_letter_patterns,4);
#endif
    fifo();MARK(85);
}
static void cockpit_dot_publish(void) {
    if(!cockpit_active || cockpit_last_dot==cockpit_queued_dot)return;
    u16 xy=cockpit_queued_dot;
    vram(0xfc00);DATA=128+(xy&255);DATA=cockpit_loaded_pose>=3?1:2;DATA=0xa7f9;DATA=128+(xy>>8);
    fifo();cockpit_last_dot=xy;
}
static u16 cockpit_animation_vblank(void) {
    /* The caller requires a published world upload. While upload_state=0,
       foreground code owns the VDP address/autoincrement registers, even if a
       queued pose differs. An idle VINT must remain read-only in that window. */
    if(!cockpit_active || cockpit_queued_pose==cockpit_loaded_pose)return 0;
    if(!video_enter_h40())return 0;
    MARK(82);
#ifdef H40_OPTIONS
    if(cockpit_active>=DASH_PMIN){
        const DashboardArt *art=&dashboards[cockpit_active-DASH_PMIN];
        u16 pose=cockpit_queued_pose;
        u16 destination=(2*art->world_limit+art->static_count)*32u;
        if(pose>=3 && dashboard_shared_tail())
            dashboard_dma_wram((u32)dashboard_visible_pose,destination,art->dynamic_count*16u);
        else
            dma_artwork((u32)art->poses[pose],destination,art->dynamic_count*32u);
        dma_artwork((u32)art->names[pose],0xc000+art->pose_row*128,art->pose_rows*128u);
        cockpit_hud_publish();
        cockpit_loaded_pose=cockpit_queued_pose;
        cockpit_last_dot=0xffff;cockpit_dot_publish();video_leave_h40();MARK(83);return 1;
    }
#endif
    const u16 *p=cockpit_pose_patterns[cockpit_queued_pose];
    dma_artwork((u32)p,COCKPIT_RAW_ADDRESS,COCKPIT_RAW_BYTES);
#if COCKPIT_RAW_SECOND_BYTES
    dma_artwork((u32)(p+COCKPIT_RAW_BYTES/2),0x9000,COCKPIT_RAW_SECOND_BYTES);
#endif
    dma_artwork((u32)cockpit_pose_names[cockpit_queued_pose],COCKPIT_POSE_NAMES_ADDRESS,COCKPIT_POSE_NAMES_BYTES);
    if(cockpit_queued_pose>=3 && cockpit_loaded_pose<3)
        dma_artwork((u32)cockpit_knob,0xff40,128);
    if(cockpit_queued_pose>=3){
        u16 xy=cockpit_queued_hud.knob;
        vram(0xfc08);DATA=(xy&255)+128;DATA=0x502;DATA=COCKPIT_KNOB_ATTRIBUTE;DATA=(xy>>8)+128;
    }
    cockpit_loaded_pose=cockpit_queued_pose;
    cockpit_last_dot=0xffff;cockpit_dot_publish();
    video_leave_h40();
    MARK(83);
    return 1;
}
