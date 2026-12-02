#include "editor_renderer.h"
#include "editor_name_layout.h"
#include "editor_assets.h"
#include "genesis.h"
#define DYNAMIC_BASE (EDITOR_ART_COUNT+128)
#define DYNAMIC_COUNT EDITOR_DYNAMIC_COUNT
enum { COMMANDS=46, BATCH_UPLOADS=64, SLOT_NAME_SOURCE=0x8001 };
typedef char patterns_below_cursor[(DYNAMIC_BASE+DYNAMIC_COUNT<=1507)?1:-1];
typedef char pinned_patterns_fit[(EDITOR_UI_FAMILY_BOUND+EDITOR_UI_BACKGROUND_BOUND+BATCH_UPLOADS<=DYNAMIC_COUNT)?1:-1];
typedef char vram_patterns_fit[(EDITOR_UI_DYNAMIC_BOUND+BATCH_UPLOADS<=DYNAMIC_COUNT)?1:-1];
/* A command can span 320 pixels horizontally, but at most 224 vertically. */
typedef struct __attribute__((packed,aligned(2))) {u16 x,w;const char *text;u8 y,h,code,kind,color,font;} Draw;
typedef struct {
    u16 sources[DYNAMIC_COUNT],hashes[DYNAMIC_COUNT],baked_slots[EDITOR_BAKED_COUNT];
    u8 hash_index[768],cached[(DYNAMIC_COUNT+7)/8];u16 hash_used,next_free;
    u16 staged[BATCH_UPLOADS][16] __attribute__((aligned(4)));
    u16 uploads[BATCH_UPLOADS],upload_count;
    u16 committed[DYNAMIC_COUNT] __attribute__((aligned(4)));
    u16 next_refs[DYNAMIC_COUNT] __attribute__((aligned(4)));
    u8 pinned[(DYNAMIC_COUNT+7)/8];
    u8 background_pinned[(DYNAMIC_COUNT+7)/8];
    u16 dirty_first[2],dirty_last[2];
    Draw commands[COMMANDS],previous[COMMANDS];u16 count,selection,left,top,sw,sh;
    u16 valid,old_count,old_selection,old_left,old_top,old_sw,old_sh;
    u16 last_dialog,last_page,last_vx,last_vy,last_generation;
    u16 last_focus,last_py,last_button,last_selected,last_terrain,last_error,last_choice,last_caret,last_name_valid,snapshot_stale;
    char old_names[81];
    char numbers[8][3];
    u16 family_dialog,family_words,family_count,slot_footer;
    u16 last_column,last_row,last_px,background_valid,background_state[13],background_left,background_top,background_right,background_bottom;
    u8 family_states[8];
    u16 native_index[1024],native_used,native_next;
    u16 helper_valid,helper_preparing,helper_sequence;
    u8 helper_slots[(DYNAMIC_COUNT+7)/8];
#ifdef H40_OPTIONS
    u16 options_cached,options_choice[2],options_warm_cells,options_warm_slots;
#endif
} Paint;
typedef char editor_paint_arena_fits[(sizeof(Paint)<=sizeof(EditorWorkspace)-EDITOR_INPUT_QUEUE_BYTES)?1:-1];
#ifdef __m68k__
#define editor_reference_mode 0
#else
u16 editor_reference_mode;
#endif
EditorWorkspace editor_workspace;
u16 editor_pool_used,editor_error;
u16 editor_render_cells,editor_render_uploads,editor_cache_reclaims;
u16 editor_baked_decodes,editor_baked_misses,editor_baked_hits;
void __attribute__((noinline)) editor_baked_read(u16 *words,u16 id) {
    const u16 *source=editor_baked_data+EDITOR_BAKED_OFFSET(id);
    u16 mask=*source++,left=0,right=0;
    editor_baked_decodes++;
    /* Fixed bit tests avoid sixteen loop/shift/row-history updates per miss. */
#define HALF(i,previous) do{if(mask&(0x8000u>>(i)))previous=*source++;words[i]=previous;}while(0)
    HALF(0,left);HALF(1,right);HALF(2,left);HALF(3,right);
    HALF(4,left);HALF(5,right);HALF(6,left);HALF(7,right);
    HALF(8,left);HALF(9,right);HALF(10,left);HALF(11,right);
    HALF(12,left);HALF(13,right);HALF(14,left);HALF(15,right);
#undef HALF
}
/* Word counts cover all 1,120 visible cells plus a pending batch.
   Keep the 16 KiB shared painter/route arena and the 8 KiB stack reserve. */
static Paint *paint(void);
#define editor_pattern_refs (paint()->committed)
u16 *editor_refs(void){return editor_pattern_refs;}
typedef struct {u16 defer_names;} Batch;
typedef struct {u8 count,ids[COMMANDS];} RowCommands;
typedef struct {u16 unused;} BaseTiles;
typedef u32 CopyWord __attribute__((may_alias,aligned(2)));
static Paint *paint(void){return (Paint *)&editor_workspace;}
#define helper_plan editor_help_plan()
#define helper_counts (editor_dialog_cache()+1536)
#define helper_jobs (editor_dialog_cache()+2560)
static void helper_job(u16 operation) {
    Paint *p=paint();
#ifdef __m68k__
    volatile u16 *cfg=(volatile u16 *)0x31f3c0UL;
    cfg[0]=operation;cfg[1]=p->upload_count;cfg[2]=DYNAMIC_BASE;
    u32 title=(u32)(editor_base_names+144)>>1;cfg[3]=title;cfg[4]=0x0800|(title>>16);
    u16 request=0x5000|((++p->helper_sequence)&4095);XST=request;svp_wait(request);
    if(cfg[0]==65535)editor_error=4;
    if(operation==2)editor_baked_decodes+=p->upload_count;
#else
    if(operation==0) {
        for(u16 i=0;i<EDITOR_PLANE_WORDS;i++)editor_background_cache()[i]=editor_shadow()[i];
        for(u16 i=0;i<DYNAMIC_COUNT;i++)editor_background_cache()[EDITOR_PLANE_WORDS+i]=helper_counts[i];
    } else if(operation==1) {
        for(u16 y=0;y<16;y++)for(u16 x=0;x<28;x++) {
            u16 at=(y+7)*64+x+6,old=(editor_shadow()[at]&2047)-DYNAMIC_BASE,name=helper_plan[y*28+x],next=(name&2047)-DYNAMIC_BASE;
            if(old<DYNAMIC_COUNT){if(!helper_counts[old])editor_error=3;else helper_counts[old]--;}
            if(next<DYNAMIC_COUNT)helper_counts[next]++;
            editor_shadow()[at]=name;editor_shadow()[EDITOR_PLANE_WORDS+at]=0;
        }
        for(u16 y=3;y<6;y++)for(u16 x=24;x<38;x++) {
            u16 at=y*64+x,old=(editor_shadow()[at]&2047)-DYNAMIC_BASE;
            if(old<DYNAMIC_COUNT){if(!helper_counts[old])editor_error=3;else helper_counts[old]--;}
            editor_shadow()[at]=editor_base_names[y*40+x]|0x6000;
        }
    } else for(u16 i=0;i<p->upload_count;i++)editor_baked_read((u16 *)(editor_dialog_cache()+i*16),p->sources[p->uploads[i]]-1);
#endif
}
static void helper_refs(u16 upload) {
    CopyWord *local=(CopyWord *)paint()->next_refs;volatile CopyWord *board=(volatile CopyWord *)helper_counts;
#define COPY4(dst,src) do{dst[0]=src[0];dst[1]=src[1];dst[2]=src[2];dst[3]=src[3];dst+=4;src+=4;}while(0)
    if(upload)for(u16 i=0;i<DYNAMIC_COUNT/8;i++)COPY4(board,local);
    else for(u16 i=0;i<DYNAMIC_COUNT/8;i++)COPY4(local,board);
#undef COPY4
}
static volatile u16 *shadow(u16 plane){return editor_shadow()+plane*EDITOR_PLANE_WORDS;}
static u16 baked_slot(u16 i){return paint()->baked_slots[i];}
static void set_baked_slot(u16 i,u16 value){paint()->baked_slots[i]=value;}
static u16 same_pattern(u16 n,const u16 *words) {
    Paint *p=paint();u16 scratch[16];const u16 *source;
    if(!(p->sources[n]&0x8000)){editor_baked_read(scratch,p->sources[n]-1);source=scratch;}
    else {
        source=0;
        for(u16 i=0;i<p->upload_count;i++)if(p->uploads[i]==n){source=p->staged[i];break;}
        if(!source){editor_vram_read_words((DYNAMIC_BASE+n)*32,scratch,16);source=scratch;}
    }
    for(u16 i=0;i<16;i++)if(source[i]!=words[i])return 0;return 1;
}
static u16 index_get(u16 i) {
    u8 *t=paint()->hash_index;u16 n=i+i/2;
    return (i&1)?((t[n]&15)<<8)|t[n+1]:(t[n]<<4)|(t[n+1]>>4);
}
static void index_set(u16 i,u16 value) {
    u8 *t=paint()->hash_index;u16 n=i+i/2;
    if(i&1){t[n]=(t[n]&240)|(value>>8);t[n+1]=value;}
    else {t[n]=value>>4;t[n+1]=(t[n+1]&15)|(value<<4);}
}
static u16 hash_words(const u16 *words){u16 h=0;for(u16 i=0;i<16;i++)h=(h*33)^words[i];return h^(h>>7)^(h>>13);}
static void reset_index(void) {
    Paint *p=paint();for(u16 i=0;i<768;i++)p->hash_index[i]=0;
    for(u16 i=0;i<(DYNAMIC_COUNT+7)/8;i++)p->cached[i]=0;p->hash_used=p->next_free=0;
}
static __inline__ u16 count_get(const u16 *counts,u16 i){return counts[i];}
static u16 refs(u16 i){Paint *p=paint();return count_get(editor_pattern_refs,i)||count_get(p->next_refs,i)||((p->pinned[i>>3]|p->background_pinned[i>>3])&(1<<(i&7)));}
static void rebuild_index(void) {
    Paint *p=paint();reset_index();
    for(u16 n=0;n<editor_pool_used;n++)if(refs(n)&&p->sources[n]==0x8000) {
        u16 at=p->hashes[n]&511;while(index_get(at))at=(at+1)&511;
        index_set(at,n+1);p->cached[n>>3]|=1<<(n&7);p->hash_used++;
    }
}
static __inline__ __attribute__((always_inline)) void use(u16 name,s16 delta) {
    u16 i=(name&2047)-DYNAMIC_BASE;if(i>=DYNAMIC_COUNT)return;
    u16 *counts=paint()->next_refs;
    if(delta<0&&!counts[i]){editor_error=3;return;}counts[i]+=delta;
}
static void clean_ranges(void){Paint *p=paint();for(u16 plane=0;plane<2;plane++){p->dirty_first[plane]=EDITOR_PLANE_WORDS;p->dirty_last[plane]=0;}}
static void flush(Batch *batch) {
    Paint *p=paint();EditorVramRun runs[2];u16 count=0;
    if(!batch->defer_names)for(u16 plane=0;plane<2;plane++)if(p->dirty_last[plane]>p->dirty_first[plane]) {
        runs[count].offset=plane*EDITOR_PLANE_WORDS+p->dirty_first[plane];runs[count++].count=p->dirty_last[plane]-p->dirty_first[plane];
    }
    if(!count&&!p->upload_count)return;
    if(p->helper_preparing==1&&p->upload_count)helper_job(2);
    editor_commit_frame(editor_shadow(),runs,count,p->uploads,p->helper_preparing?(const u16 (*)[16])editor_dialog_cache():p->staged,p->upload_count);
    if(!batch->defer_names){
        for(u16 i=0;i<EDITOR_REF_BYTES/4;i++)((CopyWord *)editor_pattern_refs)[i]=((const CopyWord *)p->next_refs)[i];
        clean_ranges();
    }
    for(u16 i=0;i<count;i++)editor_render_cells+=runs[i].count;
    editor_render_uploads+=p->upload_count;p->upload_count=0;
}
static __inline__ __attribute__((always_inline)) void queue(Batch *batch,u16 x,u16 y,u16 a,u16 b) {
    (void)batch;Paint *p=paint();u16 n=y*64+x,values[2]={a,b};volatile u16 *names=editor_shadow();
    for(u16 plane=0;plane<2;plane++,names+=EDITOR_PLANE_WORDS)if(names[n]!=values[plane]) {
        if(!plane){use(names[n],-1);use(a,1);}
        names[n]=values[plane];
        if(n<p->dirty_first[plane])p->dirty_first[plane]=n;
        if(n+1>p->dirty_last[plane])p->dirty_last[plane]=n+1;
    }
}
static u16 width(const char *s,u16 font){u16 n=0;while(*s)n+=editor_advances[font][(u8)*s++];return n;}
static void command(u16 kind,u16 x,u16 y,u16 w,u16 h,u16 color,u16 font,const char *s,u16 code) {
    Paint *p=paint();if(p->count==COMMANDS){editor_error=1;return;}
    Draw *d=p->commands+p->count++;d->kind=kind;d->x=x;d->y=y;d->w=w;d->h=h;d->color=color;d->font=font;d->text=s;d->code=code;
}
static void fill(u16 x,u16 y,u16 w,u16 h,u16 c){command(0,x,y,w,h,c,0,0,0);}
static void text(const char *s,u16 x,u16 y,u16 c,u16 f){command(1,x,y,width(s,f),8,c,f,s,0);}
static void glyph(u8 c,u16 x,u16 y,u16 color){command(2,x,y,8,8,color,0,0,c);}
static void outline(u16 x,u16 y,u16 w,u16 h,u16 c){fill(x,y,w,1,c);fill(x,y+h-1,w,1,c);fill(x,y,1,h,c);fill(x+w-1,y,1,h,c);}
static void window(u16 x,u16 y,u16 w,u16 h,const char *title,u16 black,u16 border){
    u16 left=x&~7,top=y&~7;
    w=((x+w+7)&~7)-left;h=((y+h+7)&~7)-top;
    fill(left,top,w,h,black);
    outline(left+4,top+4,w-7,h-7,border);
    text(title,x+8,y+8,15,0);
}
static void panel(u16 x,u16 y,u16 w,u16 h,const char *title){window(x,y,w,h,title,0,4);}
static void footer(u16 label,u16 x,u16 y,u16 ink){
    text(ui_prompt_text(label),x,y,ink,1);
}
#ifdef H40_OPTIONS
static u16 standalone(Editor *e){return e->options_version!=0;}
enum { OPTIONS_BLACK=14, OPTIONS_RED=4 };
static const char *const options_labels[]={"Track Management","View Saved Replay","Reset High Scores"};
static void options_title(const char *line,u16 y){
    u16 x=(320-width(line,0))/2;
    text(line,x+1,y+1,OPTIONS_BLACK,0);text(line,x,y,15,0);
}
static void options_commands(Editor *e){
    options_title("Stunts SVP",18);
    if(*e->options_version)options_title(e->options_version,28);
    if(e->dialog==ED_OPTIONS){
        /* DOS chrome and text padding, with the panel centered for this row count. */
        fill(64,OPTIONS_PANEL_TOP,UI_OPTIONS_PANEL_WIDTH,OPTIONS_PANEL_HEIGHT,OPTIONS_BLACK);
        outline(68,OPTIONS_PANEL_TOP+4,185,OPTIONS_PANEL_HEIGHT-7,OPTIONS_RED);
        text("Options",OPTIONS_X,OPTIONS_PANEL_TOP+UI_OPTIONS_TITLE_Y,15,0);
        for(u16 i=0;i<OPTION_COUNT;i++){
            u16 y=OPTIONS_Y+i*OPTIONS_ROW;
            fill(OPTIONS_X,y,width(options_labels[i],0),8,i&1?12:13);
            text(options_labels[i],OPTIONS_X,y,i&1?11:15,0);
        }
        footer(UI_PROMPT_SELECT,OPTIONS_X,OPTIONS_PANEL_TOP+OPTIONS_PANEL_HEIGHT-UI_OPTIONS_FOOTER_INSET,15);
        footer(UI_PROMPT_DONE,OPTIONS_X+UI_OPTIONS_FOOTER_SECOND_X,OPTIONS_PANEL_TOP+OPTIONS_PANEL_HEIGHT-UI_OPTIONS_FOOTER_INSET,15);
    }else if(e->dialog==ED_RESET_SCORES){
        window(56,72,208,72,"Reset High Scores?",OPTIONS_BLACK,OPTIONS_RED);
        text("All high scores",64,98,15,0);
        text("will be erased.",64,108,15,0);
        footer(UI_PROMPT_NO,64,OPTIONS_CONFIRM_Y,15);
        footer(UI_PROMPT_YES,64+UI_OPTIONS_FOOTER_SECOND_X,OPTIONS_CONFIRM_Y,15);
    }else if(e->dialog==ED_MESSAGE){
        window(32,96,256,56,e->message_title,OPTIONS_BLACK,OPTIONS_RED);
        footer(UI_PROMPT_CLOSE,40,136,15);
    }
}
/* A ten-pixel line pitch can put two labels in one tile. Alternate ink and
   paper slots so each focus palette inverts only one label in that tile. */
