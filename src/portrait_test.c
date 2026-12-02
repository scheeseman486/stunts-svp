/* Accepted H40 portrait player; the integrated adapter reuses this decoder. */
#include "engine/types.h"
#include "pad.h"
#define W(a) (*(volatile u16 *)(a))
#define L(a) (*(volatile u32 *)(a))
#define CTRL W(0xc00004)
#define DATA W(0xc00000)
#define XST W(0xa15000)
#define STATUS W(0xa15004)
#define RESULT L(0xff0000)
#define MARK(n) (CTRL=0x9c00|(n))
typedef struct {
    const u16 *packed; u16 packed_words,words;
} PortraitPose;
typedef struct {
    const u16 *packed; u16 packed_words, words, patterns, poses, bands;
    const u16 *palettes,*ids,*masks;
    u16 meta_packed_words; const PortraitPose *blocks; u16 key;
} PortraitClip;
typedef struct {
    const u16 *packed; u16 packed_words, words, patterns, overlay_patterns;
    const u16 *palette, *sequence; u16 sequence_length;
    u16 tx,ty,tw,th,overlay_base,bank_a,bank_b,status_sprite;
    const PortraitClip *clips; const u16 *ids;
} PortraitScene;
#include "portrait_assets.h"
#define CFG ((volatile u16 *)0x31f820)
#define D ((volatile u16 *)0x300000)
#ifdef H40_RESULTS
#include "h40_results.h"
static volatile u16 results_meta[48];
#define M results_meta
#define video_vblank menu_results_vblank
#else
#define M ((volatile u16 *)0xff0010)
#endif
#define MAP_WORD 0xd000
#define STAGE_WORD 0xe000
#define LIST_WORD 0xfc30
#define CLIP_WORD 0x5000
#define ALT_STAGE_WORD 0x4400
#define IDS_WORD 0xc800
#define FLAGS_WORD 0xec10
#define JOB_WORD 0xf410
#define SLOT_WORD 0xfc70
#define META_WORD 0x1800
#define SAT_WORD 0x2d00
#define EMPTY 0xffff

typedef void (*IrqHandler)(void);
extern void portrait_irq_first(void),portrait_irq_idle(void),portrait_irq_1(void),portrait_irq_2(void),portrait_irq_4(void);
IrqHandler volatile portrait_irq_handler,portrait_irq_active;
volatile u16 * volatile portrait_irq_cursor;
volatile u16 portrait_irq_remaining;
static u16 irq_history[84];
typedef struct {
    const PortraitScene *scene; const PortraitClip *clip;
    u16 index,mode,pose,map_base,map_full,bands,stride,budget,epoch,records[84];
    IrqHandler handler;
} Frame;
static Frame frames[2];
static Frame * volatile visible;
static Frame *preparing;
static volatile u32 refreshes;
/* One mailbox. Main publishes immutable staging data; only VBlank owns VDP. */
static volatile u16 upload_pending,upload_dest,upload_bytes,upload_row,shown_generation;
static u16 command_id,region_rate,scene_serial,map_serial[2],pending_jobs;
static volatile u32 shown_refresh;

typedef struct {u16 slots[64],dest[64],source[64],bytes[64],count,runs,stage;
#ifdef H40_RESULTS
    u16 *pixels;
#endif
} Batch;
static Batch batches[2];
static Batch * volatile active_batch;
static volatile u16 transfer_count,transfer_at;
#ifdef H40_RESULTS
enum { UPLOAD_NAME_EDIT=5 };
static u16 name_edit_valid;
static u16 transfer_offset;
#endif
static const PortraitScene *scene;
static const PortraitClip *clip;
static PortraitClip loaded_clips[2];
static u16 decoded_poses,decoded_reported,ui_prepared;
static u16 scene_index,scene_mode,new_ui;
static u16 loaded_ui=EMPTY,staged_ui=EMPTY;
static volatile u16 desired_opponent,desired_view,desired_mode=1,desired_epoch=1;
static u16 working_epoch,pad_previous;
static u16 cancelled(void) {
#if PORTRAIT_AUTOTEST
    return 0;
#else
    return working_epoch!=desired_epoch
#ifdef H40_RESULTS
        ||menu_results_cancelled()
#endif
        ;
#endif
}
#ifndef H40_RESULTS
static void sample_input(void) {
    u16 keys=pad_read(),pressed=keys&~pad_previous;pad_previous=keys;M[28]=keys;
#if !PORTRAIT_AUTOTEST
    if(!pressed)return;
    u16 changed=0;
    if(pressed&PAD_LEFT){desired_opponent=desired_opponent?desired_opponent-1:PORTRAIT_OPPONENTS-1;changed=1;}
    if(pressed&PAD_RIGHT){desired_opponent=desired_opponent+1==PORTRAIT_OPPONENTS?0:desired_opponent+1;changed=1;}
    if(pressed&PAD_A){desired_mode=(desired_mode+1)&3;changed=1;}
    if(pressed&PAD_B){desired_view=1;changed=1;}
    if(pressed&PAD_C){desired_view=2;changed=1;}
    if(pressed&PAD_START){desired_view=0;changed=1;}
    if(changed){desired_epoch++;D[0xfffe]=desired_epoch;M[29]=desired_epoch;M[32]=desired_opponent*3+desired_view;M[33]=desired_mode;M[37]=pressed;MARK(54);}
#else
    (void)pressed;
#endif
}
#endif
/* Cache IDs, ownership and predictive allocation live in cartridge DRAM.
   Main RAM contains only immutable frame packets and bounded DMA runs. */
