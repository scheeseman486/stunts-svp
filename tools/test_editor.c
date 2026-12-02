#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include "editor.h"
#include "editor_assets.h"
#include "editor_renderer.h"
#include "pad.h"
#include "mouse.h"
#include "editor_original_rules.h"
extern u16 editor_reference_mode,editor_cache_reclaims;
static u8 ram[32768],vram[65536];static unsigned address,cases;
static unsigned last_incremental_baked_misses;
static u16 visible[640];static unsigned batch_patterns,batch_cells,in_batch;
static unsigned dynamic_slot(u16 name){unsigned n=name&2047;return n>=EDITOR_ART_COUNT+128&&n<EDITOR_ART_COUNT+128+640?n-EDITOR_ART_COUNT-128:640;}
static u8 read_byte(u16 n){return ram[n];}
static u16 write_byte(u16 n,u8 v){assert(n<32768);ram[n]=v;return 1;}
void editor_vram_address(u16 n){address=n;}
void editor_vram_word(u16 n){
    assert(address+1<65536);
    if(address>=(EDITOR_ART_COUNT+128)*32&&address<(EDITOR_ART_COUNT+128+640)*32) {
        assert(!visible[address/32-EDITOR_ART_COUNT-128]);
        if(!(address&31)&&in_batch)assert(++batch_patterns<=64);
    }
    if(address>=0xc000&&address<0xce00&&((address-0xc000)%128)<80) {
        unsigned old=dynamic_slot((vram[address]<<8)|vram[address+1]),next=dynamic_slot(n);
        if(old<640){assert(visible[old]);visible[old]--;}if(next<640)visible[next]++;
        if(in_batch)batch_cells++;
    }
    vram[address++]=n>>8;vram[address++]=n;
}
u16 editor_vram_read(u16 at){assert(at+1<65536);return (vram[at]<<8)|vram[at+1];}
void editor_vram_read_words(u16 at,u16 *words,u16 count){for(unsigned i=0;i<count;i++)words[i]=editor_vram_read(at+i*2);}
static u16 cartridge_shadow[EDITOR_PLANE_WORDS*2],cartridge_map[7200];
static u16 cartridge_native[44032],cartridge_dialog[4480];
static u16 cartridge_background[2432] __attribute__((aligned(4)));
static u16 cartridge_help[EDITOR_HELP_PLAN_WORDS];
volatile u16 *editor_shadow(void){return cartridge_shadow;}
volatile u16 *editor_map_cache(void){return cartridge_map;}
volatile u16 *editor_native_cache(void){return cartridge_native;}
volatile u16 *editor_dialog_cache(void){return cartridge_dialog;}
volatile u16 *editor_background_cache(void){return cartridge_background;}
volatile u16 *editor_help_plan(void){return cartridge_help;}
void editor_commit_frame(const volatile u16 *shadow,const EditorVramRun *runs,u16 count,const u16 *slots,const u16 words[][16],u16 uploads) {
    assert(!in_batch&&uploads<=64&&count<=2);in_batch=1;batch_patterns=batch_cells=0;
    for(unsigned i=0;i<uploads;i++){editor_vram_address((EDITOR_ART_COUNT+128+slots[i])*32);for(unsigned j=0;j<16;j++)editor_vram_word(words[i][j]);}
    for(unsigned i=0;i<count;i++) {
        unsigned off=runs[i].offset,plane=off>=EDITOR_PLANE_WORDS,n=off%EDITOR_PLANE_WORDS;
        editor_vram_address((plane?0xe000:0xc000)+n*2);
        for(unsigned j=0;j<runs[i].count;j++)editor_vram_word(shadow[off+j]);
    }
    in_batch=0;
}
#define editor_pattern_refs (editor_refs())
static Editor e;static SaveStore s={read_byte,write_byte,{{0}}};
static u8 incremental_vram[65536];static EditorWorkspace incremental_workspace;
static u8 incremental_refs[EDITOR_REF_BYTES];static u16 incremental_shadow[EDITOR_PLANE_WORDS*2],incremental_native[44032],incremental_dialog[4480],incremental_background[2432];
static u16 incremental_help[EDITOR_HELP_PLAN_WORDS];
static void rebuild_visible(void) {
    memset(visible,0,sizeof(visible));
    for(unsigned y=0;y<28;y++)for(unsigned x=0;x<40;x++){unsigned n=dynamic_slot(editor_vram_read(0xc000+(y*64+x)*2));if(n<640)visible[n]++;}
}
static void verify_refs(void) {
    for(unsigned i=0;i<640;i++) {
        unsigned count=editor_pattern_refs[i];
        if(count!=visible[i])fprintf(stderr,"Reference mismatch case=%u dialog=%u focus=%u slot=%u refs=%u visible=%u\n",cases,e.dialog,e.focus,i,count,visible[i]);
        assert(count==visible[i]);
    }
}
static u16 colour(const u8 *memory,unsigned x,unsigned y) {
    u16 result=0;
    for(unsigned plane=0;plane<2;plane++) {
        unsigned table=plane?0xc000:0xe000,at=table+((y/8)*64+x/8)*2;
        unsigned name=memory[at]*256+memory[at+1],pattern=name&2047;
        unsigned px=(x&7)^((name&0x0800)?7:0),py=(y&7)^((name&0x1000)?7:0);
        unsigned byte=memory[pattern*32+py*4+px/2];
        unsigned ink=(px&1)?byte&15:byte>>4;
        if(ink)result=editor_palette[((name>>13)&3)*16+ink];
    }return result;
}
static void incremental_check(void) {
    u16 baked_before=editor_baked_misses;
    editor_render(&e);if(editor_error||editor_pool_used>640||editor_cache_reclaims)fprintf(stderr,"Render failure case=%u error=%u pool=%u reclaims=%u focus=%u page=%u px=%u py=%u dialog=%u\n",cases,editor_error,editor_pool_used,editor_cache_reclaims,e.focus,e.page,e.px,e.py,e.dialog);assert(!editor_error&&editor_pool_used<=640&&!editor_cache_reclaims);verify_refs();
    last_incremental_baked_misses=(u16)(editor_baked_misses-baked_before);
    memcpy(incremental_vram,vram,sizeof(vram));incremental_workspace=editor_workspace;memcpy(incremental_shadow,cartridge_shadow,sizeof(cartridge_shadow));memcpy(incremental_native,cartridge_native,sizeof(cartridge_native));memcpy(incremental_dialog,cartridge_dialog,sizeof(cartridge_dialog));memcpy(incremental_background,cartridge_background,sizeof(cartridge_background));memcpy(incremental_refs,editor_pattern_refs,EDITOR_REF_BYTES);
    memcpy(incremental_help,cartridge_help,sizeof(cartridge_help));
    u16 pool=editor_pool_used;editor_render_reset();editor_reference_mode=1;editor_render(&e);editor_reference_mode=0;assert(!editor_error);verify_refs();
    for(unsigned y=0;y<224;y++)for(unsigned x=0;x<320;x++)if(colour(vram,x,y)!=colour(incremental_vram,x,y)){fprintf(stderr,"Incremental mismatch case=%u at %u,%u dialog=%u focus=%u button=%u page=%u py=%u view=%u,%u cursor=%u,%u selected=%u terrain=%u\n",cases,x,y,e.dialog,e.focus,e.button,e.page,e.py,e.vx,e.vy,e.column,e.row,e.selected,e.terrain);abort();}
    memcpy(vram,incremental_vram,sizeof(vram));rebuild_visible();editor_workspace=incremental_workspace;memcpy(cartridge_shadow,incremental_shadow,sizeof(cartridge_shadow));memcpy(cartridge_native,incremental_native,sizeof(cartridge_native));memcpy(cartridge_dialog,incremental_dialog,sizeof(cartridge_dialog));memcpy(cartridge_background,incremental_background,sizeof(cartridge_background));memcpy(editor_pattern_refs,incremental_refs,EDITOR_REF_BYTES);editor_pool_used=pool;cases++;
    memcpy(cartridge_help,incremental_help,sizeof(cartridge_help));
}
static void frame(const char *folder,const char *name) {
    memset(vram,0,sizeof(vram));memset(visible,0,sizeof(visible));editor_vram_address(0);for(unsigned i=0;i<EDITOR_ART_COUNT*16;i++)editor_vram_word(editor_patterns[i]);
    editor_vram_address(EDITOR_ART_COUNT*32);for(unsigned i=0;i<EDITOR_STATIC_COUNT*16;i++)editor_vram_word(editor_ui_patterns[i]);
    editor_render_reset();editor_render(&e);if(editor_error||editor_pool_used>640||editor_cache_reclaims)fprintf(stderr,"Render failure case=%u error=%u pool=%u reclaims=%u focus=%u page=%u px=%u py=%u dialog=%u\n",cases,editor_error,editor_pool_used,editor_cache_reclaims,e.focus,e.page,e.px,e.py,e.dialog);assert(!editor_error&&editor_pool_used<=640&&!editor_cache_reclaims);verify_refs();cases++;
    if(folder){char path[1024];snprintf(path,sizeof(path),"%s/%s.vram",folder,name);FILE *f=fopen(path,"wb");assert(f);assert(fwrite(vram,1,65536,f)==65536);fclose(f);}
}
static void terrain_dialog_pixels(void) {
    const char *const labels[]={"Terrain 1","Terrain 2","Terrain 3","Terrain 4","Terrain 5"};
    assert(sizeof(editor_terrain_preset_labels)/sizeof(editor_terrain_preset_labels[0])==ED_TERRAIN_COUNT);
    const u16 black=editor_palette[48],white=editor_palette[63];
    for(u16 choice=0;choice<ED_TERRAIN_COUNT;choice++){
        e.dialog=ED_TERRAIN;e.choice=choice;frame(NULL,"terrain-preset");
        for(u16 row=0;row<ED_TERRAIN_COUNT;row++){
            assert(!strcmp(labels[row],editor_terrain_preset_labels[row]));
            u16 paper=row==choice?white:black,ink=row==choice?black:white;
            u16 expected[8][144],left=4,y=ED_HORIZON_FIRST_Y+row*UI_OPTIONS_ROW;
            for(u16 py=0;py<8;py++)for(u16 x=0;x<144;x++)expected[py][x]=paper;
            for(const char *label=labels[row];*label;label++){
                const u8 *glyph=editor_glyph(0,(u8)*label);
                for(u16 py=0;py<8;py++)for(u16 x=0;x<8;x++)
                    if(glyph[py]&(0x80>>x))expected[py][left+x]=ink;
                left+=editor_advances[0][(u8)*label];
            }
            for(u16 py=0;py<8;py++)for(u16 x=0;x<144;x++)assert(colour(vram,88+x,y+py)==expected[py][x]);
        }
        for(u16 y=ED_HORIZON_FIRST_Y-1+ED_TERRAIN_COUNT*UI_OPTIONS_ROW;y<ED_HORIZON_FOOTER_Y;y++)
            for(u16 x=88;x<232;x++)assert(colour(vram,x,y)==black);
    }
}
static void selection_check(unsigned id,unsigned terrain) {
    editor_begin(&e,&s,editor_stock_tracks[3],"DEFAULT");
    memset(e.track,0,1802);
    for(unsigned y=0;y<30;y++)for(unsigned x=0;x<30;x++)e.track[901+y*30+x]=(x+3*y)%19;
    /* Renderer fixtures deliberately include terrain/piece combinations the
       interactive placement gate rejects, to cover every original art sample. */
    e.track[(29-8)*30+8]=id;
    if(editor_multi[id]&2)e.track[(29-8)*30+9]=255;
    if(editor_multi[id]&1)e.track[(29-9)*30+8]=254;
    if(editor_multi[id]==3)e.track[(29-9)*30+9]=253;
    e.track[901+8*30+8]=terrain;e.selected=id;e.column=e.row=8;
    /* Obtain an independent VDP-only reference with selection outside view. */
    e.column=e.row=29;frame(NULL,"unselected");memcpy(incremental_vram,vram,sizeof(vram));
    e.column=e.row=8;frame(NULL,"selected");
    unsigned left=48,top=39,w=(1+!!(editor_multi[id]&2))*16,h=(1+!!(editor_multi[id]&1))*16;
    for(unsigned y=0;y<224;y++)for(unsigned x=0;x<320;x++) {
        u16 expected=colour(incremental_vram,x,y);
        if(x>=left&&x<=left+w&&y>=top&&y<=top+h&&(x==left||x==left+w||y==top||y==top+h)) {
            unsigned ink=0;while(ink<16&&editor_palette[48+ink]!=expected)ink++;
            assert(ink<16);expected=editor_palette[48+(ink^12)];
        }
        assert(colour(vram,x,y)==expected);
    }cases++;
}
static unsigned allowed(unsigned id,unsigned t) {
    return original_allowed(id,t);
}
static void placement_checks(void) {
    static u8 before[1802];
    for(unsigned id=1;id<186;id++)for(unsigned terrain=0;terrain<19;terrain++) {
        unsigned w=1+!!(editor_multi[id]&2),h=1+!!(editor_multi[id]&1);
        /* Vary every footprint cell, including large-piece continuations. */
        for(unsigned y=0;y<h;y++)for(unsigned x=0;x<w;x++) {
            editor_begin(&e,&s,editor_stock_tracks[3],"DEFAULT");memset(e.track,0,1802);
            e.column=e.row=8;e.selected=id;
            e.track[901+(8+y)*30+8+x]=terrain;memcpy(before,e.track,1802);
            unsigned ok=allowed(id,terrain);assert(editor_place(&e,0)==ok);
            if(!ok){assert(!memcmp(before,e.track,1802));assert(!e.dirty&&!e.map_generation&&e.placement_error);assert(e.dirty_left==30&&!e.dirty_right);}
            else {assert(e.track[(29-8)*30+8]==id);assert(e.dirty&&e.map_generation==1&&!e.placement_error);}
            cases++;
            /* Terrain edits beneath the same owner must obey the same gate. */
            memset(e.track,0,1802);e.terrain=0;e.selected=id;assert(editor_place(&e,0));
            e.dirty=e.map_generation=0;e.dirty_left=e.dirty_top=30;e.dirty_right=e.dirty_bottom=0;
            e.column=8+x;e.row=8+y;e.terrain=1;e.selected=terrain;memcpy(before,e.track,1802);
            assert(editor_place(&e,0)==(ok&&terrain!=0));
            if(!ok){assert(!memcmp(before,e.track,1802));assert(!e.dirty&&!e.map_generation&&e.placement_error);assert(e.dirty_left==30&&!e.dirty_right);}
            assert(editor_place(&e,1)==(ok&&terrain!=0)); /* Erasing terrain to flat is always legal. */
            e.terrain=0;assert(editor_place(&e,1));for(unsigned i=0;i<900;i++)assert(!e.track[i]);
            cases++;
        }
    }
    /* A rejected replacement may overlap several existing owners: retain all. */
    editor_begin(&e,&s,editor_stock_tracks[3],"DEFAULT");memset(e.track,0,1802);
    e.column=e.row=8;e.selected=1;assert(editor_place(&e,0));
    unsigned big=1;while(editor_multi[big]!=3)big++;
    e.track[901+9*30+9]=1;memcpy(before,e.track,1802);e.selected=big;
    assert(!editor_place(&e,0)&&!memcmp(before,e.track,1802));cases++;
}
static void polish_checks(void) {
    editor_begin(&e,&s,editor_stock_tracks[3],"DEFAULT");
    for(unsigned page=0;page<11;page++)for(unsigned y=0;y<6;y++)for(unsigned x=0;x<6;x++) {
        u16 ox,oy,id=editor_picker_owner(page,x,y,&ox,&oy);
        e.page=page;e.focus=ED_MAP;e.selected=1;e.redraw=0;
        editor_mouse(&e,200+x*16+4,56+y*16+4,0,0);
        assert(e.focus==ED_PICKER&&e.px==ox&&e.py==oy&&e.selected==1);
        editor_mouse(&e,200+x*16+4,56+y*16+4,MOUSE_LEFT,MOUSE_LEFT);
        if(id<186)assert(e.selected==id&&e.terrain==(page==10)&&e.px==ox&&e.py==oy);
        cases++;
    }
    editor_begin(&e,&s,editor_stock_tracks[3],"DEFAULT");e.vx=10;
    /* Grab off-centre: mouse-down must not jump the thumb. Drag remains
       captured beyond its hit box and releases without painting the map. */
    editor_mouse(&e,33+137*10/30+5,174,MOUSE_LEFT,MOUSE_LEFT);assert(e.vx==10&&e.drag_bar==1);
    editor_mouse(&e,300,80,0,MOUSE_LEFT);assert(e.vx==21&&e.drag_bar==1&&!e.mouse_drag);
    editor_mouse(&e,20,80,0,MOUSE_LEFT);assert(e.vx==0);
    editor_mouse(&e,20,80,0,0);assert(!e.drag_bar);cases++;
    e.vy=10;editor_mouse(&e,183,24+144*10/30+5,MOUSE_LEFT,MOUSE_LEFT);assert(e.vy==10&&e.drag_bar==2);
    editor_mouse(&e,230,210,0,MOUSE_LEFT);assert(e.vy==21);
    editor_mouse(&e,230,20,0,MOUSE_LEFT);assert(e.vy==0);editor_mouse(&e,230,20,0,0);cases++;
    e.page=5;editor_mouse(&e,201+95*5/11+2,155,MOUSE_LEFT,MOUSE_LEFT);assert(e.page==5&&e.drag_bar==3);
    editor_mouse(&e,319,40,0,MOUSE_LEFT);assert(e.page==10);
    editor_mouse(&e,20,40,0,MOUSE_LEFT);assert(!e.page);editor_mouse(&e,20,40,0,0);cases++;
    e.dialog=ED_HORIZON;e.choice=0;editor_mouse(&e,130,ED_HORIZON_FIRST_Y+4*UI_OPTIONS_ROW,0,0);assert(e.choice==4&&e.dialog==ED_HORIZON);
    e.dialog=ED_LOAD;editor_mouse(&e,100,110,0,0);assert(e.choice==3&&e.dialog==ED_LOAD);cases++;
    e.dialog=ED_NONE;editor_mouse(&e,270,194,0,0);assert(e.focus==ED_BUTTONS&&e.button==5);
    editor_mouse(&e,40,30,0,0);assert(e.focus==ED_MAP);e.column=3;
    editor_mouse(&e,40,30,0,0);assert(e.column==3);cases++;

    const u16 directions[] = {PAD_UP, PAD_DOWN, PAD_LEFT, PAD_RIGHT};
    const u16 destinations[6][4] = {
        {4, 1, 0, 0}, {0, 3, 2, 2}, {0, 5, 1, 1},
        {1, 4, 5, 5}, {3, 0, 4, 4}, {2, 4, 3, 3},
    };
    for(u16 button=0;button<6;button++)for(u16 direction=0;direction<4;direction++){
        e.focus=ED_BUTTONS;e.button=button;
        editor_event(&e,directions[direction]);
        assert(e.focus==ED_BUTTONS&&e.button==destinations[button][direction]);
        cases++;
    }

    for(u16 button=1;button<=2;button++) {
        editor_begin(&e,&s,editor_stock_tracks[3],"DEFAULT");
        e.focus=ED_BUTTONS;e.button=button;e.track[900]=4;e.dirty=1;
        editor_event(&e,PAD_A);assert(e.dialog==ED_CHANGED&&e.pending==button);
        editor_event(&e,PAD_RIGHT);assert(!e.prompt_hover&&e.choice==ED_SAVE_FIRST);
        editor_event(&e,PAD_B);assert(e.dialog==ED_NONE&&e.dirty&&e.track[900]==4);
        editor_event(&e,PAD_A);
        editor_mouse(&e,ED_CHANGED_X+UI_OPTIONS_FOOTER_SECOND_X,ED_CHANGED_FOOTER_Y,0,0);
        assert(e.prompt_hover==PAD_B);
        editor_mouse(&e,ED_CHANGED_X+UI_OPTIONS_FOOTER_SECOND_X,ED_CHANGED_FOOTER_Y,MOUSE_LEFT,MOUSE_LEFT);
        assert(e.dialog==ED_NONE&&e.dirty&&e.track[900]==4);
        editor_event(&e,PAD_A);
        editor_mouse(&e,ED_CHANGED_X,ED_CHANGED_FOOTER_Y,0,0);
        assert(!e.prompt_hover);
        editor_mouse(&e,ED_CHANGED_X,ED_CHANGED_FOOTER_Y,MOUSE_LEFT,MOUSE_LEFT);
        assert(e.dialog==ED_CHANGED&&e.choice==ED_SAVE_FIRST);
        editor_mouse(&e,ED_CHANGED_X,ED_CHANGED_FIRST_Y,MOUSE_LEFT,MOUSE_LEFT);
        assert(e.dialog==ED_SLOTS&&e.pending==button&&e.dirty&&e.track[900]==4);
        cases++;
    }
}
int main(int argc,char **argv) {
    assert(argc>3);FILE *baked=fopen(argv[3],"rb");assert(baked);
    for(unsigned tile=0;tile<EDITOR_BAKED_COUNT;tile++) {
        u16 words[16];editor_baked_read(words,tile);
        for(unsigned i=0;i<16;i++){int hi=fgetc(baked),lo=fgetc(baked);assert(hi>=0&&lo>=0&&words[i]==((hi<<8)|lo));}
    }
    assert(fgetc(baked)==EOF);fclose(baked);
    memset(ram,255,sizeof(ram));assert(save_migrate(&s));
    editor_begin(&e,&s,editor_stock_tracks[3],"DEFAULT");
    placement_checks();polish_checks();editor_begin(&e,&s,editor_stock_tracks[3],"DEFAULT");
    frame(argc>1?argv[1]:NULL,"editor");
    /* Closing a dialog over the map must not turn that same click into paint. */
    memset(e.track,0,sizeof(e.track));e.dialog=ED_HORIZON;
    editor_mouse(&e,130,ED_HORIZON_FIRST_Y+4*UI_OPTIONS_ROW,MOUSE_LEFT,MOUSE_LEFT);assert(!e.dialog&&e.track[900]==4);
    editor_mouse(&e,130,ED_HORIZON_FIRST_Y+4*UI_OPTIONS_ROW,0,MOUSE_LEFT);assert(!e.mouse_drag);
    for(unsigned i=0;i<900;i++)assert(!e.track[i]);
    editor_mouse(&e,130,132,0,0);editor_mouse(&e,130,132,MOUSE_LEFT,MOUSE_LEFT);
    assert(e.mouse_drag==MOUSE_LEFT&&e.track[(29-13)*30+13]==1);cases++;
    unsigned max=0;
    for(unsigned id=1;id<186;id++) {
        unsigned multi=editor_multi[id],w=1+!!(multi&2),h=1+!!(multi&1);
        memset(e.track,0,1802);e.selected=id;e.terrain=0;e.column=8;e.row=8;
        assert(editor_place(&e,0));
        for(unsigned y=8;y<8+h;y++)for(unsigned x=8;x<8+w;x++) {u16 ox,oy;assert(editor_owner(e.track,x,y,&ox,&oy)==id&&ox==8&&oy==8);cases++;}
        e.column=8+w-1;e.row=8+h-1;assert(editor_place(&e,1));
        for(unsigned j=0;j<900;j++)assert(e.track[j]==0);
        e.column=e.row=29;
        assert(editor_place(&e,0)==(w==1&&h==1));
    }
    /* Picker navigation exposes terrain without an enable mode. */
    editor_begin(&e,&s,editor_stock_tracks[3],"DEFAULT");e.focus=ED_PICKER;e.py=6;
    for(unsigned j=0;j<15;j++)editor_event(&e,PAD_RIGHT);assert(e.page==10);
    e.px=1;e.py=0;editor_event(&e,PAD_A);assert(e.terrain&&e.selected==1&&e.focus==ED_MAP);
    unsigned at=(29-e.row)*30+e.column;u8 old=e.track[at];assert(editor_place(&e,0));assert(e.track[at]==old&&e.track[901+e.row*30+e.column]==1);
    e.focus=ED_BUTTONS;e.button=3;editor_event(&e,PAD_A);assert(e.dialog==ED_SLOTS);
    e.choice=3;editor_event(&e,PAD_A);assert(e.dialog==ED_NAME);memcpy(e.name,"MYTRACK1",9);editor_event(&e,PAD_START);
    assert(e.dialog==ED_NONE&&!e.dirty&&s.slots[3].state==SAVE_TRACK);
    e.track[900]=4;e.dirty=1;memcpy(e.name,"CHANGED ",9);editor_event(&e,PAD_START);
    assert(e.dialog==ED_UNSAVED&&e.choice==ED_SAVE_FIRST);
    editor_event(&e,PAD_A);assert(e.dialog==ED_SLOTS&&e.choice==3);
    editor_event(&e,PAD_B);assert(e.dialog==ED_NONE&&e.active&&e.dirty);
    editor_event(&e,PAD_START);editor_event(&e,PAD_B);
    assert(e.dialog==ED_NONE&&e.active&&e.dirty);
    editor_event(&e,PAD_START);editor_event(&e,PAD_DOWN);editor_event(&e,PAD_A);
    assert(!e.active&&e.dirty&&e.accepted==ED_EXIT_UNSAVED&&e.saved_slot==3);
    assert(!strcmp(e.name,"CHANGED ")&&e.track[900]==4&&e.track[900]!=e.entry[900]);
    assert(!strcmp(s.slots[3].name,"MYTRACK1"));
    editor_begin(&e,&s,editor_stock_tracks[3],"DEFAULT");
    e.dialog=ED_HORIZON;e.choice=4;editor_event(&e,PAD_A);assert(e.track[900]==4&&e.dirty);
    e.dialog=ED_LOAD;e.choice=3;editor_event(&e,PAD_A);assert(e.dialog==ED_NONE&&e.track[900]!=4&&!e.dirty);
    e.dialog=ED_NAME;e.caret=7;editor_event(&e,PAD_A);assert(e.caret==7);memcpy(e.name,"        ",9);editor_event(&e,PAD_START);assert(e.dialog==ED_NAME);
    /* The preset picker leaves the draft intact until confirmation. */
    u8 original[SAVE_TRACK_BYTES];memcpy(original,editor_stock_tracks[3],sizeof(original));original[900]=4;
    for(u16 preset=0;preset<ED_TERRAIN_COUNT;preset++){
        editor_begin(&e,&s,original,"DEFAULT");e.focus=ED_BUTTONS;e.button=2;
        editor_event(&e,PAD_A);assert(e.dialog==ED_TERRAIN&&e.choice==0&&!memcmp(e.track,original,sizeof(original)));
        editor_event(&e,PAD_UP);assert(e.choice==ED_TERRAIN_COUNT-1);
        editor_event(&e,PAD_DOWN);assert(e.choice==0);
        editor_mouse(&e,130,ED_HORIZON_FIRST_Y+preset*UI_OPTIONS_ROW,0,0);
        assert(e.choice==preset&&!memcmp(e.track,original,sizeof(original)));
        editor_mouse(&e,130,ED_HORIZON_FIRST_Y+preset*UI_OPTIONS_ROW,MOUSE_LEFT,MOUSE_LEFT);
        assert(e.dialog==ED_NONE&&e.dirty&&e.saved_slot==-1&&e.map_generation==1&&!strcmp(e.name,"UNTITLED"));
        for(u16 i=0;i<900;i++)assert(e.track[i]==0);
        assert(e.track[900]==4&&!memcmp(e.track+901,editor_terrain_presets[preset],sizeof(editor_terrain_presets[preset])));
    }
    editor_begin(&e,&s,original,"DEFAULT");e.track[0]^=1;e.dirty=1;e.focus=ED_BUTTONS;e.button=2;
    editor_event(&e,PAD_A);assert(e.dialog==ED_CHANGED);
    editor_event(&e,PAD_DOWN);editor_event(&e,PAD_A);assert(e.dialog==ED_TERRAIN);
    editor_event(&e,PAD_B);assert(e.dialog==ED_NONE&&e.dirty&&e.track[0]==(original[0]^1));
    assert(!memcmp(e.track+1,original+1,sizeof(original)-1));
    editor_event(&e,PAD_A);editor_event(&e,PAD_A);assert(e.dialog==ED_SLOTS);
    e.choice=7;editor_event(&e,PAD_A);assert(e.dialog==ED_NAME);
    editor_event(&e,PAD_START);assert(e.dialog==ED_TERRAIN&&!e.dirty&&e.saved_slot==7);
    editor_event(&e,PAD_B);assert(e.dialog==ED_NONE&&e.saved_slot==7&&e.track[0]==(original[0]^1));
    terrain_dialog_pixels();
    /* Dense view, all pages, all modals, full slots, name widths and corners. */
    for(unsigned i=0;i<8;i++){char name[9]="WWMM8899";name[0]='A'+i;assert(save_track_write(&s,i,name,editor_stock_tracks[i%7]));}
    editor_begin(&e,&s,editor_stock_tracks[3],"DEFAULT");
    for(unsigned y=0;y<30;y++)for(unsigned x=0;x<30;x++) {
        unsigned id=(y*30+x)%185+1;while(editor_multi[id])id=id%185+1;
        e.track[(29-y)*30+x]=id;e.track[901+y*30+x]=(x+y)%19;
    }
    for(unsigned page=0;page<11;page++)for(unsigned dialog=0;dialog<=ED_HELP;dialog++) {
        e.page=page;e.dialog=dialog;e.choice=3;e.slot=3;e.message="Save failed - track retained";e.focus=ED_MAP;e.column=e.row=12;
        char name[64];snprintf(name,sizeof(name),"page-%02u-dialog-%02u",page,dialog);frame(argc>1?argv[1]:NULL,name);if(editor_pool_used>max)max=editor_pool_used;
    }
    for(unsigned caret=0;caret<8;caret++)for(unsigned sample=0;sample<4;sample++) {
        e.dialog=ED_NAME;e.caret=caret;memcpy(e.name,(const char *const[]){"WWWWWWWW","IIIIIIII","01234567","        "}[sample],8);frame(NULL,"name");incremental_check();
        if(editor_pool_used>max)max=editor_pool_used;
    }
    for(unsigned row=0;row<30;row+=29)for(unsigned col=0;col<30;col+=29){e.dialog=ED_NONE;e.row=row;e.column=col;e.vy=row?21:0;e.vx=col?21:0;frame(NULL,"corner");}
    /* Every piece's flipped colour and alpha sampling under a UI patch. */
    for(unsigned id=1;id<186;id++){selection_check(id,id%19);if(editor_pool_used>max)max=editor_pool_used;}
    for(unsigned terrain=0;terrain<19;terrain++){selection_check(84,terrain);if(editor_pool_used>max)max=editor_pool_used;}
    /* Incremental updates and cache reclamation must match a fresh render. */
    editor_begin(&e,&s,editor_stock_tracks[3],"DEFAULT");frame(NULL,"incremental");
    /* A restored background leaves the old command snapshot behind. Reopen
       the identical Help page without changing any ordinary-view state. */
    static const u16 reopen_dialogs[]={ED_HELP,ED_MESSAGE,ED_REPLACE,ED_DELETE};
    for(unsigned dialog=0;dialog<4;dialog++)for(unsigned repeat=0;repeat<3;repeat++) {
        e.dialog=reopen_dialogs[dialog];e.slot=0;e.message="Save failed - track retained";incremental_check();
        e.dialog=ED_NONE;incremental_check();
    }
    /* All other dialog families may reuse scratch without touching the
       persistent resolved Help map. Cache eviction still invalidates it. */
    for(unsigned dialog=ED_HORIZON;dialog<ED_HELP;dialog++) {
        u16 saved_help[EDITOR_HELP_PLAN_WORDS];
        e.dialog=ED_HELP;incremental_check();e.dialog=ED_NONE;incremental_check();
        memcpy(saved_help,cartridge_help,sizeof(saved_help));
        e.dialog=dialog;e.choice=e.slot=e.caret=0;incremental_check();
        assert(!memcmp(saved_help,cartridge_help,sizeof(saved_help)));
        e.dialog=ED_NONE;incremental_check();
        e.dialog=ED_HELP;incremental_check();e.dialog=ED_NONE;incremental_check();
    }
    /* Overlapping map copies in every direction, multi-cell jumps, diagonal
       moves, large selections, picker focus and dialog/full-refresh fallback. */
    for(unsigned n=0;n<96;n++) {
        e.vx=(n*7)%22;e.vy=(n*11)%22;e.column=e.vx+n%9;e.row=e.vy+(n/9)%9;
        e.selected=n%185+1;e.focus=n%3;e.dialog=n%11?ED_NONE:ED_HELP;incremental_check();
    }
    e.dialog=ED_NONE;e.focus=ED_MAP;e.vx=e.vy=7;
    for(unsigned n=0;n<44;n++){e.vx=n<22?n:43-n;e.vy=21-e.vx;e.column=e.vx+8;e.row=e.vy;e.selected=n%185+1;incremental_check();}
    editor_begin(&e,&s,editor_stock_tracks[0],"VANCOUVR");e.vx=e.vy=e.column=e.row=11;
    frame(argc>1?argv[1]:NULL,"scroll-runtime");
    for(unsigned n=0;n<600;n++) {
        e.dialog=(n/80)%10;e.choice=n%6;e.slot=n%8;e.caret=n%8;
        e.focus=n%3;e.button=n%6;e.px=n%6;e.py=(n/6)%7;
        e.column=9+n%9;e.row=9+(n/9)%9;e.page=(n/40)%11;
        e.name[n%8]="WIM012AB"[(n/8)%8];s.slots[n%8].name[(n/8)%8]="Z9IWMAB0"[(n/64)%8];
        incremental_check();
    }
    editor_begin(&e,&s,editor_stock_tracks[3],"DEFAULT");frame(NULL,"editing");
    e.dialog=ED_HELP;incremental_check();e.dialog=ED_NONE;incremental_check();
    for(unsigned id=1;id<186;id++) {
        e.column=7+id%8;e.row=7+(id/8)%8;e.selected=id;e.terrain=0;
        editor_place(&e,0);incremental_check();
        if(id%3==0){editor_place(&e,1);incremental_check();}
    }
    /* Reopen after real cache churn, proving evicted baked Help tiles are
       decoded again instead of relying on the unchanged-modal snapshot. */
    e.dialog=ED_HELP;incremental_check();
    unsigned help_churn_misses=last_incremental_baked_misses;assert(help_churn_misses>0);
    e.dialog=ED_NONE;incremental_check();e.dialog=ED_HELP;incremental_check();e.dialog=ED_NONE;incremental_check();
    e.column=e.row=8;e.selected=84;editor_place(&e,0);incremental_check();
    for(unsigned t=0;t<19;t++){e.terrain=1;e.selected=t;editor_place(&e,0);incremental_check();}
    /* Arbitrary legal names, full lists, all alignments and different map art
       under the partial dialog boundary cells. */
    unsigned seed=0x3518;
    for(unsigned sample=0;sample<128;sample++) {
        for(unsigned slot=0;slot<8;slot++)for(unsigned k=0;k<8;k++) {
            seed=seed*1664525U+1013904223U;s.slots[slot].name[k]=" ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"[(seed>>16)%37];
        }
        e.dialog=sample&1?ED_LOAD:ED_SLOTS;e.choice=sample%8;e.page=sample%11;
        e.vx=sample%22;e.vy=(sample/6)%22;e.selected=sample%185+1;e.terrain=0;
        frame(NULL,"slot-name-bound");incremental_check();if(editor_pool_used>max)max=editor_pool_used;
    }
    /* Retain a dense ordinary view while changing modal families. Old visible
       patterns and the saved background must never crowd out a new family. */
    for(unsigned sample=0;sample<48;sample++) {
        for(unsigned slot=0;slot<8;slot++)for(unsigned k=0;k<8;k++) {
            seed=seed*1664525U+1013904223U;s.slots[slot].name[k]=" ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"[(seed>>16)%37];
        }
        e.dialog=ED_NONE;e.focus=ED_PICKER;e.page=sample%11;e.py=sample%6;e.px=sample%6;
        e.vx=sample%22;e.vy=(sample*7)%22;frame(NULL,"modal-background");
        static const u16 dialogs[]={ED_SLOTS,ED_NAME,ED_LOAD,ED_NAME,ED_HORIZON,ED_CHANGED,ED_UNSAVED,ED_SLOTS,ED_NAME,ED_NONE};
        for(unsigned d=0;d<sizeof(dialogs)/sizeof(dialogs[0]);d++){e.dialog=dialogs[d];e.choice=sample%ED_UNSAVED_COUNT;e.caret=sample%8;e.slot=sample%8;incremental_check();}
        e.dialog=ED_UNSAVED;for(unsigned i=0;i<ED_UNSAVED_COUNT;i++){e.choice=i;incremental_check();}
        e.dialog=ED_TERRAIN;for(unsigned i=0;i<ED_TERRAIN_COUNT;i++){e.choice=i;incremental_check();}
    }
    if(argc>2){FILE *f=fopen(argv[2],"wb");assert(f);for(unsigned i=0;i<32768;i++){fputc(255,f);fputc(ram[i],f);}fclose(f);}
    printf("{\"passed\":true,\"cases\":%u,\"max_dynamic_patterns\":%u,\"workspace_bytes\":%zu,\"model_bytes\":%zu,\"help_churn_misses\":%u}\n",cases,max,sizeof(EditorWorkspace),sizeof(Editor),help_churn_misses);
}