#endif
static void bar(u16 x,u16 y,u16 w,u16 h,u16 at,u16 visible,u16 total) {
    fill(x,y,w,h,0);u16 length=w>h?w:h,start=(u32)length*at/total,end=(u32)length*(at+visible)/total;
    if(w>h)fill(x+start,y,end-start,h,15);else fill(x,y+start,w,end-start,15);
}
static void number(u16 i){Paint *p=paint();p->numbers[i][0]='0';p->numbers[i][1]='1'+i;p->numbers[i][2]=0;}
static u16 owns_replay(Editor *e,u16 slot){SaveReplay r;return save_replay_info(e->store,&r)&&r.source==1&&r.track==slot;}
static void commands(Editor *e,u16 choice,u16 caret) {
    Paint *p=paint();p->count=0;
#ifdef H40_OPTIONS
    u16 options=e->options_version!=0;
    u16 black=options?OPTIONS_BLACK:0,border=OPTIONS_RED;
    if(options) {
        options_commands(e);
        if(e->dialog!=ED_MANAGE&&e->dialog!=ED_DELETE)return;
    }else
#else
    const u16 black=0,border=4;
#endif
    {
    bar(33,172,137,5,e->vx,9,30);bar(180,24,5,144,e->vy,9,30);bar(201,153,95,5,e->page,1,11);
    const char *label=e->terrain?"Terrain":editor_labels[e->selected<186?e->selected:0];
    static const char *const errors[]={"","Piece crosses map edge","Cannot place on water","Road must match slope","Cannot place on corner"};
    if(e->placement_error<5&&e->placement_error)label=errors[e->placement_error];
    fill(32,192,160,8,0);text(label,32,192,15,width(label,0)<=160?0:1);
    }
    if(e->dialog==ED_HORIZON||e->dialog==ED_TERRAIN) {
        static const char *const horizons[]={"Desert","Tropical","Alpine","City","Country"};
        u16 terrain=e->dialog==ED_TERRAIN,count=terrain?ED_TERRAIN_COUNT:ED_HORIZON_COUNT;
        const char *const *choices=terrain?editor_terrain_preset_labels:horizons;
        panel(80,ED_HORIZON_TOP,160,ED_HORIZON_HEIGHT,terrain?"Select Terrain":"Select Horizon");
        if(choice<count)fill(88,ED_HORIZON_FIRST_Y-1+choice*UI_OPTIONS_ROW,144,10,15);
        for(u16 i=0;i<count;i++){u16 y=ED_HORIZON_FIRST_Y+i*UI_OPTIONS_ROW;text(choices[i],92,y,i==choice?0:15,0);}
        footer(UI_PROMPT_SET,88,ED_HORIZON_FOOTER_Y,15);
        footer(UI_PROMPT_CANCEL,88+UI_OPTIONS_FOOTER_SECOND_X,ED_HORIZON_FOOTER_Y,15);
    } else if(e->dialog==ED_LOAD||e->dialog==ED_SLOTS||e->dialog==ED_MANAGE) {
        u16 manage=e->dialog==ED_MANAGE;
        window(52,manage?UI_OPTIONS_MANAGE_TOP:32,216,manage?UI_OPTIONS_MANAGE_HEIGHT:160,
            e->dialog==ED_LOAD?"Load Track":manage?"Track Management":"Save Track",black,border);
        if(!manage)text("8 track slots / 1 replay reserved",60,54,7,1);
        fill(58,manage?UI_OPTIONS_MANAGE_TOP+24:65,204,1,border);
        if(!manage&&choice<8)fill(60,70+choice*12,200,10,15);
        for(u16 i=0;i<8;i++) {
            SaveSlot *s=e->store->slots+i;
            u16 y=(manage?ED_MANAGE_FIRST_Y:ED_SLOT_FIRST_Y)+1+i*ED_SLOT_PITCH;
            u16 ink=i==choice?black:15,empty=i==choice?black:7;
            if(manage){
                fill(60,y-1,200,10,i&1?12:13);
                ink=i&1?11:15;empty=i&1?6:7;
            }
            number(i);text(p->numbers[i],64,y,ink,1);
            text(s->state==SAVE_TRACK?s->name:s->state==SAVE_DAMAGED?"Damaged":"Empty",88,y,
                 (s->state==SAVE_EMPTY||s->state==SAVE_DELETED)?empty:ink,0);
            if(s->state==SAVE_TRACK){
                text("Saved",210,y,ink,1);
                if(!manage&&i==choice)glyph('X',EDITOR_SLOT_DELETE_X,y,4);
            }
        }
        if(manage) {
            footer(UI_PROMPT_DELETE,60,ED_MANAGE_FOOTER_Y,7);
            footer(UI_PROMPT_BACK,60+UI_OPTIONS_FOOTER_SECOND_X,ED_MANAGE_FOOTER_Y,15);
        }else{
            if(e->dialog==ED_SLOTS)footer(UI_PROMPT_SAVE_SLOT,60,ED_SLOT_PRIMARY_Y,15);
            else if(e->store->slots[choice<8?choice:0].state==SAVE_TRACK)footer(UI_PROMPT_LOAD,60,ED_SLOT_PRIMARY_Y,15);
            else text("A: Unavailable",60,ED_SLOT_PRIMARY_Y,7,1);
            footer(UI_PROMPT_CANCEL,60,ED_SLOT_FOOTER_Y,15);
            footer(UI_PROMPT_DELETE_SHORTCUT,60+UI_OPTIONS_FOOTER_SECOND_X,ED_SLOT_FOOTER_Y,7);
        }
    } else if(e->dialog==ED_NAME) {
        panel(NAME_PANEL_X,NAME_PANEL_Y,NAME_PANEL_W,NAME_PANEL_H,"Name Track");
        number(e->slot);text("Track slot",60,77,7,1);text(p->numbers[e->slot],111,77,7,1);
        name_cells(e->name,caret,editor_advances[0],fill,glyph);
        name_hints(save_name_valid(e->name),text);
    } else if(e->dialog==ED_REPLACE||e->dialog==ED_DELETE) {
        u16 deleting=e->dialog==ED_DELETE;
        u16 y=deleting?ED_DELETE_FOOTER_Y:ED_REPLACE_FOOTER_Y;
        window(52,64,216,y+UI_OPTIONS_FOOTER_INSET-64,deleting?"Delete Track?":"Replace Track?",black,border);
        number(e->slot);text("Slot",60,88,15,1);text(p->numbers[e->slot],83,88,15,1);text(e->store->slots[e->slot].name,104,88,15,1);
        if(!deleting){text("with",60,99,15,1);text(e->name,85,99,15,1);}
        if(owns_replay(e,e->slot))text("Its saved replay will be deleted.",60,deleting?99:110,7,1);
        footer(deleting?UI_PROMPT_DELETE:UI_PROMPT_REPLACE,60,y,15);
        footer(UI_PROMPT_CANCEL,60+UI_OPTIONS_FOOTER_SECOND_X,y,15);
    } else if(e->dialog==ED_CHANGED) {
        static const char *const choices[]={"Save First","Discard"};
        panel(48,ED_CHANGED_TOP,224,ED_CHANGED_HEIGHT,"Track has been changed");
        if(choice<ED_UNSAVED_COUNT)fill(ED_CHANGED_X,ED_CHANGED_FIRST_Y-1+choice*UI_OPTIONS_ROW,200,10,15);
        for(u16 i=0;i<ED_UNSAVED_COUNT;i++){u16 y=ED_CHANGED_FIRST_Y+i*UI_OPTIONS_ROW;text(choices[i],ED_CHANGED_X,y,i==choice?0:15,0);}
        footer(UI_PROMPT_SELECT,ED_CHANGED_X,ED_CHANGED_FOOTER_Y,15);
        footer(UI_PROMPT_CANCEL,ED_CHANGED_X+UI_OPTIONS_FOOTER_SECOND_X,ED_CHANGED_FOOTER_Y,15);
    } else if(e->dialog==ED_UNSAVED) {
        static const char *const choices[]={"Save First","Leave unsaved"};
        fill(ED_UNSAVED_LEFT,ED_UNSAVED_TOP,UI_OPTIONS_PANEL_WIDTH,ED_UNSAVED_HEIGHT,0);
        outline(ED_UNSAVED_LEFT+4,ED_UNSAVED_TOP+4,UI_OPTIONS_PANEL_WIDTH-7,ED_UNSAVED_HEIGHT-7,border);
        text("Track not saved",ED_UNSAVED_X,ED_UNSAVED_TOP+UI_OPTIONS_TITLE_Y,15,0);
        for(u16 i=0;i<ED_UNSAVED_COUNT;i++){
            u16 y=ED_UNSAVED_Y+i*UI_OPTIONS_ROW;
            if(i==choice)fill(ED_UNSAVED_X,y,width(choices[i],0),8,15);
            text(choices[i],ED_UNSAVED_X,y,i==choice?0:15,0);
        }
        u16 y=ED_UNSAVED_TOP+ED_UNSAVED_HEIGHT-UI_OPTIONS_FOOTER_INSET;
        footer(UI_PROMPT_SELECT,ED_UNSAVED_X,y,15);
        footer(UI_PROMPT_CANCEL,ED_UNSAVED_X+UI_OPTIONS_FOOTER_SECOND_X,y,15);
    } else if(e->dialog==ED_HELP) {
        static const char *const lines[]={"Port 1: Pad   Port 2: Sega / Mega Mouse","A / Left: Place   B / Right: Erase","C: Map / Picker / Buttons","Picker bottom: Left/Right changes page","Terrain follows the last piece page","Start: Done"};
        panel(48,56,224,128,"Controls");for(u16 i=0;i<6;i++)text(lines[i],56,84+i*13,15,1);
        footer(UI_PROMPT_CLOSE,56,ED_HELP_FOOTER_Y,15);
    } else if(e->dialog==ED_MESSAGE) {
        panel(48,80,224,64,e->message_title?e->message_title:"Track Editor");
        if(e->message)text(e->message,56,108,15,1);
        footer(UI_PROMPT_CLOSE,56,ED_MESSAGE_FOOTER_Y,15);
    }
}
static inline const u16 *editor_page_row(const EditorUiPage *page,u16 row) {
    return (const u16 *)((const u8 *)editor_ui_names+(s16)page->rows[row]);
}
static u16 meta_name(const EditorMetatile *m,u16 x,u16 y){return x<m->width&&y<m->height?m->names[y*m->width+x]:0;}
static const EditorMetatile *foreground(u16 id,u16 terrain){return id==84?editor_pipe+terrain:editor_foreground+id;}
static void base_names(Editor *e,BaseTiles *base,u16 tx,u16 ty,u16 *a,u16 *b) {
    *a=*b=0;
#ifdef H40_OPTIONS
    if(standalone(e))return;
#endif
    u16 ui=editor_base_names[ty*40+tx];if(ui!=65535){*a=ui|0x6000;return;}
    if(tx>=4&&tx<22&&ty>=3&&ty<21) {
        (void)base;u16 at=(e->vy*2+ty-3)*60+e->vx*2+tx-4;
        volatile u16 *map=editor_map_cache();*a=map[at];*b=map[3600+at];
    }
    if(tx>=25&&tx<37&&ty>=7&&ty<19) {
        u16 index=(ty-7)*12+tx-25;
        *a=editor_picker_foreground[e->page][index];*b=editor_picker_background[e->page==10][index];
    }
}
static const u16 masks[16]={0,15,240,255,3840,3855,4080,4095,61440,61455,61680,61695,65280,65295,65520,65535};
static const u16 starts[5]={65535,4095,255,15,0},ends[5]={0,61440,65280,65520,65535};
static inline const EditorDecoded *decoded_tile(u16 name) {
    u16 index=editor_decoded_index[name&2047];
    u16 attr=name>>11;
    if(index&0x8000)return editor_decoded+editor_decoded_variants[(index&0x7fff)+attr];
    return editor_decoded+((index>>10)==attr?(index&1023):0);
}
/* Offsets are pre-scaled so the 68000 can load a complete native row
   with one indexed 32-bit read. The test host stores its u16s in LE order. */