static u16 sequence_position,planner_active;
#ifdef H40_RESULTS
static PortraitScene loaded_result_scene;
static u16 controls_map_form[2],controls_visible,controls_prepared;
static volatile u16 controls_ready;
static void results_prepare_controls(void);
static u16 results_show_controls(Frame *);
static void results_statistics(const PortraitScene *);
static void results_quote(const PortraitScene *);
static void results_ids(const PortraitScene *);
static void results_restore_form(void);
static u16 results_switch_window(Frame *,u16);
static u16 results_display_index(Frame *);
static u16 results_display_tail(Frame *);
static volatile u16 rank_patch_pending;
static volatile u16 window_prompt,window_base;
#endif
static void fail(u16 code) {
    __asm__ volatile("move.w #0x2700,%%sr" ::: "memory");
    M[11]=code; RESULT=0x4641494c; MARK(255);for(;;){}
}
static void fifo(void) {while(!(CTRL&0x200)) {}}
static void vram(u16 address) {L(0xc00004)=0x40000000UL|((u32)(address&0x3fff)<<16)|(address>>14);}
static void cram(u16 address) {L(0xc00004)=0xc0000000UL|((u32)address<<16);}
#ifdef H40_RESULTS
static void dma(u32 source,u16 dest,u16 bytes){menu_results_dma(source,dest,bytes);}
#else
static void dma(u32 source,u16 dest,u16 bytes) {
    /* SVP returns data one bus access late. Preserve the destination guard. */
    u16 guard,length=bytes/2+1;source>>=1;dest-=2;
    L(0xc00004)=((u32)(dest&0x3fff)<<16)|(dest>>14);guard=DATA;
    CTRL=0x9300|(length&255);CTRL=0x9400|(length>>8);
    CTRL=0x9500|(source&255);CTRL=0x9600|((source>>8)&255);CTRL=0x9700|((source>>16)&127);
    L(0xc00004)=0x40000080UL|((u32)(dest&0x3fff)<<16)|(dest>>14);
    while(CTRL&2){}fifo();vram(dest);DATA=guard;fifo();
}
#endif
static void palette(const u16 *p,u16 start,u16 count) {
 cram(start*2);
#ifdef H40_RESULTS
 if(count==32){volatile u32 *port=(volatile u32*)0xc00000UL;__asm__ volatile(".rept 16\n move.l (%0)+,(%1)\n .endr":"+a"(p):"a"(port):"memory","cc");count=0;}
#endif
 while(count--)DATA=*p++;fifo();
}
static void exchange(u16 request) {
    u32 timeout=8000000;
    (void)STATUS;XST=request;
    while(!(STATUS&1)&&--timeout){
#ifdef H40_RESULTS
        menu_results_service();
#endif
    }
    if(!timeout||XST!=request)fail(0x100|(XST&255));
}
static u16 request(void) {command_id=command_id==0x3f?1:command_id+1;return command_id;}
static void overlay(u16 planner) {
    if(planner_active==planner)return;
    CFG[0]=
#ifdef H40_RESULTS
        planner==2?0x5000:planner?0x4c00:0x4800;
#else
        planner==2?0x2800:planner?0x1800:0x1000;
#endif
    M[12]=0x0040|request();exchange(M[12]);planner_active=planner;
}
static void decode(const u16 *source,u16 packed_words,u16 words,u16 asset,u16 base) {
    overlay(0);u32 address=(u32)source>>1;
    if(!words||words>0x77f0||!packed_words)fail(2);
#ifdef H40_RESULTS
    if(base!=MAP_WORD)
#endif
    if(base>=0xc7f0||words>(base<0x5000?0x4ff0:0xc7f0)-base)fail(2);
    for(u16 i=0;i<16;i++)D[base+words+i]=0xa55a;
    CFG[0]=address;CFG[1]=0x0800|(address>>16);CFG[2]=packed_words;CFG[3]=words;CFG[4]=base;
    M[3]=asset;M[4]=words;M[20]=base;M[12]=request();if(asset!=EMPTY)MARK(48);
    exchange(M[12]);if(asset!=EMPTY)MARK(49);
    for(u16 i=0;i<16;i++)if(D[base+words+i]!=0xa55a)fail(3);
    if(asset!=EMPTY){M[13]++;MARK(41);}
}
static void block_command(void){overlay(2);M[12]=request();exchange(M[12]);}
#ifdef H40_RESULTS
static void restore_ui(u16 index){results_restore_form();loaded_ui=index;}
#else
static void restore_ui(u16 index) {
    loaded_ui=EMPTY;
    decode(scene->packed,scene->packed_words,scene->words-scene->patterns*16,EMPTY,scene->patterns*16);
    overlay(2);u32 ids=(u32)scene->ids>>1;
    CFG[0]=2;CFG[1]=ids;CFG[2]=0x0800|(ids>>16);CFG[3]=scene->patterns;block_command();
    if(cancelled())return;
    loaded_ui=index;M[3]=index*5;M[4]=scene->words;M[20]=0;M[13]++;MARK(41);
}
#endif
static u16 ensure_pose(u16 pose) {
    if(!clip->patterns)return !cancelled();
    if(decoded_poses&(1<<pose))return !cancelled();
    u16 cells=scene->tw/8*(scene->th/8)*2;
    u16 key=clip->key&7,intro=pose==0&&(clip->key&0x4000);
    if(!intro&&pose!=key&&!(decoded_poses&(1<<key))&&!ensure_pose(key))return 0;
    {
        const PortraitPose *p=&clip->blocks[pose];
        decode(p->packed,p->packed_words,p->words,EMPTY,0x3000);
        if(cancelled())return 0;
        overlay(2);CFG[0]=0;CFG[1]=CLIP_WORD+clip->patterns*16+pose*cells;
        CFG[2]=scene->tw;CFG[3]=scene->th;CFG[4]=intro?(clip->key&0x2000)?2:1:pose!=key?0:(clip->key&0x8000)?2:1;
        CFG[5]=CFG[4]==2?0:(scene->tw/4*(scene->th/4)*2+7)/8;
        CFG[6]=0x3000+p->words;CFG[7]=scene->tw/8;CFG[8]=cells/2;CFG[9]=CLIP_WORD+clip->patterns*16+key*cells;CFG[10]=working_epoch;block_command();
        if(cancelled())return 0;
    }
    decoded_poses|=1<<pose;
    if(!decoded_reported&&decoded_poses==(u16)((1u<<clip->poses)-1u)) {
        decoded_reported=1;M[3]=scene_index*5+1+scene_mode;M[4]=clip->words;M[20]=CLIP_WORD;M[13]++;MARK(41);
    }
    return 1;
}
static void set_schedule(Frame *f) {
    f->budget=portrait_budgets[f->mode];f->bands=f->clip->bands>1?f->clip->bands-1:0;
    f->stride=f->budget*3+2;
    for(u16 b=0;b<f->bands;b++) {
        u16 *record=f->records+b*f->stride,first;
        for(u16 i=0;i<f->stride;i++)record[i]=0;
        record[0]=(32+b*16)<<8;
#ifdef H40_RESULTS
        record[7]=record[0]; /* Immutable IRQ4 target; record[0] retains measured H/V. */
#endif
        const u16 *patch=f->clip->palettes+32+b*(f->budget+1);first=*patch++;
        if(first+f->budget>32)fail(6);
        record[1]=0xc000|(first*2);record[2]=0;
        for(u16 i=0;i<f->budget;i++)record[3+i]=patch[i];
    }
    f->handler=f->budget==1?portrait_irq_1:f->budget==2?portrait_irq_2:portrait_irq_4;
}
void video_vblank(void) {
    M[24]=W(0xc00008);MARK(50);(void)CTRL;refreshes++;M[15]=refreshes;
#ifndef H40_RESULTS
    sample_input();
#endif
    if(cancelled())upload_pending=0;
    M[22]=upload_pending;M[23]=upload_bytes;Frame *f=visible;u16 changed=0;
#ifdef H40_RESULTS
    u16 first_frame=!f;
#endif
    if(f) {
        if(f->budget)MARK(45);
    }
    M[25]=W(0xc00008);CTRL=0x8004;portrait_irq_handler=portrait_irq_idle;
#ifdef H40_RESULTS
    u16 line=M[24]>>8;if(region_rate==60&&line>=229)line+=6;
    u16 allow_controls=line<=240;
    u16 window_changed=f&&allow_controls?results_switch_window(f,0):0;
    u16 allow_upload=allow_controls&&!window_changed&&!(f&&controls_ready&&controls_visible!=menu_state.result_actions);
#else
    u16 allow_upload=1;
#endif
    if(allow_upload&&(upload_pending==1
#ifdef H40_RESULTS
       ||upload_pending==UPLOAD_NAME_EDIT
#endif
       )) {
        /* Preparation has already coalesced destinations. No tile scan runs
           in the blanking interval: consume up to eight prebuilt DMA runs. */
#ifdef H40_RESULTS
        /* The prompt owns this blank and has up to four short DMA runs.
           Starting by line 234 leaves room for 2,304 bytes and setup. */
        u16 budget=upload_pending==UPLOAD_NAME_EDIT&&line<=234?2304:896,runs=0;Batch *b=active_batch;
        while(transfer_at<transfer_count&&budget&&runs<4){
            u16 at=transfer_at,n=b->bytes[at]-transfer_offset;if(n>budget)n=budget;
            u32 source=b->pixels?(u32)b->pixels:0x300000UL+(u32)b->stage*2;
            dma(source+b->source[at]+transfer_offset,b->dest[at]+transfer_offset,n);
            budget-=n;runs++;transfer_offset+=n;if(transfer_offset==b->bytes[at]){transfer_offset=0;transfer_at++;}
        }
#else
        u16 end=transfer_at+8;if(end>transfer_count)end=transfer_count;
        while(transfer_at<end) {
            u16 at=transfer_at;
            Batch *b=active_batch;
            dma(0x300000UL+(u32)b->stage*2+b->source[at],b->dest[at],b->bytes[at]);
            transfer_at++;
        }
#endif
        if(transfer_at==transfer_count){
#ifdef H40_RESULTS
            if(upload_pending==UPLOAD_NAME_EDIT)menu_results_scores()->prompt_valid=name_edit_valid;
#endif
            upload_pending=0;
        }
    } else if(upload_pending==2&&allow_upload) {
        /* Only visible cells are names. Off-screen columns/rows hold cached
           patterns. Once a page has this scene's UI, update only the ROI. */
        Frame *next=preparing;
        if(next->map_full) {
#ifdef H40_RESULTS
            u16 plane=upload_row/4,part=upload_row&3;
            dma(0x300000UL+(u32)(MAP_WORD+plane*2048+part*448)*2,next->map_base+plane*0x2000+part*896,896);
            if(++upload_row==8){controls_map_form[next->map_base==0xc000]=controls_prepared;upload_pending=0;}
#else
            u16 plane=upload_row/2,part=upload_row&1,n=part?1536:2048;
            dma(0x300000UL+(u32)(MAP_WORD+plane*2048+part*1024)*2,
                next->map_base+plane*0x2000+part*2048,n);
            if(++upload_row==4)upload_pending=0;
#endif
        } else {
            u16 h=next->scene->th/8,w=next->scene->tw/8;
            u16 x0=next->scene->tx/8,y0=next->scene->ty/8;
            u16 end=upload_row+
#ifdef H40_RESULTS
                6;
#else
                8;
#endif
            if(end>h*2)end=h*2;
            for(;upload_row<end;upload_row++) {
                u16 plane=upload_row>=h,row=y0+upload_row-(plane?h:0);
                dma(
#ifdef H40_RESULTS
                    (u32)(menu_results_clip_map()+upload_row*w),
#else
                    0x300000UL+(u32)(MAP_WORD+plane*2048+row*64+x0)*2,
#endif
                    next->map_base+plane*0x2000+row*128+x0*2,w*2);
            }
            if(upload_row==h*2)upload_pending=0;
        }
    } else if((upload_pending==3||upload_pending==4)&&allow_upload) {
        u16 repeat=upload_pending==4;f=preparing;
        if(!repeat) {
        u16 sat=SAT_WORD;
#ifdef H40_RESULTS
        if(!visible)
#endif
        dma(0x300000UL+(u32)sat*2,0xf800,640);
        /* Both name-table bases, first palette and HINT program become visible
           in this same blanking interval. No display-off scene transitions. */
        CTRL=0x8200|(f->map_base>>10);CTRL=0x8400|((f->map_base+0x2000)>>13);
        }
        visible=f;changed=!repeat;shown_refresh=refreshes;M[43]=refreshes;shown_generation++;M[8]=shown_generation;M[9]=1;
        M[16]=f->index;M[17]=f->mode;M[18]=f->pose;M[19]=f->map_base;
        M[10]=f->budget;M[14]=f->bands;M[34]=f->epoch;MARK(56);
#ifdef H40_RESULTS
        if(!first_frame||!menu_state.fade_pending)CTRL=0x8174;
#else
        CTRL=0x8174;
#endif
        upload_pending=0;MARK(42);
#ifdef H40_RESULTS
        results_show_controls(f);if(!results_switch_window(f,first_frame))
            menu_results_published(results_display_index(f),f->pose,results_display_tail(f),window_prompt);
#endif
    }
    M[26]=W(0xc00008);if(!f)return;
#ifdef H40_RESULTS
    if(allow_controls&&results_show_controls(f))menu_results_published(results_display_index(f),f->pose,results_display_tail(f),window_prompt);
    if(!first_frame&&!window_base)
#endif
    palette(f->clip->palettes,0,32);
    M[27]=W(0xc00008);
#ifdef H40_RESULTS
    portrait_irq_remaining=0;
    if(!window_base)
#endif
    if(f->budget&&f->bands) {
#ifndef H40_RESULTS
        if(changed) {
            u16 n=f->bands*f->stride;const u16 *src=f->records;u16 *dst=irq_history;
            while(n--)*dst++=*src++;
        }
        portrait_irq_cursor=irq_history;
#else
        portrait_irq_cursor=f->records;
#endif
        portrait_irq_remaining=f->bands;
        portrait_irq_active=f->handler;portrait_irq_handler=portrait_irq_first;
        CTRL=0x8a0e;CTRL=0x8014;
    }
#ifndef H40_RESULTS
    u16 busy=desired_epoch!=f->epoch;
#if PORTRAIT_AUTOTEST
    busy=0;
#endif
    if(M[36]!=busy){cram(126);DATA=busy?0x00ae:0x0eee;fifo();M[36]=busy;MARK(57);}
#endif
#ifdef H40_RESULTS
    CTRL=0x8a00;CTRL=0x8014;
#endif
    M[21]=W(0xc00008);if(!(CTRL&8))fail(11);MARK(51);
}

