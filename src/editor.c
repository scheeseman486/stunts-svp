#include "editor.h"
#include "editor_renderer.h"
#include "editor_assets.h"
#include "genesis.h"
#include "video_mode.h"
#include "pad.h"
#include "mouse.h"
#include "ui_pointer.h"
#include "menu.h"
#include "editor_track.h"
#ifdef H40_OPTIONS
#include "h40_results.h"
#include "h40_menu_fade.inc"
#endif
Editor editor;
SaveStore editor_store;
UiInput editor_input;
u16 editor_active,editor_frames,editor_buffered_events;
typedef struct {u16 pad;s16 x,y;u8 clicked,buttons;} InputEvent;
static struct {u16 previous,held,repeat,rate,epoch,head,count;} sampler;
typedef char input_event_size[(sizeof(InputEvent)==8)?1:-1];
static InputEvent *input_events(void){return (InputEvent *)(editor_workspace.bytes+sizeof(EditorWorkspace)-EDITOR_INPUT_QUEUE_BYTES);}
static u16 refresh_epoch,rendering,render_commits;
static void poll_inputs(void);
static u16 save_available;
static u16 video_visible;
#ifdef H40_OPTIONS
static SaveDirectoryScan options_scan;
static u16 standalone_dialog(void){return editor.options_version!=0;}
#endif
static u16 render_saw_blank,render_last_line,render_cursor_published;
/* Art ends at pattern 1485; pointer is 1507..1510. Preview sprites name
   existing metatile patterns directly, so they need no duplicate ROM/VRAM art. */
enum { ED_CORNER=1511,ED_LINE=1512,ED_VERTICAL=1513,ED_ANGLE=1514,ED_PROMPT=1515 };
static u16 sprite_focus,sprite_button,sprite_start,sprite_ink,sprite_dialog;
static struct {u16 sat[128],corner[16],count,corner_dirty,keys[11],valid,prompt_pattern,prompt_pending,chrome_count,brush_page,brush_id,brush_terrain,brush_position;} sprites;
/* Map: 12 outline + 16 preview entries. Picker: two 12-entry outlines.
   Controller focus suspends a stationary mouse's map preview. */