static inline u32 editor_row(u16 offset) {
    u32 pixels = *(const CopyWord *)((const u8 *)editor_decoded_rows+(s16)offset);
#if __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
    pixels=pixels<<16|pixels>>16;
#endif
    return pixels;
}
static __attribute__((optimize("O3"))) void compose(u16 *words,u16 a,u16 b) {
    u16 id=a&2047;
    if(id>=EDITOR_ART_COUNT) {
        const u16 *source=editor_ui_patterns+(id-EDITOR_ART_COUNT)*16;
        for(u16 i=0;i<16;i++)words[i]=source[i];return;
    }
    const EditorDecoded *top=decoded_tile(a),*bottom=decoded_tile(b);
    CopyWord *out=(CopyWord *)words;
    if(!id || !(b&2047)) {
        const u16 *rows=id?top->rows:bottom->rows;
        for(u16 i=0;i<8;i++)out[i]=editor_row(rows[i]);
        return;
    }
    const u8 *coverage=editor_decoded_masks[top->mask];
    for(u16 i=0;i<8;i++) {
        u32 mask=editor_decoded_mask_words[coverage[i]];
#if __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
        mask=mask<<16|mask>>16;
#endif
        out[i]=(editor_row(top->rows[i])&mask)|(editor_row(bottom->rows[i])&~mask);
    }
}
static void fill_tile(u16 *words,u16 tx,u16 ty,u16 x,u16 y,u16 w,u16 h,u16 color,u16 exclusive) {
    u16 left=x>tx?x-tx:0,right=x+w<tx+8?x+w-tx:8,top=y>ty?y-ty:0,bottom=y+h<ty+8?y+h-ty:8;
    color*=0x1111;
    for(u16 half=0;half<2;half++) {
        u16 begin=left>half*4?left-half*4:0,end=right>half*4?right-half*4:0;
        if(begin>4)begin=4;if(end>4)end=4;u16 mask=starts[begin]&ends[end];
        if(!mask)continue;
        for(u16 row=top;row<bottom;row++) {
            u16 *word=words+row*2+half;
            if(exclusive)*word^=color&mask;else *word=(*word&~mask)|(color&mask);
        }
    }
}
static void glyph_tile(u16 *words,u16 tx,u16 ty,u16 gx,u16 gy,u8 ch,u16 color,u16 font) {
    u16 first=gy<ty?ty-gy:0,last=gy+8>ty+8?ty+8-gy:8;
    const u8 *source=editor_glyph(font,ch)+first;u16 *out=words+(gy+first-ty)*2;u16 ink=color*0x1111;
    for(u16 row=first;row<last;row++,out+=2) {
        u16 bits=*source++;if(gx>=tx)bits>>=gx-tx;else bits=(bits<<(tx-gx))&255;
        u16 left=masks[bits>>4],right=masks[bits&15];
        if(!color){out[0]&=~left;out[1]&=~right;}
        else if(color==15){out[0]|=left;out[1]|=right;}
        else {out[0]=(out[0]&~left)|(ink&left);out[1]=(out[1]&~right)|(ink&right);}
    }
}
static void selection(Editor *e) {
    Paint *p=paint();p->selection=0;if(e->dialog||e->focus==ED_BUTTONS)return;
    if(e->focus==ED_MAP) {
        s16 cx=e->column-e->vx,cy=e->row-e->vy;if(cx<0||cy<0||cx>=9||cy>=9)return;
        p->left=32+cx*16;p->top=23+cy*16;p->sw=e->terrain?1:1+!!(editor_multi[e->selected]&2);p->sh=e->terrain?1:1+!!(editor_multi[e->selected]&1);
        if(cx+p->sw>9)p->sw=9-cx;if(cy+p->sh>9)p->sh=9-cy;p->sw*=16;p->sh*=16;
    } else if(e->py==6){p->left=201;p->top=152;p->sw=95;p->sh=5;}
    else return; /* Whole-part hover and retained selection use sprites. */
    p->selection=1;
}
static void reset_cache(void) {
    Paint *p=paint();editor_pool_used=0;reset_index();
    for(u16 i=0;i<DYNAMIC_COUNT;i++)p->sources[i]=0;
    
    for(u16 i=0;i<EDITOR_BAKED_COUNT;i++)p->baked_slots[i]=0;

    for(u16 i=0;i<(DYNAMIC_COUNT+7)/8;i++)p->pinned[i]=0;
    p->family_dialog=0;
    p->helper_valid=p->helper_preparing=p->helper_sequence=0;
    for(u16 i=0;i<sizeof(p->background_pinned);i++)p->background_pinned[i]=0;p->background_valid=0;
    for(u16 i=0;i<1024;i++)p->native_index[i]=0;
    volatile u16 *native=editor_native_cache();for(u16 i=1024;i<3072;i++)native[i]=0;
    p->native_used=p->native_next=0;
#ifdef H40_OPTIONS
    p->options_cached=p->options_warm_cells=p->options_warm_slots=0;
#endif
}
static void evict(u16 n) {
    Paint *p=paint();u16 source=p->sources[n];
    /* Only reusing a slot named by Help invalidates its retained map. */
    if(p->helper_slots[n>>3]&(1<<(n&7)))p->helper_valid=0;

    if(p->cached[n>>3]&(1<<(n&7))) {
        u16 old=p->hashes[n]&511;
        while(index_get(old)!=n+1)old=(old+1)&511;
        index_set(old,4095);p->cached[n>>3]&=~(1<<(n&7));
    }
    if(source&0x4000){volatile u16 *slot=editor_native_cache()+1024+(source&0x3fff);if((*slot&0x7fff)==n+1)*slot&=0x8000;}
    else if(!(source&0x8000)&&source&&baked_slot(source-1)==n+1)set_baked_slot(source-1,0);
    p->sources[n]=0;
}
static u16 allocate_slot(Batch *batch) {
    Paint *p=paint();if(p->upload_count==BATCH_UPLOADS)flush(batch);
    u16 n=p->next_free,tries=0;
    while(tries<DYNAMIC_COUNT&&n<editor_pool_used&&refs(n)){if(++n==DYNAMIC_COUNT)n=0;tries++;}
    if(tries==DYNAMIC_COUNT){flush(batch);n=0;while(n<editor_pool_used&&refs(n))n++;}
    if(n==DYNAMIC_COUNT){editor_error=2;return 65535;}
    if(n>=editor_pool_used){n=editor_pool_used++;p->next_free=n+1==DYNAMIC_COUNT?0:n+1;return n;}
    p->next_free=n+1==DYNAMIC_COUNT?0:n+1;evict(n);return n;
}
static u16 cache_baked(Batch *batch,u16 id) {
    Paint *p=paint();u16 old=baked_slot(id);if(old){editor_baked_hits++;return (DYNAMIC_BASE+old-1)|0x6000;}
    editor_baked_misses++;
    u16 n=allocate_slot(batch);if(n==65535)return 0;
    p->sources[n]=id+1;set_baked_slot(id,n+1);
    u16 at=p->upload_count++;p->uploads[at]=n;
    if(p->helper_preparing) {
#ifdef __m68k__
        u32 rom=(u32)(editor_baked_data+EDITOR_BAKED_OFFSET(id))>>1;
        helper_jobs[at*2]=rom;helper_jobs[at*2+1]=0x0800|(rom>>16);
#endif
    } else editor_baked_read(p->staged[at],id);
    return (DYNAMIC_BASE+n)|0x6000;
}
static __attribute__((noinline)) u16 cache_words(Batch *batch,const u16 *words,u16 hash,u16 search_static) {
    Paint *p=paint();u16 nonzero=0;
    for(u16 i=0;i<16;i++)nonzero|=words[i];if(!nonzero)return 0;
    u16 at=hash&127;
    while(search_static&&editor_ui_index[at]) {
        u16 n=editor_ui_index[at]-1;
        if(editor_ui_hashes[n]==hash){u16 same=1;for(u16 i=0;i<16;i++)if(editor_ui_patterns[n*16+i]!=words[i]){same=0;break;}if(same)return (EDITOR_ART_COUNT+n)|0x6000;}
        at=(at+1)&127;
    }
    if(p->hash_used>=480)rebuild_index();
    at=hash&511;u16 insert=512;
    for(;;) {
        u16 entry=index_get(at);
        if(!entry){if(insert==512)insert=at;break;}
        if(entry==4095){if(insert==512)insert=at;}
        else {u16 n=entry-1;if(p->hashes[n]==hash&&same_pattern(n,words))return (DYNAMIC_BASE+n)|0x6000;}
        at=(at+1)&511;
    }
    u16 n=allocate_slot(batch);if(n==65535)return 0;
    if(!index_get(insert))p->hash_used++;
    index_set(insert,n+1);p->cached[n>>3]|=1<<(n&7);
    p->sources[n]=0x8000;p->hashes[n]=hash;u16 staged=p->upload_count++;p->uploads[staged]=n;
    for(u16 i=0;i<16;i++)p->staged[staged][i]=words[i];
    return (DYNAMIC_BASE+n)|0x6000;
}
#ifdef H40_OPTIONS
/* Flat dialogs need no map composition. Walk each command once per affected
   strip, and materialize solid cells only when a later command overlaps them. */
static u16 *dialog_pixels(u16 words[40][16], u8 *solid, u16 x) {
    u16 *tile=words[x];
    if(solid[x]!=255){
        u16 ink=solid[x]*0x1111;
        for(u16 i=0;i<16;i++)tile[i]=ink;
        solid[x]=255;
    }
    return tile;
}

/* Flat menus can retain two window maps in the idle track-map arena. */
enum { OPTIONS_MAP_X=6, OPTIONS_MAP_Y=5, OPTIONS_MAP_W=28, OPTIONS_MAP_H=19,
       OPTIONS_MAP_WORDS=OPTIONS_MAP_W*OPTIONS_MAP_H };