#ifdef H40_RESULTS
static void results_initialize_cache(void){
 overlay(0);u32 source=(u32)portrait_cache_initial>>1;
 CFG[0]=source;CFG[1]=0x0800|(source>>16);CFG[2]=PORTRAIT_CACHE_INITIAL_PACKED;CFG[3]=0x3410;CFG[4]=0xc800;M[12]=request();exchange(M[12]);
 for(u16 i=0;i<PORTRAIT_COMMON;i++){dma((u32)(portrait_common+i*16),portrait_common_slots[i]*32,32);if(!(i&7))menu_results_service();if(cancelled())return;}
}
#endif
static void portrait_video_setup(void) {
    static const u16 regs[]={0x8004,0x8134,0x8220,0x8300,0x8405,0x857c,0x8600,0x8700,
        0x8800,0x8900,0x8a0f,0x8b00,0x8c81,0x8d3f,0x8e00,0x8f02,0x9001,0x9100,0x9200};
    for(u16 i=0;i<sizeof(regs)/2;i++)CTRL=regs[i];
    L(0xc00004)=0x40000010;DATA=0;DATA=0;fifo();
}
static void portrait_video_init(void) {
#ifdef H40_RESULTS
    M[46]=1;
    menu_results_clear();if(cancelled())return;
#else
    portrait_video_setup();
    vram(0);for(u32 i=0;i<32768;i++){DATA=0;
#ifdef H40_RESULTS
        if(!(i&63))menu_results_service();
#endif
    }
#ifdef H40_RESULTS
 M[46]=2;
#endif
#endif
#ifdef H40_RESULTS
    dma((u32)portrait_sprites,0,PORTRAIT_SPRITES*32);results_initialize_cache();M[46]=5;
    __asm__ volatile("move.w #0x2000,%%sr" ::: "memory");return;
#else
    for(u16 i=0;i<PORTRAIT_SPRITES*16;i++)D[i]=portrait_sprites[i];
    dma(0x300000,0,PORTRAIT_SPRITES*32);palette(portrait_scenes[0].palette,32,32);
#ifdef H40_RESULTS
 M[46]=3;
#endif
    u16 count=0,common=0;
    for(u16 tile=0;tile<2048;tile++){D[IDS_WORD+tile]=EMPTY;D[FLAGS_WORD+tile]=0x40;D[JOB_WORD+tile]=EMPTY;
#ifdef H40_RESULTS
        if(!(tile&63))menu_results_service();
#endif
    }
#ifdef H40_RESULTS
 M[46]=4;
#endif
    for(u16 pass=0;pass<2;pass++)for(u16 tile=PORTRAIT_SPRITES;tile<2048;tile++) {
        u16 a=tile*32,fragment=0;
        u16 usable=a<0x8000||(a>=0x9000&&a<0xa000)||(a>=0xb000&&a<0xc000)||
            (a>=0xd000&&a<0xe000)||(a>=0xf000&&a<0xf800)||
            (a>=0xfa80&&a<0xfc00)||a>=0xfc20;
        if((a>=0x8000&&a<0x9000)||(a>=0xa000&&a<0xb000)||
           (a>=0xc000&&a<0xd000)||(a>=0xe000&&a<0xf000)) {
            u16 offset=a&0xfff;
            usable=offset>=28*128||(offset&127)==96;fragment=offset<28*128;
        }

        if(usable&&fragment==pass) {
            if(fragment&&common<PORTRAIT_COMMON) {
                u16 id=portrait_common_ids[common];vram(a);
                for(u16 word=0;word<16;word++)DATA=portrait_common[common*16+word];
                fifo();D[IDS_WORD+tile]=id;D[FLAGS_WORD+tile]=0x30;common++;
            } else {if(count>=PORTRAIT_CACHE)fail(7);D[FLAGS_WORD+tile]=0;count++;}
        }
    }
#ifdef H40_RESULTS
 M[46]=5;
#endif
    if(count!=PORTRAIT_CACHE||common!=PORTRAIT_COMMON)fail(8);
#endif
    __asm__ volatile("move.w #0x2000,%%sr" ::: "memory");
}
/* SVP commands are bounded to a pass or a 64-tile batch. The mailbox is
   separate from frozen DMA data, so a second batch can gather concurrently. */