typedef char sprite_buffer_fits[(4*(12+16)<=128)?1:-1];
static void sprite(u16 *sat,u16 *count,s16 x,s16 y,u16 name) {
    u16 *s=sat+(*count)*4;s[0]=y+128;s[1]=*count+2;s[2]=name|0x8000;s[3]=x+128;(*count)++;
}
static void outline_sprites(u16 *sat,u16 *count,u16 x,u16 y,u16 w,u16 h) {
    for(u16 i=0;i<4;i++)sprite(sat,count,x+(i&1?w-8:0),y+(i&2?h-8:0),ED_ANGLE|0x6000|(i&1?0x800:0)|(i&2?0x1000:0));
    for(u16 i=8;i+8<w;i+=8){sprite(sat,count,x+i,y,ED_LINE|0x6000);sprite(sat,count,x+i,y+h-8,ED_LINE|0x7000);}
    for(u16 i=8;i+8<h;i+=8){sprite(sat,count,x,y+i,ED_VERTICAL|0x6000);sprite(sat,count,x+w-8,y+i,ED_VERTICAL|0x6800);}
}
static void editor_sprites_prepare(void) {
    u16 preview=0;
    if(!editor.dialog&&editor.focus==ED_MAP&&editor_input.connected&&editor_input.x>=32&&editor_input.x<176&&editor_input.y>=24&&editor_input.y<168&&!editor.drag_bar)
        preview=1+(editor_input.x-32)/16+((editor_input.y-24)/16)*9;
    if(sprite_focus!=editor.focus||sprite_button!=editor.button)sprite_start=editor_frames;
    u16 phase=(editor_frames-sprite_start)/((W(0xa10000)&0x40)?15:18);
    u16 prompt=editor.dialog==sprite_dialog&&editor_input.connected?editor.prompt_hover:0;
    if(prompt&&editor.dialog==ED_NAME&&save_name_valid(editor.name))prompt|=0x200;
    u16 keys[11]={editor.dialog,editor.focus,editor.page,editor.selected,editor.terrain,editor.button,preview,editor.focus==ED_BUTTONS?(phase&1):0,editor.px,editor.py,prompt};
    u16 changed=sprites.valid?0:2048;for(u16 i=0;i<11;i++)if(keys[i]!=sprites.keys[i])changed|=1<<i;
    if(!changed)return;
    for(u16 i=0;i<11;i++)sprites.keys[i]=keys[i];sprites.valid=1;
    u16 *sat=sprites.sat,count=0;
    sprites.prompt_pending=0;
    /* Moving the brush reuses the prepared controls/outline prefix. */
    if(changed==64){count=sprites.chrome_count;goto preview_sprites;}
    if(!editor.dialog) {
        if(editor.focus==ED_BUTTONS) {
            static const u16 box[6][4]={{201,160,94,12},{201,174,46,12},{249,174,46,12},{201,188,46,12},{197,23,102,22},{249,188,46,12}};
            u16 ink=phase&1?13:14;
            if(sprite_ink!=ink){u16 at=0;for(u16 y=0;y<8;y++)for(u16 half=0;half<2;half++){u16 word=0;for(u16 x=0;x<4;x++){u16 col=x+half*4;word=(word<<4)|(((y<2&&col<7)||(col<2&&y<7))?ink:0);}sprites.corner[at++]=word;}sprite_ink=ink;sprites.corner_dirty=1;}
            const u16 *b=box[editor.button];
            for(u16 i=0;i<4;i++)sprite(sat,&count,b[0]+(i&1?b[2]-8:0),b[1]+(i&2?b[3]-8:0),ED_CORNER|0x6000|(i&1?0x800:0)|(i&2?0x1000:0));
        }
        /* Resolve a brush once. A click/pad pick already supplies its owner;
           ordinary map movement and picker hover reuse that retained origin. */
        if(sprites.brush_page!=editor.page||sprites.brush_id!=editor.selected||sprites.brush_terrain!=editor.terrain) {
            sprites.brush_page=editor.page;sprites.brush_id=editor.selected;sprites.brush_terrain=editor.terrain;sprites.brush_position=0;
            if((editor.page==10)==!!editor.terrain) {
                if(editor.py<6) {
                    u16 x,y,id=editor_picker_owner(editor.page,editor.px,editor.py,&x,&y);
                    if(id==editor.selected)sprites.brush_position=1+y*6+x;
                }
                for(u16 y=0;y<6&&!sprites.brush_position;y++)for(u16 x=0;x<6;x++) {
                    u16 ox,oy,id=editor_picker_owner(editor.page,x,y,&ox,&oy);
                    if(ox==x&&oy==y&&id==editor.selected){sprites.brush_position=1+y*6+x;break;}
                }
            }
        }
        if(sprites.brush_position) {
            u16 x=(sprites.brush_position-1)%6,y=(sprites.brush_position-1)/6;
            u16 multi=editor.terrain?0:editor_multi[editor.selected],w=(1+!!(multi&2))*16,h=(1+!!(multi&1))*16;
            if(x*16+w>96)w=96-x*16;if(y*16+h>96)h=96-y*16;
            outline_sprites(sat,&count,200+x*16,56+y*16,w,h);
        }
        if(editor.focus==ED_PICKER&&editor.py<6) {
            u16 x,y,id=editor_picker_owner(editor.page,editor.px,editor.py,&x,&y);
            u16 multi=editor.page==10||id>=186?0:editor_multi[id],w=(1+!!(multi&2))*16,h=(1+!!(multi&1))*16;
            if(x*16+w>96)w=96-x*16;if(y*16+h>96)h=96-y*16;
            if(id!=editor.selected||((editor.page==10)!=!!editor.terrain))outline_sprites(sat,&count,200+x*16,56+y*16,w,h);
        }
        sprites.chrome_count=count;
preview_sprites:
        if(preview) {
            if(count)sat[(count-1)*4+1]=count+1;
            u16 x=(editor_input.x-32)/16,y=(editor_input.y-24)/16;
            const EditorMetatile *m=editor.terrain?editor_terrain+editor.selected:editor.selected==84?editor_pipe:editor_foreground+editor.selected;
            for(u16 ty=0;ty<m->height&&y*2+ty<18;ty++)for(u16 tx=0;tx<m->width&&x*2+tx<18;tx++) {
                u16 name=m->names[ty*m->width+tx];if(name&2047)sprite(sat,&count,32+x*16+tx*8,24+y*16+ty*8,name);
            }
        }
    }else if(prompt){
        UiPrompt buttons[UI_PROMPT_LIMIT];
        u16 total=editor_prompts(&editor,buttons),focus=prompt&255;
        for(u16 i=0;i<total;i++)if(buttons[i].key==focus){
            sprites.prompt_pending=buttons[i].label+1;
            count=ui_prompt_sprites(sat,buttons+i,ED_PROMPT,0);
            break;
        }
    }
    sprite_focus=editor.focus;sprite_button=editor.button;
    if(count)sat[(count-1)*4+1]&=0xff00;sprites.count=count;
}
static void editor_sprites_publish(u16 early) {
    u16 pending=sprites.prompt_pending;
    if(pending&&pending!=sprites.prompt_pattern){
        u16 line=W(0xc00008)>>8;
        /* A late map commit can leave too little blanking time for the
           inverted label. Keep the cursor active and publish next refresh. */
        if(!early&&(line<224||line>244)){
            ui_pointer_show_link(editor_input.x,editor_input.y,editor_input.connected,0);
            return;
        }
        u16 start=editor_prompt_offsets[pending-1],end=editor_prompt_offsets[pending];
        /* These short strips fit before the footer fetch. CPU writes avoid
           the SVP cartridge's one-word DMA latency and the guard read. */
        editor_vram_address(ED_PROMPT*32);
        for(u16 at=start;at<end;at++)DATA=editor_prompt_words[at];
        sprites.prompt_pattern=pending;
    }
    if(sprites.corner_dirty){editor_vram_address(ED_CORNER*32);for(u16 i=0;i<16;i++)DATA=sprites.corner[i];sprites.corner_dirty=0;}
    if(sprites.count){editor_vram_address(0xf008);for(u16 i=0;i<sprites.count*4;i++)DATA=sprites.sat[i];}
    ui_pointer_show_link(editor_input.x,editor_input.y,editor_input.connected,sprites.count?1:0);
}
static void editor_sprites(void){editor_sprites_publish(0);}
#ifdef H40_OPTIONS
static void editor_fade_poll(void){
    MouseSample mouse;
    mouse_poll(&mouse);
    sampler.previous=pad_read();
    ui_input_update(&editor_input,sampler.previous,&mouse);
    if(editor_input.x<20)editor_input.x=20;
    if(editor_input.x>290)editor_input.x=290;
    if(editor_input.y<20)editor_input.y=20;
    if(editor_input.y>194)editor_input.y=194;
    editor_input.pressed=editor_input.clicked=editor_input.released=0;
    editor_input.double_click=editor_input.click_valid=0;
    W(0xff0130)=editor_input.x;W(0xff0132)=editor_input.y;
    W(0xff0134)=editor_input.connected;W(0xff0136)=editor_input.buttons;
}
static void editor_fade_draw(u16 only){
    ui_pointer_show_link(editor_input.x,editor_input.y,editor_input.connected,!only&&sprites.count);
}
static void editor_fade(u16 direction){
    u16 options=standalone_dialog();
    MenuFade fade={menu_state.background_service,editor_fade_poll,editor_fade_draw,0,0,
                   options?51:19,options?50:18,0x8144,0,0,options?UI_OPTIONS_BLUE:0};
    menu_fade_run(&fade,direction,MENU_FADE_NORMAL);
    sampler.held=sampler.repeat=sampler.head=sampler.count=0;
    menu_state.cursor_x=editor_input.x;menu_state.cursor_y=editor_input.y;
    menu_state.fade_pending=direction==MENU_FADE_OUT;
    W(0xff0142)=menu_state.fade_pending;
}
#endif
static void blank(void) {
    /* PAL's 8-bit counter reaches 224 twice per refresh. Status separates
       the real active interval; with display disabled use the active-line gate. */
    if(video_visible){while(CTRL&8){}}
    else {while((W(0xc00008)>>8)!=176){}}
    while((W(0xc00008)>>8)!=224){}refresh_epoch++;
}
void editor_vram_address(u16 at){L(0xc00004)=0x40000000UL|((u32)(at&0x3fff)<<16)|(at>>14);}
void editor_vram_word(u16 value){DATA=value;}
u16 editor_vram_read(u16 at){L(0xc00004)=((u32)(at&0x3fff)<<16)|(at>>14);return DATA;}
void editor_vram_read_words(u16 at,u16 *words,u16 count) {
    L(0xc00004)=((u32)(at&0x3fff)<<16)|(at>>14);
    for(u16 i=0;i<count;i++)words[i]=DATA;
}
static void dma_words(const volatile u16 *words,u16 at,u16 count) {
    u32 source=(u32)words;u16 guard=0,cartridge=source<0x400000UL;
    /* SVP cartridge ROM and DRAM return the source one word late.
       Preserve the preceding destination word and transfer one extra word. */
    if(cartridge){at-=2;count++;guard=editor_vram_read(at);}
    source>>=1;
    CTRL=0x9300|(count&255);CTRL=0x9400|(count>>8);
    CTRL=0x9500|(source&255);CTRL=0x9600|((source>>8)&255);CTRL=0x9700|((source>>16)&127);
    L(0xc00004)=0x40000080UL|((u32)(at&0x3fff)<<16)|(at>>14);
    while(CTRL&2){}while(!(CTRL&0x200)){}
    if(cartridge){editor_vram_address(at);DATA=guard;while(!(CTRL&0x200)){}}
}
static void commit_start(void) {
    if(video_visible) {
        render_commits++;
        MARK(0x7a);
        /* Arm during active display: PAL also reports line 224 near the end of VBlank. */
        if(CTRL&8){render_saw_blank=1;while(CTRL&8){}}
        editor_render_service();
        while((W(0xc00008)>>8)!=224){}
        render_saw_blank=render_cursor_published=1;
    }
    MARK(0x72);CTRL=video_visible?0x8154:0x8114;
}
void editor_menu_commit(u16 first,u16 count) {
    while((W(0xc00008)>>8)!=224){}
    MARK(0x76);CTRL=0x8154;
    dma_words(editor_shadow()+first,0xc000+first*2,count);
    CTRL=0x8144;MARK(0x77);
}
static void commit_end(void) {
    CTRL=video_visible?0x8144:0x8104;
    if(video_visible)editor_sprites();
#ifdef H40_OPTIONS
    else if(standalone_dialog()&&menu_state.background_service)menu_state.background_service();
#endif
    MARK(0x73);
}
void editor_commit_frame(const volatile u16 *shadow,const EditorVramRun *runs,u16 count,const u16 *slots,const u16 words[][16],u16 uploads) {
    typedef struct {const volatile u16 *source;u16 at,words,cost;} Transfer;
    Transfer plan[98];u16 transfers=0;
    /* Coalesce source slots before entering VBlank. Searching the upload list
       inside the blank consumed up to fifteen scanlines in a cold dialog. */
    for(u16 i=0;i<uploads;) {
        u16 end=i+1;while(end<uploads&&slots[end]==slots[end-1]+1)end++;
        Transfer *t=plan+transfers++;t->source=words[i];t->at=(EDITOR_ART_COUNT+128+slots[i])*32;t->words=(end-i)*16;t->cost=t->words*2+160;i=end;
    }
    for(u16 i=0;i<count;i++) {
        u16 off=runs[i].offset,plane=off>=EDITOR_PLANE_WORDS;if(plane)off-=EDITOR_PLANE_WORDS;
        Transfer *t=plan+transfers++;t->source=shadow+runs[i].offset;t->at=(plane?0xe000:0xc000)+off*2;t->words=runs[i].count;t->cost=t->words*2+320;
    }
    u16 budget=0;commit_start();
    for(u16 i=0;i<transfers;i++) {
        Transfer *t=plan+i;
        if(video_visible&&budget+t->cost>6500){commit_end();commit_start();budget=0;}
        dma_words(t->source,t->at,t->words);budget+=t->cost;
    }
    commit_end();
}
static u16 save_write(u16 at,u8 value){return save_available&&cartridge_save_write(at,value);}
void editor_video_enter(void) {
    editor_render_reset();
    video_visible=0;
#ifdef H40_OPTIONS
    if(!standalone_dialog())
#endif
        blank();
    CTRL=0x8104;CTRL=0x8004;CTRL=VIDEO_MODE_H40;
    CTRL=0x8230;CTRL=0x8334;CTRL=0x8407;CTRL=0x8578;CTRL=0x8700;
    CTRL=0x8a00;CTRL=0x8b00;CTRL=0x8d3d;CTRL=0x8f02;CTRL=0x9001;CTRL=0x9100;CTRL=0x9200;
#ifdef H40_OPTIONS
    u16 options=standalone_dialog();
    /* The outgoing menu has drained the SSP. Before the editor builds
       its maps this bank can hold the exact resident patterns. */
    u32 art=options?0:transition_art_begin(editor_patterns_packed,EDITOR_ART_COUNT*16);
#endif
    L(0xc00004)=0x40000010;for(u16 i=0;i<40;i++)DATA=0;
#ifdef H40_OPTIONS
    if(standalone_dialog()){
        for(u16 plane=0;plane<2;plane++){
            editor_vram_address(plane?0xe000:0xc000);
            for(u16 i=0;i<2048;i++)DATA=0;
        }
        editor_vram_address(0xf400);DATA=0;DATA=0;
    }else
#endif
    {editor_vram_address(0xc000);for(u16 i=0;i<8192;i++)DATA=0;}
#ifdef H40_OPTIONS
    if(options){
        /* Options has no map art, but both empty planes fetch tile zero. */
        editor_vram_address(0);for(u16 i=0;i<16;i++)DATA=0;
    }else{
        transition_art_finish(art);
        CTRL=0x8114;
        const volatile u16 *source=editor_shadow();
        for(u16 word=0;word<EDITOR_ART_COUNT*16;){
            u16 count=EDITOR_ART_COUNT*16-word;
            if(count>2048)count=2048;
            dma_words(source+word,word*2,count);
            word+=count;
            if(menu_state.background_service)menu_state.background_service();
        }
        CTRL=0x8104;
    }
#else
    editor_vram_address(0);for(u16 i=0;i<EDITOR_ART_COUNT*16;i++)DATA=editor_patterns[i];
#endif
    editor_vram_address(EDITOR_ART_COUNT*32);for(u16 i=0;i<EDITOR_STATIC_COUNT*16;i++)DATA=editor_ui_patterns[i];
    L(0xc00004)=0xc0000000UL;for(u16 i=0;i<64;i++)DATA=editor_palette[i];
#ifdef H40_OPTIONS
    ui_pointer_load(1507,0xf000,options?3:1);
    if(editor.options_version){
        /* EGA's #5555FF, #AA0000 and #0000AA on the Mega Drive RGB lattice. */
        /* The VDP displays its backdrop even while the planes are disabled.
           Leave it black until the incoming fade publishes its first shade. */
        L(0xc00004)=0xc0000000UL;DATA=menu_state.fade_pending?0:UI_OPTIONS_BLUE;
        for(u16 bank=1;bank<=3;bank++){
            L(0xc00004)=0xc0000000UL|((u32)(bank*32+8)<<16);
            DATA=0x000a;
            L(0xc00004)=0xc0000000UL|((u32)(bank*32+12)<<16);
            DATA=bank==1?0:editor_palette[3*16+7];
            DATA=bank==2?0:editor_palette[3*16+7];
            L(0xc00004)=0xc0000000UL|((u32)(bank*32+22)<<16);
            DATA=bank==1?0:0x0eee;DATA=bank==1?0x0eee:0;
            DATA=bank==2?0x0eee:0;DATA=0;DATA=bank==2?0:0x0eee;
        }
    }
#else
    ui_pointer_load_shared(1507,0xf000,3);
#endif
    sprite_focus=sprite_button=sprites.brush_page=65535;sprite_ink=sprite_dialog=0;sprites.count=sprites.corner_dirty=sprites.valid=sprites.prompt_pattern=sprites.prompt_pending=0;
    editor_vram_address(ED_LINE*32);
    for(u16 kind=0;kind<3;kind++)for(u16 y=0;y<8;y++)for(u16 half=0;half<2;half++) {
        u16 word=0;for(u16 x=0;x<4;x++){u16 col=x+half*4;word=(word<<4)|((kind==0?y==0:kind==1?col==0:y==0||col==0)?15:0);}DATA=word;
    }
}
void editor_video_leave(void){blank();CTRL=0x8104;video_visible=0;ui_pointer_show(0,0,0);CTRL=VIDEO_MODE_H32;}
static void poll_inputs(void) {
    if(sampler.epoch==refresh_epoch)return;sampler.epoch=refresh_epoch;editor_frames++;
        u16 pad=pad_read(),pressed=pad&~sampler.previous;sampler.previous=pad;
        pressed=editor_direction_repeat(pad,pressed,sampler.rate,&sampler.held,&sampler.repeat,editor.dialog==ED_NAME);
        MouseSample mouse;mouse_poll(&mouse);ui_input_update(&editor_input,pad,&mouse);
        if(editor_input.x<20)editor_input.x=20;if(editor_input.x>290)editor_input.x=290;
        if(editor_input.y<20)editor_input.y=20;if(editor_input.y>194)editor_input.y=194;
#ifdef H40_OPTIONS
    if(standalone_dialog()){
        W(0xff0130)=editor_input.x;W(0xff0132)=editor_input.y;
        W(0xff0134)=editor_input.connected;W(0xff0136)=editor_input.buttons;
    }
#endif
    
    if(pressed||editor_input.clicked) {
        u16 at=(sampler.head+sampler.count)&15;
        if(sampler.count==16)at=(at+15)&15;else sampler.count++;
        InputEvent *event=input_events()+at;
        event->pad=pressed;event->x=editor_input.x;event->y=editor_input.y;
        event->clicked=editor_input.clicked;event->buttons=editor_input.buttons;
        if(rendering)editor_buffered_events++;
    }
}
void editor_render_service(void) {
    if(!video_visible)return;
    u16 line=W(0xc00008)>>8;
    if(CTRL&8){
        if(!render_cursor_published&&line>=224&&line<248){
            editor_sprites();
            render_cursor_published=1;
        }
        render_saw_blank=1;
    }
    else if(render_saw_blank||line<render_last_line){
        render_saw_blank=render_cursor_published=0;
        refresh_epoch++;poll_inputs();
    }
    render_last_line=line;
}
static u8 empty_save(u16 at) { (void)at; return 0xff; }
static void editor_save_init(void) {
#ifdef H40_OPTIONS
    u16 was_unavailable=editor_store.read==empty_save;
#endif
    editor_store.read=cartridge_save_read;editor_store.write=save_write;
    save_available=cartridge_save_probe();
    if(save_available)save_available=save_migrate(&editor_store);
    /* No reader may interpret an interrupted migration as a compact save. */
    if(!save_available)editor_store.read=empty_save;
#ifdef H40_OPTIONS
    if(save_available&&was_unavailable)save_directory_begin(&editor_store,&options_scan);
#endif
}
void editor_save_refresh(void) {
    editor_save_init();save_scan(&editor_store);
}
static void editor_input_begin(void) {
    ui_input_reset(&editor_input,320,224);mouse_init();
    sampler.previous=pad_read();sampler.held=sampler.repeat=sampler.head=sampler.count=0;
    sampler.rate=(W(0xa10000)&0x40)?50:60;sampler.epoch=refresh_epoch;editor_buffered_events=0;
    editor_active=1;editor_frames=0;
}
#ifdef H40_OPTIONS
void editor_directory_begin(void) {
    if(!editor_store.read)editor_save_init();
    if(options_scan.record)save_directory_resume(&editor_store,&options_scan);
    else save_directory_begin(&editor_store,&options_scan);
}
void editor_directory_prefetch(void) {
    /* One directory step reads at most 384 payload bytes. Use the earlier
       part of active display so more of the directory is ready on entry. */
    if(options_scan.record<SAVE_RECORDS&&!(CTRL&8)&&(W(0xc00008)>>8)<145)
        save_directory_step(&editor_store,&options_scan);
}
#include "h40_track_preview.h"
static u16 editor_copy_matches_stock(u16);
static SaveScoreTrack editor_score_key(u16 id) {
    typedef char stock_score_count_matches[(MENU_TRACK_COUNT==SAVE_SCORE_STOCK_TRACKS)?1:-1];
    if(id<MENU_TRACK_COUNT)return (SaveScoreTrack){id,0,0};
    if(id<PREVIEW_TRACK_COUNT){
        const SaveSlot *slot=editor_store.slots+(id-MENU_TRACK_COUNT);
        if(slot->state==SAVE_TRACK)
            return (SaveScoreTrack){id,slot->revision_hi,slot->revision_lo};
    }
    return (SaveScoreTrack){SAVE_SCORE_TRACKS,0,0};
}
u16 editor_preview_best(u16 id,SaveScore *out) {
    SaveScore rows[SAVE_SCORE_COUNT];
    SaveScoreTrack key=editor_score_key(id);
    save_scores_read(&editor_store,&key,rows);
    *out=rows[0];
    return out->ticks;
}
static void editor_preview_name(char out[9],const char *name) {
    u16 i=0;
    while(i<8&&name[i]){out[i]=name[i];i++;}
    while(i&&out[i-1]==' ')i--;
    out[i]=0;
}
u16 editor_preview_directory(PreviewTrackEntry *entries,u16 *selected,void (*service)(void)) {
    if(!editor_store.read)editor_save_init();
    save_directory_resume(&editor_store,&options_scan);
    while(options_scan.record<SAVE_RECORDS){
        save_directory_step(&editor_store,&options_scan);
        service();
    }
    u16 count=0;
    *selected=menu_track_index;
    if(editor_custom_active){
        *selected=PREVIEW_DRAFT;
        if(!editor.dirty&&editor.saved_slot>=0&&editor.saved_slot<SAVE_SLOTS&&
           editor_store.slots[editor.saved_slot].state==SAVE_TRACK)
            *selected=MENU_TRACK_COUNT+editor.saved_slot;
        else if(editor_copy_matches_stock(menu_track_index))*selected=menu_track_index;
    }
    for(u16 id=0;id<PREVIEW_TRACK_COUNT;id++){
        const char *name;
        if(id<MENU_TRACK_COUNT)name=menu_track_name(id);
        else{
            const SaveSlot *slot=&editor_store.slots[id-MENU_TRACK_COUNT];
            if(slot->state!=SAVE_TRACK)continue;
            name=slot->name;
        }
        entries[count].id=id;editor_preview_name(entries[count++].name,name);
    }
    return count;
}
const u8 *editor_preview_track(u16 id,void (*service)(void)) {
    if(id<MENU_TRACK_COUNT)return editor_stock_tracks[id];
    if(id==PREVIEW_DRAFT)return editor.track;
    u16 slot=id-MENU_TRACK_COUNT;
    if(slot>=SAVE_SLOTS||editor_store.slots[slot].state!=SAVE_TRACK)return 0;
    static const u16 buffer=0x5d00;
    volatile u16 *ram=(volatile u16*)0x300000UL;
    const volatile u8 *source=cartridge_save_bytes(editor_store.slots[slot].physical*SAVE_RECORD_BYTES+64);
    for(u16 i=0;i<SAVE_TRACK_BYTES;i+=2){
        const u16 hi=*source;
        ram[buffer+i/2]=(hi<<8)|source[2];
        source+=4;
        if(!(i&63))service();
    }
    return (const u8 *)(ram+buffer);
}
u16 editor_preview_select(u16 id) {
    if(id==PREVIEW_DRAFT)return editor_custom_active;
    if(id<MENU_TRACK_COUNT){editor_custom_active=0;menu_track_index=id;return 1;}
    u16 slot=id-MENU_TRACK_COUNT;
    if(slot>=SAVE_SLOTS||editor_store.slots[slot].state!=SAVE_TRACK)return 0;
    const u8 *raw=(const u8*)0x30ba00UL;
    editor_begin(&editor,&editor_store,raw,editor_store.slots[slot].name);
    editor.saved_slot=editor.entry_slot=slot;
    editor_custom_stock=menu_track_index;editor_custom_active=1;
    return 1;
}
static void options_progress(void) {
    u16 urgent=editor.options_open_manage;
    while(options_scan.record<SAVE_RECORDS&&(urgent||(W(0xc00008)>>8)<143)){
        save_directory_step(editor.store,&options_scan);
        editor_render_service();
    }
    if(options_scan.record==SAVE_RECORDS&&editor_options_prepare(&editor,urgent)&&urgent){
        editor.options_open_manage=0;
        editor.dialog=ED_MANAGE;
        editor.choice=editor.saved_slot>=0?editor.saved_slot:0;
        editor.redraw=1;
    }
}
#endif
static u16 editor_interact(void) {
    while(editor.active) {
        if(video_visible) {
            while(CTRL&8){}refresh_epoch++;poll_inputs();
        }
        render_saw_blank=render_cursor_published=0;
        render_last_line=W(0xc00008)>>8;
        while(sampler.count&&editor.active) {
            InputEvent event=input_events()[sampler.head];sampler.head=(sampler.head+1)&15;sampler.count--;
            if(event.pad)editor_event(&editor,event.pad);
            if(editor.active&&(event.clicked||event.buttons))editor_mouse(&editor,event.x,event.y,event.clicked,event.buttons);
        }
        if(editor_input.connected&&editor.active)editor_mouse(&editor,editor_input.x,editor_input.y,0,editor_input.buttons);
        if(!editor.active)break;
        /* Prompt-only changes can reach the sprite table well before the
           footer is fetched. Leave map changes on the normal VBlank path. */
        u16 previous_prompt=sprites.keys[10];
        editor_sprites_prepare();
        if(video_visible&&!editor.redraw&&
           previous_prompt!=sprites.keys[10]&&!(CTRL&8)&&(W(0xc00008)>>8)<96)
            editor_sprites_publish(1);
        render_commits=0;
#ifdef H40_OPTIONS
        if(video_visible&&editor.options_version&&editor.dialog==ED_OPTIONS&&
           (!editor.redraw||editor.options_open_manage)){
            options_progress();
            if(editor_error)return 0;
        }
#endif
        if(editor.redraw&&!render_commits) {
            rendering=1;MARK(0x70);editor_render(&editor);MARK(0x71);rendering=0;
            if(editor_error)return 0;
            sprite_dialog=editor.dialog;
            if(!video_visible){
#ifdef H40_OPTIONS
                if(menu_state.fade_pending){
                    blank();editor_sprites();editor_fade(MENU_FADE_IN);
                }else
#endif
                {blank();CTRL=0x8144;}
                video_visible=1;
            }
            else if(!render_commits){while((W(0xc00008)>>8)!=224){}editor_sprites();}
        }else if(!render_commits){
            while((W(0xc00008)>>8)!=224){}
            editor_sprites();
        }
#ifdef H40_OPTIONS
        if(editor.options_version){
            W(0xff0102)=1;W(0xff0110)=editor.choice;W(0xff0142)=0;if(!editor.redraw)W(0xff0148)=editor.dialog;
        }
#endif
    }
    return 1;
}
#ifdef H40_OPTIONS
static u16 editor_copy_matches_stock(u16 stock) {
    if(editor.dirty||editor.saved_slot>=0||stock>=MENU_TRACK_COUNT)return 0;
    const u8 *original=editor_stock_tracks[stock];
    for(u16 i=0;i<SAVE_TRACK_BYTES;i++)if(editor.track[i]!=original[i])return 0;
    return 1;
}
u16 editor_race_track_source(void) {
    if(!editor_custom_active||editor_copy_matches_stock(menu_track_index))return RACE_TRACK_STOCK;
    if(!editor.dirty&&editor.saved_slot>=0&&editor.saved_slot<SAVE_SLOTS)return RACE_TRACK_SAVED;
    return RACE_TRACK_UNSAVED;
}
void results_score_load(ResultsScores *scores) {
    scores->track=editor_score_key(menu_track_index);
    scores->track_name=menu_track_name(menu_track_index);
    editor_save_init();
    /* The editor can supply race geometry for an unchanged ROM course. */
    if(editor_race_track_source()!=RACE_TRACK_STOCK){
        scores->track=editor_score_key(PREVIEW_DRAFT);scores->track_name=editor.name;
        if(!editor.dirty&&editor.saved_slot>=0&&editor.saved_slot<SAVE_SLOTS){
            SaveDirectoryScan scan;
            save_directory_begin(&editor_store,&scan);
            while(scan.record<SAVE_RECORDS){
                save_directory_step(&editor_store,&scan);
                if(menu_state.background_service)menu_state.background_service();
            }
            scores->track=editor_score_key(MENU_TRACK_COUNT+editor.saved_slot);
        }
    }
    save_scores_read(&editor_store,&scores->track,scores->rows);
}
u16 results_score_save(ResultsScores *scores) {
    SaveScore score={.ticks=menu_state.player_finish,.car=menu_state.player_car,
        .manual=menu_state.player_manual,.opponent=menu_state.opponent,
        .opponent_car=menu_state.opponent_car,.won=menu_state.result_view==1};
    for(u16 i=0;i<9;i++)score.name[i]=scores->name[i];
    if(!save_score_submit(&editor_store,&scores->track,&score))return 0;
    save_scores_read(&editor_store,&scores->track,scores->rows);
    return 1;
}
u16 editor_options_run(const char *version,s16 *x,s16 *y,u16 *mouse_state,u16 resume) {
    editor.options_version=version;
    editor.store=&editor_store;
    editor.dialog=resume==SAVED_REPLAY_ERROR?ED_MESSAGE:ED_OPTIONS;
    editor.choice=resume?OPTION_REPLAY:OPTION_TRACKS;
    editor.message_title="Could not open saved replay";editor.message=0;
    editor.active=editor.redraw=1;editor.accepted=editor.pending=editor.mouse_seen=editor.prompt_hover=0;
    editor_video_enter();
    if(menu_state.background_service)menu_state.background_service();
    editor.options_open_manage=0;
    editor_save_init();
    if(resume)editor_directory_begin();
    else save_directory_resume(&editor_store,&options_scan);
    editor_input_begin();
    editor_input.x=*x;editor_input.y=*y;
    editor_input.connected=(*mouse_state&RESULTS_REPLAY_MOUSE_CONNECTED)!=0;
    editor_input.buttons=*mouse_state&15;
    if(!editor_interact())editor.accepted=0;
    if(video_visible&&!editor.accepted)editor_fade(MENU_FADE_OUT);
    *x=editor_input.x;*y=editor_input.y;
    *mouse_state=editor_input.connected?(RESULTS_REPLAY_MOUSE_CONNECTED|editor_input.buttons):0;
    editor.active=editor_active=0;editor_video_leave();
    editor.options_version=0;editor.dialog=ED_NONE;
    return editor.accepted;
}
#endif
void editor_run(u16 stock) {
    __asm__ volatile("move.w #0x2700,%%sr":::"memory","cc");
    editor_video_enter();
#ifdef H40_OPTIONS
    editor_save_init();editor_directory_begin();
    while(options_scan.record<SAVE_RECORDS){
        save_directory_step(&editor_store,&options_scan);
        if(menu_state.background_service)menu_state.background_service();
    }
#else
    editor_save_refresh();
#endif
    if(editor_custom_active) {
        s16 saved_slot=editor.saved_slot;
        u16 dirty=editor.dirty;
        editor_begin(&editor,&editor_store,editor.track,editor.name);
        editor.saved_slot=editor.entry_slot=saved_slot;
        editor.dirty=dirty;
    } else editor_begin(&editor,&editor_store,editor_stock_tracks[stock<7?stock:0],menu_track_name(stock<7?stock:0));
    editor_input_begin();
#ifdef H40_OPTIONS
    if(menu_state.fade_pending){editor_input.x=menu_state.cursor_x;editor_input.y=menu_state.cursor_y;}
#endif
    for(;;) {
      if(!editor_interact())break;
      if(editor.accepted==ED_EXIT_UNSAVED){editor_custom_stock=stock;editor_custom_active=1;break;}
      /* Validate before allowing the edited map into a racing initializer. */
      u16 result=editor_track_validate();
      if(!result){editor_custom_stock=stock;editor_custom_active=1;break;}
      static const char *const errors[]={"","No start/finish piece","Invalid track data","More than one start/finish","Track pieces do not connect","Track piece faces wrong way","Too many route pieces","Track has no closed path","Too many alternate paths","Start/finish needs a runway","Jump is too long","Terrain edges do not match"};
      static const char *const titles[]={"","Missing start/finish","Invalid track data","Multiple starts","Disconnected track","Wrong piece direction","Route too large","No closed route","Too many routes","Missing runway","Jump too long","Terrain mismatch"};
      editor.message_title=result<12?titles[result]:"Track validation failed";
      editor.message=result<12?errors[result]:0;
      editor_render_reset();
      editor.dialog=ED_MESSAGE;editor.active=editor.redraw=1;
    }
#ifdef H40_OPTIONS
    if(video_visible)editor_fade(MENU_FADE_OUT);
#endif
    editor_active=0;editor_video_leave();
}