static void dialog_strip(Editor *e,Batch *batch,u16 ty,const RowCommands *row,const u8 *dirty) {
    u16 words[40][16],y=ty*8;
    u8 solid[40]={0};
    u8 mutable[5];
    for(u16 i=0;i<5;i++)mutable[i]=dirty[i];
    u16 manage=e->dialog==ED_MANAGE;
    if((e->dialog==ED_OPTIONS||manage)&&ty>=2&&ty<24){
        const EditorUiPage *page=editor_ui_pages+(manage?EDITOR_UI_MANAGE:EDITOR_UI_OPTIONS);
        const u16 *names=editor_page_row(page,ty-2);
        u16 slot_rows=0;
        if(manage)for(u16 i=0;i<SAVE_SLOTS;i++){
            u16 row_y=ED_MANAGE_FIRST_Y+1+i*ED_SLOT_PITCH,state=e->store->slots[i].state;
            if(y<row_y+8&&y+8>row_y&&(state==SAVE_TRACK||state==SAVE_DAMAGED))slot_rows=1;
        }
        for(u16 x=0;x<40;x++)if(dirty[x/8]&(1<<(x&7))){
            if(names[x]==65535)continue;
            if(slot_rows&&((x>=11&&x<20)||(x>=26&&x<33)))continue;
            u16 token=names[x];
            queue(batch,x,ty,token&0x8000?token&0x7fff:cache_baked(batch,token),0);
            mutable[x/8]&=~(1<<(x&7));
        }
    }
    if(!(mutable[0]|mutable[1]|mutable[2]|mutable[3]|mutable[4]))return;
    for(u16 i=0;i<row->count;i++){
        const Draw *d=paint()->commands+row->ids[i];
        u16 left=d->x/8,right=(d->x+d->w+7)/8;
        if(right>40)right=40;
        if(d->kind==0){
            for(u16 x=left;x<right;x++)if(mutable[x/8]&(1<<(x&7))){
                if(x*8>=d->x&&x*8+8<=d->x+d->w&&y>=d->y&&y+8<=d->y+d->h)
                    solid[x]=d->color;
                else fill_tile(dialog_pixels(words,solid,x),x*8,y,d->x,d->y,d->w,d->h,d->color,0);
            }
        }else{
            const u8 *s=(const u8 *)d->text;
            const u8 *advances=editor_advances[d->font];
            u8 code=d->code;
            for(u16 gx=d->x;gx<right*8;gx+=advances[code]){
                if(d->kind==1){code=*s++;if(!code)break;}
                u16 end=(gx+7)/8;
                if(end>=right)end=right-1;
                for(u16 x=gx/8;x<=end;x++)if(mutable[x/8]&(1<<(x&7)))
                    glyph_tile(dialog_pixels(words,solid,x),x*8,y,gx,d->y,code,d->color,d->font);
                if(d->kind==2)break;
            }
        }
        editor_render_service();
    }
    for(u16 x=0;x<40;x++)if(mutable[x/8]&(1<<(x&7))){
        u16 name=solid[x]==255?cache_words(batch,words[x],hash_words(words[x]),1):editor_solid_names[solid[x]];
        queue(batch,x,ty,name,0);
        editor_render_service();
    }
}
#endif
static u16 native_hash(u16 a,u16 b){u16 h=(a*33)^b;return (h^(h>>7))&1023;}
static __attribute__((optimize("O3"))) u16 cache_native(Batch *batch,u16 a,u16 b,u16 kind) {
    Paint *p=paint();volatile u16 *data=editor_native_cache();
    u16 at=native_hash(a,b),n=512;
    while(p->native_index[at]) {
        u16 entry=p->native_index[at];
        if(data[(entry-1)*2]==a&&data[(entry-1)*2+1]==b){n=entry-1;break;}
        at=(at+1)&1023;
    }
    if(n==512) {
        if(p->native_used<512)n=p->native_used++;
        else {
            n=p->native_next;
            for(;;) {
                u16 busy=0;for(u16 k=0;k<4;k++){u16 slot=data[1024+n*4+k]&0x7fff;if(slot&&refs(slot-1)){busy=1;break;}}
                if(!busy)break;n=(n+1)&511;
            }
            u16 old=native_hash(data[n*2],data[n*2+1]);while(p->native_index[old]!=n+1)old=(old+1)&1023;
            /* Close the probe chain as we delete. Tombstones required an
               occasional full rehash in the middle of a scrolling frame. */
            for(u16 scan=(old+1)&1023;p->native_index[scan];scan=(scan+1)&1023) {
                u16 entry=p->native_index[scan]-1,home=native_hash(data[entry*2],data[entry*2+1]);
                if(((scan-home)&1023)>=((scan-old)&1023)){p->native_index[old]=entry+1;old=scan;}
            }p->native_index[old]=0;
            for(u16 k=0;k<4;k++){u16 slot=data[1024+n*4+k]&0x7fff;if(slot)evict(slot-1);}
        }
        p->native_next=(n+1)&511;at=native_hash(a,b);while(p->native_index[at])at=(at+1)&1023;
        p->native_index[at]=n+1;data[n*2]=a;data[n*2+1]=b;
        u16 words[16];
        if(a&0x8000)editor_baked_read(words,a&0x7fff);
        else compose(words,a,b);
        for(u16 k=0;k<4;k++)data[1024+n*4+k]=0;
        for(u16 i=0;i<16;i++)data[35840+n*16+i]=words[i];
    }
    if(!kind)return 0;
    u16 id=n*4+kind-1,entry=data[1024+id],old=entry&0x7fff;if(old)return (DYNAMIC_BASE+old-1)|0x6000;
#if defined(__BYTE_ORDER__) && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
#define LEFT_PIXEL 0x0000c000UL
#else
#define LEFT_PIXEL 0xc0000000UL
#endif
    static const u32 outlines[4][8]={
        {LEFT_PIXEL,LEFT_PIXEL,LEFT_PIXEL,LEFT_PIXEL,LEFT_PIXEL,LEFT_PIXEL,LEFT_PIXEL,LEFT_PIXEL},
        {0,0,0,0,0,0,0,0xccccccccUL},
        {LEFT_PIXEL,LEFT_PIXEL,LEFT_PIXEL,LEFT_PIXEL,LEFT_PIXEL,LEFT_PIXEL,LEFT_PIXEL,0xccccccccUL},
        {0,0,0,0,0,0,0,LEFT_PIXEL}
    };
    u16 slot=allocate_slot(batch);if(slot==65535)return 0;
    p->sources[slot]=0x4000|id;data[1024+id]=0x8000|(slot+1);
    u16 staged=p->upload_count++;p->uploads[staged]=slot;
    volatile CopyWord *prepared=(volatile CopyWord *)(data+3072+id*16);CopyWord *out=(CopyWord *)p->staged[staged];
    if(!(entry&0x8000)) {
        volatile CopyWord *source=(volatile CopyWord *)(data+35840+n*16);const u32 *mask=outlines[kind-1];
        for(u16 i=0;i<8;i++){CopyWord word=source[i]^mask[i];prepared[i]=word;out[i]=word;}
    } else {out[0]=prepared[0];out[1]=prepared[1];out[2]=prepared[2];out[3]=prepared[3];out[4]=prepared[4];out[5]=prepared[5];out[6]=prepared[6];out[7]=prepared[7];}
    n=slot;
#undef LEFT_PIXEL
    return (DYNAMIC_BASE+n)|0x6000;
}
static const EditorUiPage *ordinary_page(Editor *e,u16 tx,u16 ty) {
    if(tx>=4&&tx<22&&ty>=21&&ty<23)return editor_ui_pages+EDITOR_UI_HSCROLL+e->vx;
    if(tx>=22&&tx<24&&ty>=3&&ty<21)return editor_ui_pages+EDITOR_UI_VSCROLL+e->vy;
    if(tx>=25&&tx<38&&ty==19&&!(e->focus==ED_PICKER&&e->py==6))return editor_ui_pages+EDITOR_UI_PICKERPAGE+e->page;
    if(tx>=4&&tx<24&&ty==24)return editor_ui_pages+EDITOR_UI_STATUS+(e->placement_error?186+e->placement_error:e->terrain?186:e->selected);
    return 0;
}
static const EditorUiPage *page_for(u16 dialog,u16 choice,u16 caret,u16 valid) {
    u16 n=65535;
    switch(dialog) {
    case ED_HORIZON:if(choice<ED_HORIZON_COUNT)n=EDITOR_UI_HORIZON+choice;break;
    case ED_TERRAIN:if(choice<ED_TERRAIN_COUNT)n=EDITOR_UI_TERRAIN+choice;break;
    case ED_LOAD:if(choice<8)n=EDITOR_UI_LOAD+choice;break;
    case ED_SLOTS:if(choice<8)n=EDITOR_UI_SLOTS+choice;break;
    case ED_NAME:if(caret<8)n=EDITOR_UI_NAME+caret*2+valid;break;
    case ED_REPLACE:n=EDITOR_UI_REPLACE;break;
    case ED_DELETE:n=EDITOR_UI_DELETE;break;
    case ED_CHANGED:if(choice<ED_UNSAVED_COUNT)n=EDITOR_UI_CHANGED+choice;break;
    case ED_UNSAVED:if(choice<ED_UNSAVED_COUNT)n=EDITOR_UI_UNSAVED+choice;break;
    case ED_MESSAGE:n=EDITOR_UI_MESSAGE;break;
    case ED_HELP:n=EDITOR_UI_HELP;break;
    }return n==65535?0:editor_ui_pages+n;
}
static const EditorUiPage *dialog_page(Editor *e){
#ifdef H40_OPTIONS
    if(standalone(e))return 0;
#endif
    return page_for(e->dialog,e->choice,e->caret,save_name_valid(e->name));
}
enum { SLOT_SPAN_WORDS=26,SLOT_VARIANT_WORDS=3*SLOT_SPAN_WORDS };
static const volatile u16 *slot_family_row(Editor *e,u16 choice,u16 ty){
    const Paint *p=paint();
    u16 top=70+choice*12;
    const volatile u16 *variants=editor_dialog_cache()+p->family_words;
    if(ty>=top/8&&ty<(top+17)/8)
        return variants+choice*SLOT_VARIANT_WORDS+(ty-top/8)*SLOT_SPAN_WORDS;
    if(e->dialog==ED_LOAD&&p->slot_footer&&ty>=21&&ty<23&&
       ((e->store->slots[0].state==SAVE_TRACK)!=(e->store->slots[choice].state==SAVE_TRACK)))
        return variants+SAVE_SLOTS*SLOT_VARIANT_WORDS+(ty-21)*SLOT_SPAN_WORDS;
    return 0;
}
static u16 family_name(Editor *e,u16 tx,u16 ty);
static u16 name_tile(Editor *e,Batch *batch,u16 tx,u16 ty);
static __attribute__((noinline)) u16 patch(Editor *e,BaseTiles *base,Batch *batch,const RowCommands *row,const EditorUiPage *page,u16 tx,u16 ty,u16 *background,u16 *painted) {
    if(paint()->family_dialog&&paint()->family_dialog==e->dialog) {
        u16 ready=family_name(e,tx,ty);
        if(ready!=65535){*painted=1;*background=0;return ready;}
    }
    if(page&&tx>=page->x&&ty>=page->y&&tx<page->x+page->w&&ty<page->y+page->h) {
        u16 name=editor_page_row(page,ty-page->y)[tx-page->x];
        if(name!=65535){*painted=1;*background=0;return name&0x8000?name&0x7fff:cache_baked(batch,name);}
        if(e->dialog==ED_NAME&&!editor_reference_mode) {
            name=name_tile(e,batch,tx,ty);
            if(name!=65535){*painted=1;*background=0;return name;}
        }
    }
    u16 x=tx*8,y=ty*8;Paint *p=paint();u16 words[16],changed=0;
    u16 selected=p->selection&&x<=p->left+p->sw&&x+8>p->left&&y<=p->top+p->sh&&y+8>p->top;
    const EditorUiPage *ordinary=e->dialog?0:ordinary_page(e,tx,ty);
    if(ordinary&&!selected) {
        u16 name=editor_page_row(ordinary,ty-ordinary->y)[tx-ordinary->x];*background=0;*painted=1;
        return name&0x8000?name&0x7fff:cache_baked(batch,name);
    }
    u16 a,b;
    if(ordinary){u16 name=editor_page_row(ordinary,ty-ordinary->y)[tx-ordinary->x];a=name&0x8000?name&0x7fff:0x8000|name;b=0;}
    else base_names(e,base,tx,ty,&a,&b);
    *background=b;
    if(!e->dialog&&selected&&!(p->left&7)&&(p->top&7)==7&&!(p->sw&15)&&!(p->sh&15)) {
        u16 edge=(x==p->left?1:0)|(x==p->left+p->sw?2:0)|(y==(p->top&~7)?4:0)|(y==((p->top+p->sh)&~7)?8:0),kind=0;
        if(edge&4)kind=edge&2?4:2;
        else if(edge&8)kind=edge&1?3:edge&2?1:2;
        else if(edge&3)kind=1;
        if(kind){*painted=1;*background=0;return cache_native(batch,a,b,kind);}
    }
    u16 plain=!e->dialog&&((tx>=4&&tx<22&&ty>=3&&ty<21)||(tx>=25&&tx<37&&ty>=7&&ty<19));
    if(plain&&!selected){*painted=0;return a;}
    if(plain&&selected&&!(p->left&7)&&(p->top&7)==7&&!(p->sw&15)&&!(p->sh&15)){*painted=0;return a;}
    s16 full=-1;
    for(u16 i=0;i<row->count;i++) {
        Draw *d=p->commands+row->ids[i];
        if(x>=d->x+d->w||x+8<=d->x||y>=d->y+d->h||y+8<=d->y)continue;
        changed=1;
        if(d->kind==0&&x>=d->x&&x+8<=d->x+d->w&&y>=d->y&&y+8<=d->y+d->h)full=i;
    }
    if(!changed&&!selected){*painted=0;return a;}
    if(full>=0)for(u16 i=0;i<16;i++)words[i]=p->commands[row->ids[full]].color*0x1111;
    else compose(words,a,b);
    u16 modified=selected;
    for(u16 i=full+1;i<row->count;i++) {
        Draw *d=p->commands+row->ids[i];if(x>=d->x+d->w||x+8<=d->x||y>=d->y+d->h||y+8<=d->y)continue;
        modified=1;
        if(d->kind==0)fill_tile(words,x,y,d->x,d->y,d->w,d->h,d->color,0);
        else if(d->kind==2)glyph_tile(words,x,y,d->x,d->y,d->code,d->color,d->font);
        else {
            u16 gx=d->x;const char *s=d->text;
            while(*s&&gx<x+8){u8 c=*s++;if(gx+8>x)glyph_tile(words,x,y,gx,d->y,c,d->color,d->font);gx+=editor_advances[d->font][c];}
        }
    }
    if(selected) {
        u16 left=p->left,top=p->top,w=p->sw,h=p->sh;
        if(!(left&7)&&(top&7)==7&&!(w&15)&&!(h&15)) {
            u16 edge=(x==left?1:0)|(x==left+w?2:0)|(y==(top&~7)?4:0)|(y==((top+h)&~7)?8:0);
            if(edge&12){words[14]^=edge&2?0xc000:0xcccc;if(!(edge&2))words[15]^=0xcccc;}
            if((edge&3)&&!(edge&4))for(u16 row=0;row<((edge&8)?7:8);row++)words[row*2]^=0xc000;
        } else {
            if(y<=top&&y+8>top)fill_tile(words,x,y,left,top,w+1,1,12,1);
            if(y<=top+h&&y+8>top+h)fill_tile(words,x,y,left,top+h,w+1,1,12,1);
            /* Exclude corners already XORed by the horizontal sides. */
            if(x<=left&&x+8>left)fill_tile(words,x,y,left,top+1,1,h-1,12,1);
            if(x<=left+w&&x+8>left+w)fill_tile(words,x,y,left+w,top+1,1,h-1,12,1);
        }
        changed=1;
    }
    *painted=changed;if(!changed)return a;
    if(full>=0&&!modified)return editor_solid_names[p->commands[row->ids[full]].color];
    u16 result=cache_words(batch,words,hash_words(words),1);

    return result;
}
void editor_render_reset(void){paint()->valid=0;editor_cache_reclaims=0;}
static u16 equal(const Draw *a,const Draw *b) {
    return a->kind==b->kind&&a->color==b->color&&a->font==b->font&&a->code==b->code&&a->text==b->text&&a->x==b->x&&a->y==b->y&&a->w==b->w&&a->h==b->h;
}
static void mark(u8 *dirty,u16 left,u16 top,u16 w,u16 h) {
    u16 x0=left/8,x1=(left+w+7)/8,y0=top/8,y1=(top+h+7)/8;
    if(x1>40)x1=40;if(y1>28)y1=28;
    for(u16 y=y0;y<y1;y++)for(u16 x=x0;x<x1;x++){u16 n=y*40+x;dirty[n>>3]|=1<<(n&7);}
}
static void mark_border(u8 *dirty,u16 x,u16 y,u16 w,u16 h) {
    mark(dirty,x,y,w+1,1);mark(dirty,x,y+h,w+1,1);
    mark(dirty,x,y,1,h+1);mark(dirty,x+w,y,1,h+1);
}
static void restore_base(Editor *e,BaseTiles *base,Batch *batch) {
    flush(batch);
    for(u16 y=0;y<28;y++)for(u16 x=0;x<40;x++) {
        u16 old=shadow(0)[y*64+x]&2047;
        if(old<DYNAMIC_BASE||old>=DYNAMIC_BASE+DYNAMIC_COUNT)continue;
        u16 a,b;base_names(e,base,x,y,&a,&b);queue(batch,x,y,a,b);
    }flush(batch);
}
static u16 mutable_text(Editor *e,const Draw *d,u16 mask) {
    if(d->kind!=1)return 0;
    if((mask&1)&&d->text==e->name)return 1;
    for(u16 j=0;j<8;j++)if((mask&(2<<j))&&d->text==e->store->slots[j].name)return 1;
    return 0;
}
static void cache_cell(Editor *e,u16 x,u16 y) {
    volatile u16 *map=editor_map_cache();u16 terrain=e->track[901+y*30+x];if(terrain>=19)terrain=0;
    u16 ox,oy,id=editor_owner(e->track,x,y,&ox,&oy);const EditorMetatile *m=foreground(id,terrain);
    for(u16 yy=0;yy<2;yy++)for(u16 xx=0;xx<2;xx++) {
        u16 at=(y*2+yy)*60+x*2+xx;
        map[at]=id?meta_name(m,(x-ox)*2+xx,(y-oy)*2+yy):0;
        map[3600+at]=meta_name(editor_terrain+terrain,xx,yy);
    }
}
static void refresh_map(Editor *e,BaseTiles *base,Batch *batch) {
    (void)base;(void)batch;Paint *p=paint();volatile u16 *map=editor_map_cache();
    /* In an ordinary viewport the outline is the only dynamic map content.
       Release its few cells rather than rereading all 324 map names. */
    if(p->old_selection&&p->last_focus==ED_MAP)
        for(u16 y=p->old_top/8;y<=(p->old_top+p->old_sh)/8;y++)
            for(u16 x=p->old_left/8;x<=(p->old_left+p->old_sw)/8;x++) {
                if(x<4||x>=22||y<3||y>=21)continue;
                u16 old=shadow(0)[y*64+x];if((old&2047)>=DYNAMIC_BASE)use(old,-1);
            }
    for(u16 y=0;y<18;y++) {
        u16 at=(e->vy*2+y)*60+e->vx*2;
        for(u16 plane=0;plane<2;plane++) {
            volatile u16 *dst=shadow(plane)+(y+3)*64+4,*src=map+plane*3600+at;
            volatile CopyWord *out=(volatile CopyWord *)dst;const volatile CopyWord *in=(const volatile CopyWord *)src;
            out[0]=in[0];out[1]=in[1];out[2]=in[2];out[3]=in[3];out[4]=in[4];
            out[5]=in[5];out[6]=in[6];out[7]=in[7];out[8]=in[8];

        }
    }
    for(u16 plane=0;plane<2;plane++){if(p->dirty_first[plane]>196)p->dirty_first[plane]=196;if(p->dirty_last[plane]<1302)p->dirty_last[plane]=1302;}
}
/* Prepared modal cells are opaque and plane B is already zero. Avoid the
   general two-plane queue and its repeated coordinate/count bookkeeping. */