static void svp(u16 kind) {
    if(kind==0x4000||kind==0x2000||kind==0x0100||kind==0x1000||kind==0x0200)overlay(1);
    M[12]=kind|request();exchange(M[12]);
}
static u16 prepare_batch(Batch *b,u16 *cursor) {
    for(u16 i=0;i<16;i++)D[b->stage+1024+i]=0x5aa5;
    CFG[0]=*cursor;CFG[1]=b->stage;
    M[5]=b->stage;M[12]=0x0400|request();MARK(46);
    exchange(M[12]);
    *cursor=CFG[30];b->count=CFG[31];M[6]=b->count;
    if(!b->count||b->count>64)fail(12);
    M[7]=D[SLOT_WORD]*32;M[38]=CFG[29];MARK(47);
    for(u16 i=0;i<16;i++)if(D[b->stage+1024+i]!=0x5aa5)fail(5);
    for(u16 i=0;i<b->count;i++){u16 slot=D[SLOT_WORD+i];b->slots[i]=slot;}
    pending_jobs=CFG[28];
    b->runs=CFG[29];if(!b->runs||b->runs>b->count)fail(15);
    for(u16 r=0;r<b->runs;r++){b->source[r]=D[0xfcb0+r*3];b->dest[r]=D[0xfcb1+r*3];b->bytes[r]=D[0xfcb2+r*3];}
#ifdef H40_RESULTS
    /* Same immutable CPU staging principle as the shared menu frame queue.
       These two 2 KiB banks reuse text/map scratch after cold text is done. */
    b->pixels=0;
    if(visible&&b->runs>2){
        b->pixels=menu_results_scratch()+(b->stage==ALT_STAGE_WORD?1024:0);
        for(u16 i=0;i<b->count*16;i++){b->pixels[i]=D[b->stage+i];if(!(i&127))menu_results_service();}
    }
#endif
    return !cancelled();
}
static void submit_batch(Batch *b) {
    active_batch=b;transfer_count=b->runs;transfer_at=0;
#ifdef H40_RESULTS
    transfer_offset=0;
#endif
    upload_bytes=b->count*32;
    __asm__ volatile("" ::: "memory");
#ifdef H40_RESULTS
    upload_pending=visible?1:0;
#else
    upload_pending=1;
#endif
}
static u16 finish_batch(Batch *b) {
#ifdef H40_RESULTS
    if(!visible)while(transfer_at<transfer_count&&!cancelled()){
        u16 at=transfer_at,n=b->bytes[at]-transfer_offset;if(n>1024)n=1024;
        dma(0x300000UL+(u32)b->stage*2+b->source[at]+transfer_offset,b->dest[at]+transfer_offset,n);
        transfer_offset+=n;if(transfer_offset==b->bytes[at]){transfer_offset=0;transfer_at++;}
        menu_results_service();
    }
#endif
    while(upload_pending&&!cancelled()){
#ifdef H40_RESULTS
        menu_results_service();
#endif
    }
    if(cancelled()){upload_pending=0;return 0;}
    for(u16 i=0;i<b->count;i++)D[FLAGS_WORD+b->slots[i]]|=0x10;
    return 1;
}
static u16 uploads(void) {
    if(!pending_jobs)return !cancelled();
    overlay(0);
    u16 cursor=0,bank=0;batches[0].stage=STAGE_WORD;batches[1].stage=ALT_STAGE_WORD;
    if(!prepare_batch(&batches[0],&cursor))return 0;
    submit_batch(&batches[0]);
    while(pending_jobs) {
        u16 next=bank^1;
        if(!prepare_batch(&batches[next],&cursor))return 0;
        if(!finish_batch(&batches[bank]))return 0;
        submit_batch(&batches[next]);bank=next;
    }
    return finish_batch(&batches[bank]);
}
/* The SVP owns the working set, dictionary lookup, allocation and map
   relocation. The host passes only bounded geometry and ROM pointers. */