static __inline__ __attribute__((always_inline)) void dialog_cell(u16 at,u16 name) {
    Paint *p=paint();volatile u16 *dst=editor_shadow()+at;u16 old=*dst;
    if(old==name)return;
    u16 before=(old&2047)-DYNAMIC_BASE,after=(name&2047)-DYNAMIC_BASE;
    if(before<DYNAMIC_COUNT){if(!p->next_refs[before])editor_error=3;else p->next_refs[before]--;}
    if(after<DYNAMIC_COUNT)p->next_refs[after]++;
    *dst=name;
    if(at<p->dirty_first[0])p->dirty_first[0]=at;
    if(at+1>p->dirty_last[0])p->dirty_last[0]=at+1;
}
#ifdef H40_OPTIONS
static void options_names(u16 dialog,u16 row,u16 palette) {
    u16 x=OPTIONS_X,y=OPTIONS_Y+row*OPTIONS_ROW,h=8,w;
    if(dialog==ED_MANAGE){x=60;y=ED_MANAGE_FIRST_Y+row*ED_SLOT_PITCH;w=200;h=10;}
    else w=width(options_labels[row],0);
    const volatile u16 *names=editor_shadow();
    for(u16 ty=y/8;ty<(y+h+7)/8;ty++)
        for(u16 tx=x/8;tx<(x+w+7)/8;tx++){
            u16 at=ty*64+tx;
            dialog_cell(at,(names[at]&0x9fff)|(palette<<13));
        }
}
#endif
static void apply_page(Batch *batch,const EditorUiPage *page) {
    Paint *p=paint();volatile u16 *back=shadow(1);
    for(u16 y=0;y<page->h;y++) {
        u16 at=(page->y+y)*64+page->x;
        const u16 *source=editor_page_row(page,y);
        for(u16 x=0;x<page->w;x++,at++) {
            u16 token=*source++,name;
            if(token&0x8000)name=token&0x7fff;
            else {u16 slot=baked_slot(token);if(slot)editor_baked_hits++;name=slot?((DYNAMIC_BASE+slot-1)|0x6000):cache_baked(batch,token);}
            dialog_cell(at,name);
            if(back[at]){back[at]=0;if(at<p->dirty_first[1])p->dirty_first[1]=at;if(at+1>p->dirty_last[1])p->dirty_last[1]=at+1;}
        }
    }
}
static __attribute__((optimize("O3"))) void native_border(Editor *e,Batch *batch,u16 left,u16 top,u16 w,u16 h,u16 selected) {
    BaseTiles base={0};Paint *p=paint();
    if((left&7)||(top&7)!=7||(w&15)||(h&15)) {
        apply_page(batch,editor_ui_pages+(selected?EDITOR_UI_PICKERSELECT:EDITOR_UI_PICKERPAGE)+e->page);return;
    }
    for(u16 ty=top/8;ty<=(top+h)/8;ty++)for(u16 tx=left/8;tx<=(left+w)/8;tx++) {
        u16 x=tx*8,y=ty*8,edge=(x==left?1:0)|(x==left+w?2:0)|(y==(top&~7)?4:0)|(y==((top+h)&~7)?8:0);
        if(!edge)continue;
        u16 a,b;
        if(tx>=25&&tx<37&&ty>=7&&ty<19) {
            u16 index=(ty-7)*12+tx-25;
            a=editor_picker_foreground[e->page][index];b=editor_picker_background[e->page==10][index];
        } else if(tx>=4&&tx<22&&ty>=3&&ty<21) {
            /* A scrolled/copied viewport already restored its old outline. */
            if(!selected&&!e->dialog&&(e->vx!=p->last_vx||e->vy!=p->last_vy||e->map_generation!=p->last_generation))continue;
            u16 at=(e->vy*2+ty-3)*60+e->vx*2+tx-4;volatile u16 *map=editor_map_cache();a=map[at];b=map[3600+at];
        } else {
            const EditorUiPage *ui=ordinary_page(e,tx,ty);
            if(ui){u16 name=editor_page_row(ui,ty-ui->y)[tx-ui->x];a=name&0x8000?name&0x7fff:0x8000|name;b=0;}
            else base_names(e,&base,tx,ty,&a,&b);
        }
        if(selected) {
            u16 kind=edge&4?(edge&2?4:2):edge&8?(edge&1?3:edge&2?1:2):1;
            a=cache_native(batch,a,b,kind);b=0;
        } else if(a&0x8000)a=cache_baked(batch,a&0x7fff);
        queue(batch,tx,ty,a,b);
    }
}
static void remember(Editor *e) {
    Paint *p=paint();p->old_selection=p->selection;p->old_left=p->left;p->old_top=p->top;p->old_sw=p->sw;p->old_sh=p->sh;
    p->last_dialog=e->dialog;p->last_page=e->page;p->last_vx=e->vx;p->last_vy=e->vy;p->last_generation=e->map_generation;
    p->last_choice=e->choice;p->last_caret=e->caret;p->last_name_valid=save_name_valid(e->name);
    p->last_column=e->column;p->last_row=e->row;p->last_px=e->px;
    p->last_focus=e->focus;p->last_py=e->py;p->last_button=e->button;p->last_selected=e->selected;p->last_terrain=e->terrain;p->last_error=e->placement_error;
    p->valid=1;e->redraw=0;e->dirty_left=e->dirty_top=30;e->dirty_right=e->dirty_bottom=0;
}
static void ordinary_update(Editor *e) {
    Paint *p=paint();Batch batch={0};BaseTiles base={0};selection(e);
    u16 view=e->vx!=p->last_vx||e->vy!=p->last_vy,map=e->map_generation!=p->last_generation;
    if(map)for(u16 y=e->dirty_top;y<e->dirty_bottom;y++)for(u16 x=e->dirty_left;x<e->dirty_right;x++)cache_cell(e,x,y);
    if(view||map)refresh_map(e,&base,&batch);
    u16 moved=view||map||e->page!=p->last_page||p->old_selection!=p->selection||p->old_left!=p->left||p->old_top!=p->top||p->old_sw!=p->sw||p->old_sh!=p->sh;
    u16 same=p->selection&&p->old_selection&&p->old_left==p->left&&p->old_top==p->top&&p->old_sw==p->sw&&p->old_sh==p->sh;
    if(moved&&p->old_selection&&!same)native_border(e,&batch,p->old_left,p->old_top,p->old_sw,p->old_sh,0);
    if(p->last_focus==ED_BUTTONS&&(e->focus!=ED_BUTTONS||p->last_button!=e->button)) {
        const EditorUiPage *old=editor_ui_pages+EDITOR_UI_BUTTON+p->last_button;
        for(u16 y=old->y;y<old->y+old->h;y++)for(u16 x=old->x;x<old->x+old->w;x++){u16 a,b;base_names(e,&base,x,y,&a,&b);queue(&batch,x,y,a,b);}
    }
    if(e->page!=p->last_page) {
        const u16 *source=editor_picker_foreground[e->page],*terrain=editor_picker_background[e->page==10];
        for(u16 y=7;y<19;y++) {
            volatile u16 *front=shadow(0)+y*64+25,*back=shadow(1)+y*64+25;
            for(u16 x=0;x<12;x++){u16 old=(*front&2047)-DYNAMIC_BASE;if(old<DYNAMIC_COUNT)p->next_refs[old]--;*front++=*source++;*back++=*terrain++;}
        }
        for(u16 plane=0;plane<2;plane++){if(p->dirty_first[plane]>473)p->dirty_first[plane]=473;if(p->dirty_last[plane]<1189)p->dirty_last[plane]=1189;}
    }
    if(e->vx!=p->last_vx)apply_page(&batch,editor_ui_pages+EDITOR_UI_HSCROLL+e->vx);
    if(e->vy!=p->last_vy)apply_page(&batch,editor_ui_pages+EDITOR_UI_VSCROLL+e->vy);
    if(e->page!=p->last_page||e->focus!=p->last_focus||e->py!=p->last_py)apply_page(&batch,editor_ui_pages+((e->focus==ED_PICKER&&e->py==6)?EDITOR_UI_PICKERSELECT:EDITOR_UI_PICKERPAGE)+e->page);
    if(e->selected!=p->last_selected||e->terrain!=p->last_terrain||e->placement_error!=p->last_error)
        apply_page(&batch,editor_ui_pages+EDITOR_UI_STATUS+(e->placement_error?186+e->placement_error:e->terrain?186:e->selected));
    if(moved&&p->selection)native_border(e,&batch,p->left,p->top,p->sw,p->sh,1);
    flush(&batch);remember(e);
}
static __inline__ __attribute__((always_inline)) void pin_name(u16 name,u8 *pins) {
    u16 slot=name&2047;if(slot>=DYNAMIC_BASE&&slot<DYNAMIC_BASE+DYNAMIC_COUNT)pins[(slot-DYNAMIC_BASE)>>3]|=1<<((slot-DYNAMIC_BASE)&7);
}
#ifdef H40_OPTIONS
static u16 options_page_index(u16 dialog){
    return dialog==ED_OPTIONS?0:dialog==ED_MANAGE?1:2;
}

static void options_keep(Editor *e){
    Paint *p=paint();
    u16 page=options_page_index(e->dialog);
    if(e->dialog==ED_DELETE&&(p->options_cached&2)){
        p->options_cached&=1;p->options_warm_cells=p->options_warm_slots=0;
        for(u16 i=0;i<sizeof(p->pinned);i++)p->pinned[i]=0;
        if(p->options_cached)for(u16 i=0;i<OPTIONS_MAP_WORDS;i++)pin_name(editor_map_cache()[i],p->pinned);
    }
    if(page==2||(p->options_cached&(1<<page)))return;
    volatile u16 *target=editor_map_cache()+page*OPTIONS_MAP_WORDS;
    for(u16 y=OPTIONS_MAP_Y;y<OPTIONS_MAP_Y+OPTIONS_MAP_H;y++)
        for(u16 x=OPTIONS_MAP_X;x<OPTIONS_MAP_X+OPTIONS_MAP_W;x++){
            u16 name=shadow(0)[y*64+x];
            *target++=name;pin_name(name,p->pinned);
        }
    p->options_choice[page]=e->choice;
    p->options_cached|=1<<page;
}

static u16 options_restore(Editor *e){
    Paint *p=paint();
    u16 page=options_page_index(e->dialog),previous=options_page_index(p->last_dialog);
    if(page>=2||previous>=2||page==previous||!(p->options_cached&(1<<page)))return 0;
    const volatile u16 *source=editor_map_cache()+page*OPTIONS_MAP_WORDS;
    for(u16 y=OPTIONS_MAP_Y;y<OPTIONS_MAP_Y+OPTIONS_MAP_H;y++)
        for(u16 x=OPTIONS_MAP_X;x<OPTIONS_MAP_X+OPTIONS_MAP_W;x++)
            dialog_cell(y*64+x,*source++);
    if(p->options_choice[page]<(page?SAVE_SLOTS:OPTION_COUNT))
        options_names(e->dialog,p->options_choice[page],3);
    return 1;
}
#endif
static __inline__ __attribute__((always_inline)) u16 resolve_token(Batch *batch,u16 token) {
    if(token&0x8000)return token&0x7fff;
    u16 slot=baked_slot(token);if(slot)editor_baked_hits++;return slot?((DYNAMIC_BASE+slot-1)|0x6000):cache_baked(batch,token);
}
static u16 glyph_context(u16 column,u16 caret){return column==caret?0:column&&column-1==caret?1:column<7&&column+1==caret?2:3;}
static u16 name_tile(Editor *e,Batch *batch,u16 tx,u16 ty) {
    if(ty<12||ty>=14||tx<9||tx>=31)return 65535;
    /* The first field touching a tile owns its baked glyph context. */
    u16 column=(tx*8-(NAME_CELL_X+NAME_CELL_W-NAME_CELL_STEP))/NAME_CELL_STEP;
    u16 character=editor_name_index[(u8)e->name[column]];
    if(character>=37)return 65535;
    u16 left=(NAME_CELL_X+column*NAME_CELL_STEP)/8;
    u16 width=(NAME_CELL_X+column*NAME_CELL_STEP+NAME_CELL_W+7)/8-left;
    const u16 *names=editor_name_tilemaps[column][glyph_context(column,e->caret)][character];
    return resolve_token(batch,names[(ty-12)*width+tx-left]);
}
static u16 family_name(Editor *e,u16 tx,u16 ty) {
    Paint *p=paint();const EditorUiPage *page=dialog_page(e);if(!page||tx<page->x||ty<page->y||tx>=page->x+page->w||ty>=page->y+page->h)return 65535;
    u16 offset=(ty-page->y)*page->w+tx-page->x;
    if(e->dialog==ED_LOAD||e->dialog==ED_SLOTS){
        const volatile u16 *row=slot_family_row(e,e->choice,ty);
        return row&&tx>=7&&tx<33?row[tx-7]:editor_dialog_cache()[offset];
    }
    return editor_dialog_cache()[e->choice*p->family_words+offset];
}
static void release_family(void) {
    Paint *p=paint();p->family_dialog=0;
    for(u16 i=0;i<sizeof(p->pinned);i++)p->pinned[i]=0;
}
static u16 family_supported(u16 dialog){return dialog==ED_HORIZON||dialog==ED_TERRAIN||dialog==ED_CHANGED||dialog==ED_UNSAVED||dialog==ED_LOAD||dialog==ED_SLOTS;}
static __attribute__((optimize("O3"))) void editor_text_mask(volatile u16 *out,const char *label,u16 font,u16 x,u16 cols) {
    for(u16 i=0;i<cols*8;i++)out[i]=0;
    for(;*label;label++){
        u8 code=*label;
        u16 col=x/8,shift=x&7;
        if(col>=cols)break;
        const u8 *glyph=editor_glyph(font,code);
        for(u16 y=0;y<8;y++){
            u16 bits=((u16)glyph[y]<<8)>>shift;
            out[col*8+y]|=bits>>8;
            if(col+1<cols)out[(col+1)*8+y]|=bits&255;
        }
        x+=editor_advances[font][code];
    }
}
enum { SLOT_TEXT_COLS=9,SLOT_TEXT_WORDS=SLOT_TEXT_COLS*8 };
static volatile u16 *slot_text_mask(u16 slot){
#ifdef __m68k__
    return (volatile u16 *)0x305840UL+slot*SLOT_TEXT_WORDS;
#else
    static u16 rows[SAVE_SLOTS][SLOT_TEXT_WORDS];
    return rows[slot];
#endif
}
/* Both save-list layouts use the gap after the track name maps for text.
   Keep it separate from the native track pattern cache at $306000. */
typedef char slot_text_masks_fit[(0x305840UL+SAVE_SLOTS*SLOT_TEXT_WORDS*2<=0x306000UL)?1:-1];

typedef struct {
    u16 first,count,state[2],variant;
} SlotBand;

static u16 slot_state(const SaveSlot *slot) {
    return slot->state==SAVE_TRACK?2:slot->state==SAVE_DAMAGED?1:0;
}

static SlotBand slot_band(const Editor *e,u16 ty) {
    u16 first=ty*8<79?0:1+(ty*8-79)/12;
    u16 count=(first+1<SAVE_SLOTS&&71+(first+1)*12<ty*8+8)?2:1;
    u16 a=slot_state(e->store->slots+first),b=count==2?slot_state(e->store->slots+first+1):0;
    return (SlotBand){first,count,{a,b},a*3+b};
}

static void slot_glyphs(const Editor *e,u16 slot) {
    const SaveSlot *record=e->store->slots+slot;
    if(record->state==SAVE_TRACK)
        editor_text_mask(slot_text_mask(slot),record->name,0,0,SLOT_TEXT_COLS);
}

enum { SLOT_INK_CACHE_ENTRIES=256, SLOT_INK_CACHE_OFFSET=1536 };
typedef struct __attribute__((may_alias,packed,aligned(2))) {
    u32 ink[2];
    u16 token,colour,name;
} SlotInk;
typedef char slot_ink_cache_fits[(SLOT_INK_CACHE_OFFSET*2+sizeof(SlotInk)*SLOT_INK_CACHE_ENTRIES<=0x2400)?1:-1];

/* These keys are only live while the list is being prepared. Reuse the
   space reserved for SVP command data after the background capture ends. */
static volatile SlotInk *slot_ink_cache(void) {
    return (volatile SlotInk *)(editor_dialog_cache()+SLOT_INK_CACHE_OFFSET);
}

static void slot_ink_reset(void) {
    volatile SlotInk *cache=slot_ink_cache();
    for(u16 i=0;i<SLOT_INK_CACHE_ENTRIES;i++)cache[i].name=0;
}

static __attribute__((optimize("O3"))) u16 slot_tile(Batch *batch,const SlotBand *band,
                                                        u16 token,u16 tx,u16 ty,u16 manage) {
    if(tx<11||tx>=11+SLOT_TEXT_COLS)return resolve_token(batch,token);
    union {u32 words[2];u8 rows[8];} ink={{0,0}};
    u16 y=ty*8,odd_rows=0;
    for(u16 part=0;part<band->count;part++) {
        if(band->state[part]!=2)continue;
        u16 slot=band->first+part,top=71+slot*12;
        u16 first=top>y?top-y:0,last=top+8<y+8?top+8-y:8;
        const volatile u16 *glyph=slot_text_mask(slot)+(tx-11)*8+y+first-top;
        for(u16 row=first;row<last;row++) {
            u16 bits=*glyph++;
            ink.rows[row]=bits;
            if(manage&&(slot&1)&&bits)odd_rows|=1<<row;
        }
    }
    u32 high=ink.words[0],low=ink.words[1];
    if(!(high|low))return resolve_token(batch,token);
    u16 colour=manage?(0x100|odd_rows):0;
    u32 hash=high^(low*33UL);
    u16 folded=(u16)(hash^(hash>>16))^(token*27);
    volatile SlotInk *cache=slot_ink_cache();
    u16 index=(folded^(folded>>8))&(SLOT_INK_CACHE_ENTRIES-1);
    volatile SlotInk *entry=0;
    /* A short probe bounds worst-case preparation for distinct names. */
    for(u16 i=0;i<4;i++,index=(index+1)&(SLOT_INK_CACHE_ENTRIES-1)) {
        volatile SlotInk *candidate=cache+index;
        u16 name=candidate->name;
        if(!name){entry=candidate;break;}
        if(candidate->token==token&&candidate->colour==colour&&
           candidate->ink[0]==high&&candidate->ink[1]==low)return name;
    }
    u16 slot=allocate_slot(batch);
    if(slot==65535)return 0;
    Paint *p=paint();
    p->sources[slot]=SLOT_NAME_SOURCE;
    u16 at=p->upload_count++;p->uploads[at]=slot;
    u16 *words=p->staged[at];
    if(token&0x8000) {
        u16 n=token&2047;
        const u16 *source=n?editor_ui_patterns+(n-EDITOR_ART_COUNT)*16:0;
        for(u16 i=0;i<16;i++)words[i]=source?source[i]:0;
    }else editor_baked_read(words,token);
    for(u16 row=0;row<8;row++) {
        u16 bits=ink.rows[row];
        if(bits){
            u16 delta=manage?(odd_rows&(1<<row)?0x7777:0x2222):0xffff;
            words[row*2]^=masks[bits>>4]&delta;
            words[row*2+1]^=masks[bits&15]&delta;
        }
    }
    u16 name=(DYNAMIC_BASE+slot)|0x6000;
    if(entry){
        entry->token=token;entry->colour=colour;
        entry->ink[0]=high;entry->ink[1]=low;entry->name=name;
    }
    return name;
}
static void index_commands(RowCommands *rows) {
    Paint *p=paint();
    for(u16 y=0;y<28;y++)rows[y].count=0;
    for(u16 i=0;i<p->count;i++){
        Draw *d=p->commands+i;
        for(u16 y=d->y/8;y<(d->y+d->h+7)/8&&y<28;y++)rows[y].ids[rows[y].count++]=i;
    }
}
#ifdef H40_OPTIONS
__attribute__((optimize("O3"))) u16 editor_options_prepare(Editor *e,u16 urgent) {
    Paint *p=paint();
    if(p->options_cached&2)return 1;
    Batch batch={1};
    const EditorUiPage *page=editor_ui_pages+EDITOR_UI_MANAGE;
    volatile u16 *out=editor_map_cache()+OPTIONS_MAP_WORDS;
    u16 i=p->options_warm_cells;
    if(!p->options_warm_slots)slot_ink_reset();
    while(p->options_warm_slots<SAVE_SLOTS){
        if(!urgent&&(W(0xc00008)>>8)>=143)return 0;
        slot_glyphs(e,p->options_warm_slots++);
        editor_render_service();
    }
    u16 tx=OPTIONS_MAP_X+i%OPTIONS_MAP_W,ty=OPTIONS_MAP_Y+i/OPTIONS_MAP_W;
    while(i<OPTIONS_MAP_WORDS&&(urgent||(W(0xc00008)>>8)<184)){
        const u16 *tokens=editor_page_row(page,ty-page->y);
        const u16 *strip=0;
        SlotBand band;
        /* The management rows share the editor slot tiles' vertical phase. */
        u16 slot_ty=ty-ED_MANAGE_ROW_SHIFT/8;
        if(slot_ty>=8&&slot_ty<=20) {
            band=slot_band(e,slot_ty);
            strip=editor_slot_tilemap_rows[editor_manager_tilemap_index[slot_ty-8][band.variant]];
        }
        for(;tx<OPTIONS_MAP_X+OPTIONS_MAP_W;tx++) {
            u16 name=strip&&tx>=7&&tx<33?slot_tile(&batch,&band,strip[tx-7],tx,slot_ty,1):resolve_token(&batch,tokens[tx]);
            out[i++]=name;pin_name(name,p->pinned);
        }
        tx=OPTIONS_MAP_X;ty++;
        if(editor_error)return 0;
        editor_render_service();
        if(p->upload_count>=(urgent?BATCH_UPLOADS:32)){
            flush(&batch);
            if(!urgent)break;
        }
    }
    p->options_warm_cells=i;
    flush(&batch);
    if(i!=OPTIONS_MAP_WORDS)return 0;
    p->options_choice[1]=SAVE_SLOTS;
    p->options_cached|=2;
    return 1;
}
#endif
static void warm_slot_hint(Batch *batch,volatile u16 *out,u16 load) {
    Paint *p=paint();
    const EditorUiPage *page=editor_ui_pages+EDITOR_UI_LOAD_HINT+!load;
    for(u16 y=0;y<2;y++) {
        const u16 *tokens=editor_page_row(page,y);
        for(u16 x=0;x<SLOT_SPAN_WORDS;x++) {
            u16 name=resolve_token(batch,tokens[x]);
            *out++=name;pin_name(name,p->pinned);
        }
        editor_render_service();
    }
}

static __attribute__((optimize("O3"))) void warm_slot_band(Editor *e,Batch *batch,u16 ty,volatile u16 *normal){
    Paint *p=paint();
    SlotBand band=slot_band(e,ty);
    const u16 *indices=editor_slot_tilemap_index[ty-8][band.variant];
    const u16 *strip=editor_slot_tilemap_rows[indices[0]];
    volatile u16 *variants=editor_dialog_cache()+p->family_words;
    for(u16 x=0;x<SLOT_SPAN_WORDS;x++){
        u16 name=slot_tile(batch,&band,strip[x],7+x,ty,0);
        normal[x]=name;pin_name(name,p->pinned);
    }
    for(u16 part=0;part<band.count;part++){
        u16 choice=band.first+part,top=(70+choice*12)/8;
        const u16 *selected=editor_slot_tilemap_rows[indices[part+1]];
        volatile u16 *out=variants+choice*SLOT_VARIANT_WORDS+(ty-top)*SLOT_SPAN_WORDS;
        for(u16 x=0;x<SLOT_SPAN_WORDS;x++){
            u16 name=slot_tile(batch,&band,selected[x],7+x,ty,0);
            *out++=name;pin_name(name,p->pinned);
        }
        editor_render_service();
    }
}

static void warm_load_hints(Editor *e,Batch *batch,const EditorUiPage *page){
    Paint *p=paint();
    volatile u16 *cache=editor_dialog_cache();
    u16 first_load=slot_state(e->store->slots)==2;
    p->slot_footer=0;
    if(e->dialog!=ED_LOAD)return;
    for(u16 i=1;i<SAVE_SLOTS;i++)if((slot_state(e->store->slots+i)==2)!=first_load)
        p->slot_footer=1;
    for(u16 y=0;y<2;y++){
        volatile u16 *out=cache+(21+y-page->y)*page->w+7-page->x;
        const u16 *tokens=editor_page_row(editor_ui_pages+EDITOR_UI_LOAD_HINT+!first_load,y);
        for(u16 x=0;x<SLOT_SPAN_WORDS;x++){
            u16 name=resolve_token(batch,tokens[x]);
            *out++=name;pin_name(name,p->pinned);
        }
    }
    if(p->slot_footer)warm_slot_hint(batch,cache+p->family_words+SAVE_SLOTS*SLOT_VARIANT_WORDS,!first_load);
}

static __attribute__((optimize("O3"),noinline)) void warm_slots(Editor *e,Batch *batch){
    Paint *p=paint();
    const EditorUiPage *page=page_for(e->dialog,0,0,0),*last=page_for(e->dialog,7,0,0);
    volatile u16 *normal=editor_dialog_cache();
    p->family_words=page->w*page->h;
    slot_ink_reset();
    for(u16 slot=0;slot<SAVE_SLOTS;slot++)slot_glyphs(e,slot);
    for(u16 y=0;y<page->h;y++){
        u16 ty=page->y+y;
        const u16 *tokens=editor_page_row(ty>=10?page:last,y);
        u16 band=ty>=8&&ty<=20;
        u16 hints=e->dialog==ED_LOAD&&ty>=21&&ty<23;
        for(u16 x=0;x<page->w;x++){
            u16 tx=page->x+x;
            if((band||hints)&&tx>=7&&tx<33)continue;
            u16 name=resolve_token(batch,tokens[x]);
            normal[x]=name;pin_name(name,p->pinned);
        }
        if(band)warm_slot_band(e,batch,ty,normal+7-page->x);
        normal+=page->w;
        editor_render_service();
    }
    warm_load_hints(e,batch,page);
}