static u16 plan_map(u16 source,u16 width,u16 height,u16 stride,u16 plane,
                    u16 dest,const u16 *ids,u16 base,u16 ui) {
    overlay(1);u32 address=(u32)ids>>1;
    CFG[0]=source;CFG[1]=width;CFG[2]=height;CFG[3]=stride-width;
    CFG[4]=plane-stride*height;CFG[5]=dest;CFG[6]=address;CFG[7]=0x0800|(address>>16);
    CFG[8]=64-width;CFG[9]=2048-height*64;
    CFG[10]=base;CFG[11]=ui;
    address=(u32)clip->masks>>1;CFG[12]=address;CFG[13]=0x0800|(address>>16);
    svp(0x4000);pending_jobs=CFG[28];if(cancelled())return 0;
    svp(0x2000);return !cancelled();
}
#ifdef H40_RESULTS
static void results_statistics(const PortraitScene *);
static void results_stats_maps(const PortraitScene *);
#endif
static u16 prepare_ui(void);
static u16 open_scene(u16 index,u16 mode) {
    MARK(70);upload_pending=0;sequence_position=0;
    pending_jobs=0;svp(0x1000);new_ui=!(visible&&visible->index==index&&loaded_ui==index&&staged_ui==index);
    if(new_ui){scene_serial++;if(!scene_serial){scene_serial=1;map_serial[0]=map_serial[1]=0;}}
#ifdef H40_RESULTS
    loaded_result_scene=portrait_scenes[index];scene=&loaded_result_scene;
#else
    scene=&portrait_scenes[index];
#endif
    PortraitClip *working=visible&&visible->clip==&loaded_clips[0]?&loaded_clips[1]:&loaded_clips[0];
    *working=scene->clips[mode];clip=working;
    scene_index=index;scene_mode=mode;
    M[0]=index;M[1]=mode;M[2]=0;decoded_poses=decoded_reported=ui_prepared=0;
    MARK(71);
    if(new_ui) {
        MARK(86);
#ifdef H40_RESULTS
        results_statistics(scene);if(cancelled())return 0;results_quote(scene);if(cancelled())return 0;results_ids(scene);
#endif
        restore_ui(index);MARK(87);if(cancelled())return 0;
        if(!prepare_ui())return 0;
        for(u16 i=0;i<320;i++)D[SAT_WORD+i]=D[
#ifdef H40_RESULTS
            MAP_WORD
#else
            scene->patterns*16
#endif
            +4096+i];
#ifdef H40_RESULTS
        if(!uploads())return 0;
#endif
    }
    MARK(72);
    if(!clip->patterns)return 1;
    decode(clip->packed,clip->packed_words,clip->words-clip->patterns*16,EMPTY,CLIP_WORD+clip->patterns*16);
    for(u16 i=0;i<16;i++)D[CLIP_WORD+i]=0;
    for(u16 i=0;i<(clip->patterns+3)/4;i++)D[0x2800+i]=0;
    if(!ensure_pose(0))return 0;
    u16 meta=META_WORD;
    decode(clip->ids,clip->meta_packed_words,clip->patterns*2,EMPTY,meta);
    overlay(2);CFG[0]=1;CFG[1]=meta;CFG[2]=clip->patterns;block_command();
    working->ids=(const u16*)(0x300000UL+(u32)meta*2);
    working->masks=clip->ids+clip->patterns;
    MARK(73);MARK(74);
    overlay(1);u32 ids=(u32)clip->ids>>1,masks=(u32)clip->masks>>1;
    CFG[0]=ids;CFG[1]=0x0800|(ids>>16);CFG[2]=masks;CFG[3]=0x0800|(masks>>16);CFG[4]=clip->patterns;
    svp(0x0200);
#ifndef H40_RESULTS
    MARK(75);u16 status=SAT_WORD+scene->status_sprite*4+2;
    D[status]=0xe000| (1+mode*4);
#endif
    return 1;
}
static u16 prepare_ui(void) {
    if(!new_ui||ui_prepared)return !cancelled();
    MARK(76);
#ifdef H40_RESULTS
    results_stats_maps(scene);
#endif
    if(!plan_map(
#ifdef H40_RESULTS
        MAP_WORD,
#else
        scene->patterns*16,
#endif
        40,28,64,2048,MAP_WORD,scene->ids,0,1))return 0;
#ifdef H40_RESULTS
    results_prepare_controls();if(cancelled())return 0;
#endif
    staged_ui=scene_index;ui_prepared=1;M[35]++;MARK(77);return 1;
}
/* All poses and their original sequence are known. Among unreferenced
   patterns, evict the one needed farthest in the future. Current/next frames
   remain pinned; a bucket list makes allocation constant-time. */