static __attribute__((optimize("O3"),noinline)) u16 refresh_deleted_slot(Editor *e) {
    Paint *p=paint();Batch batch={1};
    const EditorUiPage *page=page_for(e->dialog,0,0,0);
    volatile u16 *cache=editor_dialog_cache();
    u16 top=70+e->slot*12;
    slot_ink_reset();
    for(u16 ty=top/8;ty<(top+17)/8;ty++)
        warm_slot_band(e,&batch,ty,cache+(ty-page->y)*page->w+7-page->x);
    warm_load_hints(e,&batch,page);
    flush(&batch);
    if(editor_error){editor_error=0;return 0;}

    /* Drop old pins after the new strips are ready. Two neighbouring
       highlight variants can share a tile row with the deleted slot. */
    for(u16 i=0;i<sizeof(p->pinned);i++)p->pinned[i]=0;
    for(u16 i=0;i<p->family_words;i++)pin_name(cache[i],p->pinned);
    cache+=p->family_words;
    for(u16 slot=0;slot<SAVE_SLOTS;slot++,cache+=SLOT_VARIANT_WORDS){
        u16 row=70+slot*12;
        u16 count=((row+17)/8-row/8)*SLOT_SPAN_WORDS;
        for(u16 i=0;i<count;i++)pin_name(cache[i],p->pinned);
    }
    if(p->slot_footer)for(u16 i=0;i<2*SLOT_SPAN_WORDS;i++)pin_name(cache[i],p->pinned);
    p->family_states[e->slot]=SAVE_DELETED;
    return 1;
}
static __attribute__((noinline)) void warm_family(Editor *e,RowCommands *rows) {
    Paint *p=paint();release_family();Batch batch={0};BaseTiles base={0};
    u16 count=e->dialog==ED_HORIZON?ED_HORIZON_COUNT:e->dialog==ED_TERRAIN?ED_TERRAIN_COUNT:ED_UNSAVED_COUNT;
    volatile u16 *target=editor_dialog_cache();
    if(e->dialog==ED_LOAD||e->dialog==ED_SLOTS)warm_slots(e,&batch);
    else for(u16 variant=0;variant<count;variant++) {
        u16 caret=e->caret,choice=variant;
        const EditorUiPage *page=page_for(e->dialog,choice,caret,0);p->family_words=page->w*page->h;
        commands(e,choice,caret);selection(e);
        index_commands(rows);
        volatile u16 *out=target+variant*p->family_words;
        for(u16 y=0;y<page->h;y++) {
            const u16 *tokens=editor_page_row(page,y);
            for(u16 x=0;x<page->w;x++) {
                u16 name=*tokens++;
                if(name!=65535){name=resolve_token(&batch,name);*out++=name;pin_name(name,p->pinned);continue;}
                u16 tx=page->x+x,ty=page->y+y;
                u16 back,painted;name=patch(e,&base,&batch,rows+ty,page,tx,ty,&back,&painted);
                *out++=name;pin_name(name,p->pinned);
            }
        }
    }
    p->family_dialog=e->dialog;p->family_count=0;
    for(u16 i=0;i<DYNAMIC_COUNT;i++)if((p->pinned[i>>3])&(1<<(i&7)))p->family_count++;
    for(u16 i=0;i<8;i++)p->family_states[i]=e->store->slots[i].state;
    if(e->dialog!=ED_LOAD&&e->dialog!=ED_SLOTS)commands(e,e->choice,e->caret);
}
static void dialog_rect(u8 *left,u8 *right,u16 x,u16 y,u16 w,u16 h) {
    u16 x0=x/8,x1=(x+w+7)/8,y1=(y+h+7)/8;
    for(u16 row=y/8;row<y1&&row<28;row++){if(x0<left[row])left[row]=x0;if(x1>right[row])right[row]=x1;}
}
static __attribute__((optimize("O3"),noinline)) u16 dialog_update(Editor *e) {
    Paint *p=paint();
    if(e->dialog!=p->last_dialog||!(family_supported(e->dialog)||e->dialog==ED_NAME))return 0;
    if(e->page!=p->last_page||e->vx!=p->last_vx||e->vy!=p->last_vy||e->map_generation!=p->last_generation||e->selected!=p->last_selected||e->terrain!=p->last_terrain||e->placement_error!=p->last_error||e->focus!=p->last_focus||e->button!=p->last_button)return 0;
    if(e->dialog==ED_LOAD||e->dialog==ED_SLOTS)for(u16 j=0;j<8;j++)for(u16 i=0;i<9;i++)if(p->old_names[9+j*9+i]!=e->store->slots[j].name[i])return 0;
    const EditorUiPage *before=page_for(e->dialog,p->last_choice,p->last_caret,p->last_name_valid),*after=dialog_page(e);
    if(!before||!after)return 0;
    u16 name_entry=e->dialog==ED_NAME;
    if(name_entry){
        if(editor_reference_mode)return 0;
        for(u16 i=0;i<8;i++)if(editor_name_index[(u8)e->name[i]]>=37)return 0;
    }else if(p->family_dialog!=e->dialog)return 0;
    Batch batch={0};selection(e);
    u8 left[28],right[28];for(u16 y=0;y<28;y++){left[y]=40;right[y]=0;}
    if(name_entry) {
        if(e->caret!=p->last_caret){dialog_rect(left,right,72+e->caret*22,92,20,32);dialog_rect(left,right,72+p->last_caret*22,92,20,32);}
        for(u16 i=0;i<8;i++)if(e->name[i]!=p->old_names[i])dialog_rect(left,right,72+i*22,103,20,8);
        if(save_name_valid(e->name)!=p->last_name_valid)dialog_rect(left,right,NAME_HINT_X,NAME_FOOTER_Y,200,8);
    } else if(e->choice!=p->last_choice) {
        u16 bx=60,w=200,origin=70,step=12,h=10;
        if(e->dialog==ED_HORIZON||e->dialog==ED_TERRAIN){bx=88;w=144;origin=ED_HORIZON_FIRST_Y-1;step=UI_OPTIONS_ROW;}
        if(e->dialog==ED_CHANGED){origin=ED_CHANGED_FIRST_Y-1;step=UI_OPTIONS_ROW;}
        if(e->dialog==ED_UNSAVED){bx=ED_UNSAVED_X;w=ED_UNSAVED_WIDTH;origin=ED_UNSAVED_Y;step=UI_OPTIONS_ROW;h=8;}
        dialog_rect(left,right,bx,origin+e->choice*step,w,h);dialog_rect(left,right,bx,origin+p->last_choice*step,w,h);
        if(e->dialog==ED_LOAD&&((e->store->slots[e->choice].state==SAVE_TRACK)!=(e->store->slots[p->last_choice].state==SAVE_TRACK)))dialog_rect(left,right,60,ED_SLOT_PRIMARY_Y,200,8);
    }
    u16 page_x=after->x,page_y=after->y,page_w=after->w;
    /* Resolve the current name on demand. The visible map's references
       protect its patterns until the replacement batch has committed. */
    if(name_entry) {
        for(u16 ty=page_y;ty<page_y+after->h;ty++)if(left[ty]<right[ty]){
            const u16 *tokens=editor_page_row(after,ty-page_y);
            for(u16 tx=left[ty];tx<right[ty];tx++){
                u16 token=tokens[tx-page_x];
                u16 name=token==65535?name_tile(e,&batch,tx,ty):resolve_token(&batch,token);
                if(name!=65535)dialog_cell(ty*64+tx,name);
            }
        }
    }else if(e->dialog==ED_LOAD||e->dialog==ED_SLOTS){
        const volatile u16 *normal=editor_dialog_cache();
        for(u16 ty=page_y;ty<page_y+after->h;ty++)if(left[ty]<right[ty]){
            const volatile u16 *old=slot_family_row(e,p->last_choice,ty);
            const volatile u16 *next=slot_family_row(e,e->choice,ty);
            const volatile u16 *neutral=normal+(ty-page_y)*page_w+7-page_x;
            if(!old)old=neutral;
            if(!next)next=neutral;
            u16 first=ty*64+left[ty],last=ty*64+right[ty];
            if(first<p->dirty_first[0])p->dirty_first[0]=first;
            if(last>p->dirty_last[0])p->dirty_last[0]=last;
            volatile u16 *target=editor_shadow()+ty*64+7;
            for(u16 tx=left[ty]-7;tx<right[ty]-7;tx++){
                u16 before=old[tx],after=next[tx];
                if(before!=after){
                    use(before,-1);use(after,1);
                    target[tx]=after;
                }
            }
        }
    }else{
        volatile u16 *cache=editor_dialog_cache();
        const volatile u16 *old_names=cache+p->last_choice*p->family_words;
        const volatile u16 *new_names=cache+e->choice*p->family_words;
        for(u16 ty=page_y;ty<page_y+after->h;ty++) {
            u16 source=(ty-page_y)*page_w-page_x,dest=ty*64;
            for(u16 tx=left[ty];tx<right[ty];tx++)if(new_names[source+tx]!=old_names[source+tx])
                dialog_cell(dest+tx,new_names[source+tx]);
        }
    }
    flush(&batch);for(u16 i=0;i<9;i++)p->old_names[i]=e->name[i];p->snapshot_stale=1;remember(e);return 1;
}
static __attribute__((optimize("O3"),noinline)) void dialog_open(Editor *e) {
    Paint *p=paint();Batch batch={0};const EditorUiPage *page=dialog_page(e);
    u16 slots=e->dialog==ED_LOAD||e->dialog==ED_SLOTS;
    const volatile u16 *cache=editor_dialog_cache()+(slots?0:e->choice*p->family_words);
    volatile u16 *back=shadow(1);
    for(u16 y=0;y<page->h;y++){
        u16 ty=page->y+y;
        const volatile u16 *row=slots?slot_family_row(e,e->choice,ty):0;
        for(u16 x=0;x<page->w;x++){
            u16 tx=page->x+x,at=ty*64+tx;
            u16 name=row&&tx>=7&&tx<33?row[tx-7]:cache[y*page->w+x];
            dialog_cell(at,name);
            if(back[at]){back[at]=0;if(at<p->dirty_first[1])p->dirty_first[1]=at;if(at+1>p->dirty_last[1])p->dirty_last[1]=at+1;}
        }
    }
    flush(&batch);selection(e);p->snapshot_stale=1;
    for(u16 i=0;i<9;i++)p->old_names[i]=e->name[i];
    for(u16 j=0;j<8;j++)for(u16 i=0;i<9;i++)p->old_names[9+j*9+i]=e->store->slots[j].name[i];
    remember(e);
}
static void background_release(void){Paint *p=paint();p->background_valid=0;for(u16 i=0;i<sizeof(p->background_pinned);i++)p->background_pinned[i]=0;}
static void background_rect(u16 x,u16 y,u16 w,u16 h) {
    Paint *p=paint();u16 left=(x/8)&~1,top=y/8,right=((x+w+7)/8+1)&~1,bottom=(y+h+7)/8;
    if(left<p->background_left)p->background_left=left;if(top<p->background_top)p->background_top=top;
    if(right>p->background_right)p->background_right=right;if(bottom>p->background_bottom)p->background_bottom=bottom;
}
static __attribute__((optimize("O3"),noinline)) void background_selection(Editor *e) {
    Paint *p=paint();Batch batch={0};
    if(p->old_selection){background_rect(p->old_left,p->old_top,p->old_sw+1,p->old_sh+1);native_border(e,&batch,p->old_left,p->old_top,p->old_sw,p->old_sh,0);}
    if(p->last_focus==ED_BUTTONS) {
        const EditorUiPage *button=editor_ui_pages+EDITOR_UI_BUTTON+p->last_button;
        background_rect(button->x*8,button->y*8,button->w*8,button->h*8);
        if(e->dialog==ED_HELP&&p->last_button==4)return;
        for(u16 y=button->y;y<button->y+button->h;y++)for(u16 x=button->x;x<button->x+button->w;x++)dialog_cell(y*64+x,editor_base_names[y*40+x]|0x6000);
    }
}
static __attribute__((optimize("O3"),noinline)) void background_save(void) {
    Paint *p=paint();p->background_left=40;p->background_top=28;p->background_right=p->background_bottom=0;
    helper_refs(1);helper_job(0);
#ifdef __m68k__
    MARK(0x7d);
#endif
    const u16 *refs=p->next_refs;
    for(u16 i=0;i<DYNAMIC_COUNT/8;i++,refs+=8) {
        u8 bits=0;
        if(refs[0])bits|=1;if(refs[1])bits|=2;if(refs[2])bits|=4;if(refs[3])bits|=8;
        if(refs[4])bits|=16;if(refs[5])bits|=32;if(refs[6])bits|=64;if(refs[7])bits|=128;
        p->background_pinned[i]=bits;
    }
    u16 values[13]={p->last_generation,p->last_vx,p->last_vy,p->last_page,p->last_selected,p->last_terrain,p->last_error,p->last_focus,p->last_button,p->last_py,p->last_column,p->last_row,p->last_px};
    for(u16 i=0;i<13;i++)p->background_state[i]=values[i];p->background_valid=1;
}
static __attribute__((optimize("O3"),noinline)) void help_open(Editor *e) {
    Paint *p=paint();Batch batch={0};
#ifdef __m68k__
    MARK(p->helper_valid?0x7b:0x7c);
#endif
    if(!p->helper_valid) {
        p->helper_preparing=1;release_family();
        const EditorUiPage *help=editor_ui_pages+EDITOR_UI_HELP;
        for(u16 y=0;y<16;y++){
            const u16 *tokens=editor_page_row(help,y);
            for(u16 x=0;x<28;x++){u16 name=resolve_token(&batch,tokens[x])|0x6000;helper_plan[y*28+x]=name;pin_name(name,p->pinned);}
        }
        if(p->upload_count)helper_job(2);
        for(u16 i=0;i<sizeof(p->helper_slots);i++)p->helper_slots[i]=p->pinned[i];
        p->helper_preparing=2;p->helper_valid=1;
    }
    helper_refs(1);
#ifdef __m68k__
    MARK(0x7e);
#endif
    helper_job(1);
#ifdef __m68k__
    MARK(0x7f);
#endif
    helper_refs(0);
#ifdef __m68k__
    MARK(0x79);
#endif
    if(p->dirty_first[0]>216)p->dirty_first[0]=216;
    for(u16 plane=0;plane<2;plane++){if(p->dirty_first[plane]>454)p->dirty_first[plane]=454;if(p->dirty_last[plane]<1442)p->dirty_last[plane]=1442;}
    flush(&batch);p->helper_preparing=0;release_family();selection(e);p->snapshot_stale=1;remember(e);
}
static u16 background_matches(Editor *e) {
    u16 values[13]={e->map_generation,e->vx,e->vy,e->page,e->selected,e->terrain,e->placement_error,e->focus,e->button,e->py,e->column,e->row,e->px};
    for(u16 i=0;i<13;i++)if(values[i]!=paint()->background_state[i])return 0;return 1;
}
static __attribute__((optimize("O3"),noinline)) void background_prepare(Editor *e) {
    Paint *p=paint();
    u16 left=p->background_left,top=p->background_top,right=p->background_right,bottom=p->background_bottom;
    volatile u16 *saved_names=editor_background_cache(),*front=shadow(0),*back=shadow(1);
    for(u16 y=top;y<bottom;y++) {
        u16 at=y*64+left;volatile CopyWord *out=(volatile CopyWord *)(front+at),*source=(volatile CopyWord *)(saved_names+at),*zero=(volatile CopyWord *)(back+at);
        for(u16 words=(right-left)/2;words;words--){*out++=*source++;*zero++=0;}
    }
    u16 x0=left>4?left:4,x1=right<22?right:22,y0=top>3?top:3,y1=bottom<21?bottom:21;
    for(u16 y=y0;y<y1;y++) {
        volatile u16 *terrain=editor_map_cache()+3600+(e->vy*2+y-3)*60+e->vx*2+x0-4,*b=back+y*64+x0;
        for(u16 words=x1-x0;words;words--)*b++=*terrain++;
    }
    x0=left>25?left:25;x1=right<37?right:37;y0=top>7?top:7;y1=bottom<19?bottom:19;
    for(u16 y=y0;y<y1;y++) {
        const u16 *terrain=editor_picker_background[e->page==10]+(y-7)*12+x0-25;volatile u16 *b=back+y*64+x0;
        for(u16 words=x1-x0;words;words--)*b++=*terrain++;
    }
    /* Only the XOR outline composes terrain into Plane A in an ordinary
       view. Restore raw B rows in bulk, then suppress B at those few cells. */
    u16 dialog=e->dialog;e->dialog=ED_NONE;selection(e);e->dialog=dialog;
    if(p->selection)for(u16 y=p->top/8;y<=(p->top+p->sh)/8;y++)for(u16 x=p->left/8;x<=(p->left+p->sw)/8;x++) {
        u16 at=y*64+x;if((front[at]&2047)>=DYNAMIC_BASE)back[at]=0;
    }
    const volatile CopyWord *saved=(const volatile CopyWord *)(editor_background_cache()+EDITOR_PLANE_WORDS);CopyWord *counts=(CopyWord *)p->next_refs;
    for(u16 i=0;i<EDITOR_REF_BYTES/32;i++){counts[0]=saved[0];counts[1]=saved[1];counts[2]=saved[2];counts[3]=saved[3];counts[4]=saved[4];counts[5]=saved[5];counts[6]=saved[6];counts[7]=saved[7];counts+=8;saved+=8;}
    for(u16 plane=0;plane<2;plane++){p->dirty_first[plane]=top*64+left;p->dirty_last[plane]=(bottom-1)*64+right;}
}

static void background_restore(Editor *e) {
    Paint *p=paint();Batch batch={0};
    background_prepare(e);flush(&batch);background_release();
    selection(e);p->snapshot_stale=1;remember(e);
}

/* The slot list extends above and below the name panel. Reuse its saved
   background there and resolve just the visible name page before commit. */
static void open_name(Editor *e) {
    Paint *p=paint();Batch batch={1};BaseTiles base={0};RowCommands rows[28];
    const EditorUiPage *page=dialog_page(e);
    background_prepare(e);
    commands(e,e->choice,e->caret);selection(e);index_commands(rows);
    for(u16 y=page->y;y<page->y+page->h;y++){
        const u16 *tokens=editor_page_row(page,y-page->y);
        for(u16 x=page->x;x<page->x+page->w;x++){
            u16 token=*tokens++,back=0;
            u16 name=token==65535?name_tile(e,&batch,x,y):resolve_token(&batch,token);
            if(name==65535){
                u16 painted;
                name=patch(e,&base,&batch,rows+y,page,x,y,&back,&painted);
                if(painted)back=0;
            }
            queue(&batch,x,y,name,back);
        }
        editor_render_service();
    }
    /* Cold uploads can span blanks. Keep the old modal visible while
       loading its replacement, then publish both name tables together. */
    batch.defer_names=0;flush(&batch);
    for(u16 i=0;i<9;i++)p->old_names[i]=e->name[i];
    p->snapshot_stale=1;remember(e);
}

void editor_render(Editor *e) {
    Paint *p=paint();editor_error=0;editor_render_cells=editor_render_uploads=0;
#ifdef H40_OPTIONS
    if((e->dialog==ED_OPTIONS||e->dialog==ED_MANAGE)&&p->valid&&p->last_dialog==e->dialog) {
        if(e->choice!=p->last_choice){
            Batch batch={0};
            options_names(e->dialog,p->last_choice,3);
            options_names(e->dialog,e->choice,e->choice&1?1:2);
            flush(&batch);
        }
        remember(e);return;
    }
    if(e->options_version&&p->valid&&options_restore(e)){
        Batch batch={0};
        options_names(e->dialog,e->choice,e->choice&1?1:2);
        flush(&batch);
        /* The next uncached dialog repaints this window rectangle. */
        p->old_count=0;
        remember(e);return;
    }
#endif
    if(p->valid&&!e->dialog&&p->last_dialog&&p->background_valid) {
        if(background_matches(e)){release_family();background_restore(e);return;}
        background_release();
    }
    if(p->valid&&!p->last_dialog&&e->dialog&&!p->background_valid){background_save();background_selection(e);}
    if(p->background_valid&&e->dialog){const EditorUiPage *panel=dialog_page(e);if(panel)background_rect(panel->x*8,panel->y*8,panel->w*8,panel->h*8);}
    u16 returning_to_slots=p->last_dialog==ED_DELETE&&e->dialog==e->delete_return&&
                           (e->dialog==ED_LOAD||e->dialog==ED_SLOTS);
    if(p->valid&&p->family_dialog) {
        u16 confirming=e->dialog==ED_DELETE&&p->family_dialog==e->delete_return;
        u16 stale=p->family_dialog!=e->dialog&&!confirming;
        if(!stale&&(e->dialog==ED_LOAD||e->dialog==ED_SLOTS)){
            u16 changed=0;
            for(u16 j=0;j<SAVE_SLOTS;j++){
                if(p->family_states[j]!=e->store->slots[j].state)changed|=1<<j;
                for(u16 i=0;i<9;i++)if(p->old_names[9+j*9+i]!=e->store->slots[j].name[i])changed|=1<<j;
            }
            if(changed)
                stale=!(returning_to_slots&&changed==(1<<e->slot)&&
                        e->store->slots[e->slot].state==SAVE_DELETED&&refresh_deleted_slot(e));
        }
        if(stale)release_family();
    }
    if(!editor_reference_mode&&p->valid&&e->dialog==ED_HELP&&(!p->last_dialog||p->last_dialog==ED_HELP)&&p->background_valid&&background_matches(e)) {
        /* Help is an immutable opaque page. A background restore does not
           restore the old Draw snapshot, so always apply the page on entry. */
        if(p->last_dialog!=ED_HELP)help_open(e);else remember(e);return;
    }
    if(p->valid&&!e->dialog&&!p->last_dialog){ordinary_update(e);p->snapshot_stale=1;return;}
    if(!editor_reference_mode&&p->valid&&e->dialog==ED_NAME&&p->last_dialog!=ED_NAME&&
       p->background_valid&&background_matches(e)){open_name(e);return;}
    if(p->valid&&dialog_update(e))return;
    commands(e,e->choice,e->caret);selection(e);
    BaseTiles base={0};
    const EditorUiPage *page=dialog_page(e);
    u16 full=!p->valid,retried=0;Batch batch={0};
    if(full){
#ifdef H40_OPTIONS
      if(!standalone(e))
#endif
        for(u16 y=0;y<30;y++)for(u16 x=0;x<30;x++)cache_cell(e,x,y);
    }
    else if(e->map_generation!=p->last_generation)for(u16 y=e->dirty_top;y<e->dirty_bottom;y++)for(u16 x=e->dirty_left;x<e->dirty_right;x++)cache_cell(e,x,y);
    if(full) {
        /* A mode change may have overwritten the shared painter arena. Remove
           its visible references before reusing any of the pattern slots. */
        p->upload_count=0;clean_ranges();
        for(u16 i=0;i<DYNAMIC_COUNT;i++)editor_pattern_refs[i]=p->next_refs[i]=0;
#ifdef H40_OPTIONS
        if(standalone(e)){
            /* editor_video_enter cleared both plane tables before the first draw. */
            for(u16 i=0;i<2*EDITOR_PLANE_WORDS;i++)editor_shadow()[i]=0;
        }else
#endif
        {
        for(u16 plane=0;plane<2;plane++)for(u16 y=0;y<28;y++) {
            u16 row[64];editor_vram_read_words((plane?0xe000:0xc000)+y*128,row,64);
            for(u16 x=0;x<64;x++){shadow(plane)[y*64+x]=row[x];if(!plane&&x<40)use(row[x],1);}
        }
        for(u16 i=0;i<DYNAMIC_COUNT;i++)editor_pattern_refs[i]=p->next_refs[i];
        restore_base(e,&base,&batch);
        for(u16 i=0;i<DYNAMIC_COUNT;i++)editor_pattern_refs[i]=0;
        }
        reset_cache();
    }
#ifdef H40_OPTIONS
    if(standalone(e))batch.defer_names=1;
#endif
    u16 scrolled=!full&&!e->dialog&&!p->last_dialog&&(e->vx!=p->last_vx||e->vy!=p->last_vy);
    if(scrolled)refresh_map(e,&base,&batch);
    u16 names_changed=0;
    for(u16 i=0;i<9;i++)if(p->old_names[i]!=e->name[i])names_changed|=1;
    for(u16 j=0;j<8;j++)for(u16 i=0;i<9;i++)if(p->old_names[9+j*9+i]!=e->store->slots[j].name[i])names_changed|=2<<j;
    RowCommands rows[28];
    if(!editor_reference_mode&&page&&family_supported(e->dialog)&&p->family_dialog!=e->dialog)warm_family(e,rows);
    if(!full&&(!p->last_dialog||returning_to_slots)&&p->background_valid&&background_matches(e)&&p->family_dialog==e->dialog){dialog_open(e);return;}
    index_commands(rows);
    u8 dirty[140];for(u16 i=0;i<140;i++)dirty[i]=0;
#ifdef H40_OPTIONS
    if(full&&standalone(e))
        for(u16 i=0;i<p->count;i++) {
            const Draw *d=p->commands+i;mark(dirty,d->x,d->y,d->w,d->h);
        }
#endif
    if(!full) {
#ifdef H40_OPTIONS
        if(e->options_version&&!p->old_count&&options_page_index(p->last_dialog)<2)
            mark(dirty,OPTIONS_MAP_X*8,OPTIONS_MAP_Y*8,OPTIONS_MAP_W*8,OPTIONS_MAP_H*8);
#endif
        /* Reopening a modal must redraw it even when its commands match the
           snapshot retained before the previous background restoration. */
        if(page&&e->dialog!=p->last_dialog)mark(dirty,page->x*8,page->y*8,page->w*8,page->h*8);
        if(p->snapshot_stale&&p->last_dialog){const EditorUiPage *old=page_for(p->last_dialog,p->last_choice,p->last_caret,p->last_name_valid);if(old)mark(dirty,old->x*8,old->y*8,old->w*8,old->h*8);}
        /* Ordinary updates bypass the command list. Refresh the small shared
           controls when a modal takes over, even if its values happen to
           match an older command-list snapshot. */
        if(!p->last_dialog) {
            mark(dirty,33,172,137,5);mark(dirty,180,24,5,144);mark(dirty,201,152,96,6);mark(dirty,32,192,160,8);
            if(p->last_focus==ED_BUTTONS){const EditorUiPage *old=editor_ui_pages+EDITOR_UI_BUTTON+p->last_button;mark(dirty,old->x*8,old->y*8,old->w*8,old->h*8);}
        }
        if(e->page!=p->last_page)mark(dirty,200,56,96,96);
        if(e->vx!=p->last_vx||e->vy!=p->last_vy) {
            if(!scrolled)mark(dirty,32,24,144,144);

        }
        else if(e->map_generation!=p->last_generation) {
            s16 l=(s16)e->dirty_left-e->vx,t=(s16)e->dirty_top-e->vy,r=(s16)e->dirty_right-e->vx,b=(s16)e->dirty_bottom-e->vy;
            if(l<0)l=0;if(t<0)t=0;if(r>9)r=9;if(b>9)b=9;
            if(r>l&&b>t)mark(dirty,32+l*16,24+t*16,(r-l)*16,(b-t)*16);
        }
        for(u16 i=0;i<p->count||i<p->old_count;i++) {
            u16 changed=i>=p->count||i>=p->old_count||!equal(p->commands+i,p->previous+i)||mutable_text(e,p->commands+i,names_changed);
            if(!changed)continue;
            if(i<p->count){Draw *d=p->commands+i;mark(dirty,d->x,d->y,d->w,d->h);}
            if(i<p->old_count){Draw *d=p->previous+i;mark(dirty,d->x,d->y,d->w,d->h);}
        }
        u16 moved=scrolled||p->old_selection!=p->selection||p->left!=p->old_left||p->top!=p->old_top||p->sw!=p->old_sw||p->sh!=p->old_sh;
        if(p->selection&&moved)mark_border(dirty,p->left,p->top,p->sw,p->sh);
        if(p->old_selection&&moved)mark_border(dirty,p->old_left,p->old_top,p->old_sw,p->old_sh);
    }
retry:
#ifdef H40_OPTIONS
    if(standalone(e)){
        if(retried)for(u16 i=0;i<140;i++)dirty[i]=255;
        for(u16 y=0;y<28;y++){
            const u8 *row=dirty+y*5;
            if(row[0]|row[1]|row[2]|row[3]|row[4])dialog_strip(e,&batch,y,rows+y,row);
            editor_render_service();
            if(editor_error)break;
        }
        if(editor_error==2&&!retried++){
            batch.defer_names=0;
            restore_base(e,&base,&batch);reset_cache();
            for(u16 i=0;i<DYNAMIC_COUNT;i++)editor_pattern_refs[i]=0;
            editor_cache_reclaims++;editor_error=0;batch.defer_names=1;goto retry;
        }
    }else
#endif
    for(u16 group=0;group<140;group++) {
      u16 flags=full?255:dirty[group];
      if(!flags)continue;
      for(u16 bit=0;bit<8;bit++,flags>>=1) {
        if(!(flags&1))continue;
        u16 cell=group*8+bit,y=cell/40,x=cell-y*40;
        u16 b,painted;u16 result=patch(e,&base,&batch,rows+y,page,x,y,&b,&painted);
        if(editor_error==2) {
            if(retried++){flush(&batch);return;}
            restore_base(e,&base,&batch);reset_cache();
            for(u16 i=0;i<DYNAMIC_COUNT;i++)editor_pattern_refs[i]=0;
            editor_cache_reclaims++;editor_error=0;full=1;goto retry;
        }
        /* A patch is a complete tile, including its composed background. */
        if(painted)b=0;
        /* General modal preparation can also replace shared controls outside
           the panel. Restore their names along with the saved reference counts. */
        if(p->background_valid&&e->dialog)background_rect(x*8,y*8,8,8);
        queue(&batch,x,y,result,b);
      }
    }
#ifdef H40_OPTIONS
    batch.defer_names=0;
    if(e->dialog==ED_OPTIONS||e->dialog==ED_MANAGE)options_names(e->dialog,e->choice,e->choice&1?1:2);
#endif
    flush(&batch);
#ifdef H40_OPTIONS
    if(e->options_version)options_keep(e);
#endif
    for(u16 i=0;i<p->count;i++)p->previous[i]=p->commands[i];p->old_count=p->count;
    for(u16 i=0;i<9;i++)p->old_names[i]=e->name[i];
    for(u16 j=0;j<8;j++)for(u16 i=0;i<9;i++)p->old_names[9+j*9+i]=e->store->slots[j].name[i];
    p->snapshot_stale=0;remember(e);
}