static void predict_cache(u16 pose) {
    overlay(1);u16 priorities[8];for(u16 i=0;i<8;i++)priorities[i]=31;
    for(u16 d=scene->sequence_length;d;d--)
        priorities[scene->sequence[(sequence_position+d)%scene->sequence_length]-1]=d;
    CFG[0]=1<<pose;for(u16 i=0;i<8;i++)CFG[1+i]=priorities[i];
    svp(0x0100);
}
static u16 present(u16 pose,u32 due) {
    M[39]=refreshes;
    if(!ensure_pose(pose))return 0;
    if(!new_ui&&visible&&visible->clip==clip&&visible->pose==pose) {
        preparing=visible;M[2]=pose;M[40]=M[41]=M[42]=refreshes;
        for(u16 future=0;future<clip->poses&&refreshes+8<due;future++)
            if(!(decoded_poses&(1<<future))&&!ensure_pose(future))return 0;
        while(refreshes+1<due&&!cancelled()){
#ifdef H40_RESULTS
        menu_results_service();
#endif
    }
        if(cancelled())return 0;
        upload_pending=4;while(upload_pending&&!cancelled()){
#ifdef H40_RESULTS
        menu_results_service();
#endif
    }
        return !cancelled();
    }
    MARK(78);if(clip->patterns)predict_cache(pose);
    preparing=visible==&frames[0]?&frames[1]:&frames[0];Frame *f=preparing;
    f->scene=scene;f->clip=clip;f->index=scene_index;f->mode=scene_mode;f->pose=pose;f->epoch=working_epoch;
    f->map_base=visible&&visible->map_base==0x8000?0xc000:0x8000;
    f->map_full=map_serial[f->map_base==0xc000]!=scene_serial;
    M[2]=pose;
    u16 width=scene->tw/8,height=scene->th/8,cells=width*height*2;
    if(clip->patterns&&!plan_map(CLIP_WORD+clip->patterns*16+pose*cells,width,height,width,width*height,
        MAP_WORD+(scene->ty/8)*64+scene->tx/8,clip->ids,CLIP_WORD,0))return 0;
#ifdef H40_RESULTS
    if(!f->map_full){
        u16 *out=menu_results_clip_map();
        for(u16 plane=0;plane<2;plane++)for(u16 y=0;y<height;y++){
            const volatile u16 *in=D+MAP_WORD+plane*2048+(scene->ty/8+y)*64+scene->tx/8;
            for(u16 x=0;x<width;x++)*out++=*in++;
            menu_results_service();if(cancelled())return 0;
        }
    }
#endif
    if(f->map_full) {
        u16 common=(f->map_base==0xc000?56:0);
        for(u16 plane=0;plane<2;plane++) {
            u32 address=(u32)(portrait_common+(common+plane*28)*16)>>1;
            CFG[0]=address;CFG[1]=0x0800|(address>>16);CFG[2]=MAP_WORD+plane*2048+40;CFG[3]=28;
            svp(0x0800);
        }
    }
    M[40]=refreshes;MARK(79);
    if(cancelled())return 0;
    set_schedule(f);MARK(80);if(!uploads())return 0;M[41]=refreshes;MARK(81);MARK(82);upload_row=0;
#ifdef H40_RESULTS
    if(!visible){
        for(u16 plane=0;plane<2;plane++)for(u16 part=0;part<4;part++){
            dma(0x300000UL+(u32)(MAP_WORD+plane*2048+part*448)*2,f->map_base+plane*0x2000+part*896,896);
            menu_results_service();if(cancelled())return 0;
        }
        controls_map_form[f->map_base==0xc000]=controls_prepared;
    }else
#endif
    {__asm__ volatile("" ::: "memory");upload_pending=2;}
    while(upload_pending&&!cancelled()){
#ifdef H40_RESULTS
        menu_results_service();
#endif
    }
    if(cancelled()){upload_pending=0;return 0;}
    M[42]=refreshes;MARK(83);
    while(refreshes+1<due&&!cancelled()){
#ifdef H40_RESULTS
        menu_results_service();
#endif
    }
    if(cancelled())return 0;
    __asm__ volatile("" ::: "memory");upload_pending=3;
    while(upload_pending&&!cancelled()){
#ifdef H40_RESULTS
        menu_results_service();
#endif
    }
    if(visible!=f){upload_pending=0;return 0;}
    map_serial[f->map_base==0xc000]=scene_serial;
    CFG[0]=new_ui;svp(0x0080);
    new_ui=0;return !cancelled();
}
#ifdef H40_RESULTS
#include "h40_results_runtime.inc"
#else
void main(void) {
    RESULT=0;for(u16 i=0;i<40;i++)M[i]=0;
    portrait_irq_handler=portrait_irq_idle;
    u32 timeout=8000000;while(!(STATUS&1)&&--timeout){
#ifdef H40_RESULTS
        menu_results_service();
#endif
    }
    if(!timeout||XST!=0xb007)fail(1);
    pad_init();portrait_video_init();region_rate=(W(0xa10000)&0x40)?50:60;
    working_epoch=desired_epoch;D[0xfffe]=desired_epoch;
#if PORTRAIT_AUTOTEST
    for(u16 index=0;index<PORTRAIT_SCENES;index++)for(u16 mode=0;mode<4;mode++) {
        open_scene(index,mode);prepare_ui();
        for(u16 pose=0;pose<clip->poses;pose++) {
            present(pose,0);u32 until=refreshes+3;while(refreshes<until){}
            M[14]=visible->bands;MARK(44);
        }
    }
    /* Measure the original sequence at the target cadence after one warm-up
       loop, using the most expensive raster mode for every result clip. */
    for(u16 index=0;index<PORTRAIT_SCENES;index++)if(index%3) {
        open_scene(index,3);prepare_ui();present(0,0);
        u32 next=shown_refresh+region_rate/5;
        for(u16 loop=0;loop<2;loop++) {
            if(loop)MARK(61);else MARK(60);
            for(u16 step=1;step<=scene->sequence_length;step++) {
                sequence_position=step%scene->sequence_length;
                present(scene->sequence[sequence_position]-1,next);
                next=shown_refresh+region_rate/5;
            }
        }
        MARK(62);
    }
    RESULT=0x53565021;MARK(40);for(;;){}
#else
    u16 step=0;u32 next=0;
    for(;;) {
        if(!visible||working_epoch!=desired_epoch) {
            u16 epoch,index,mode;
            do {epoch=desired_epoch;index=desired_opponent*3+desired_view;mode=desired_mode;}while(epoch!=desired_epoch);
            working_epoch=epoch;M[30]=epoch;MARK(55);
            if(!open_scene(index,mode)||!prepare_ui())continue;
            step=0;if(!present(0,0))continue;
            next=shown_refresh+region_rate/5;
        }
        if(scene_index%3) {
            step=(step+1)%scene->sequence_length;
            sequence_position=step;
            if(!present(scene->sequence[step]-1,next))continue;
            next=shown_refresh+region_rate/5;
        } else {
            __asm__ volatile("stop #0x2000" ::: "memory");
        }
    }
#endif
}

#endif
