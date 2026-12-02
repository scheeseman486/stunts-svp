"""Private test-ROM adapters for direct canonical tiles and async SVP tilt."""
import re
from svp_panorama_adapter import PHASE_HELPER

HELPERS=r'''
static void horizon_fail(void){RESULT=0x4641494c;MARK(255);for(;;){}}
static const u16 *horizon_pixels(void){return menu_horizon_source()+8;}
static const u16 *horizon_common(void){const u16 *h=menu_horizon_source();return h+8+h[2]*16;}
static const u16 *horizon_groups(void){const u16 *h=menu_horizon_source();return horizon_common()+h[3];}
static const u16 *horizon_recipe(void){const u16 *h=menu_horizon_source();return horizon_groups()+h[4]*3;}
static u16 *horizon_map(u16 bank){return (u16 *)(editor_workspace.bytes+HORIZON_MAP_OFFSET+bank*640);}
static u16 horizon_name(u16 row,u16 col) {
    u16 n=row<16?0x740:row>20?0x741:horizon_recipe()[(row-16)*52+(col>=52?col-52:col)];
    return n&0x8000?background_tile_address(81+(n&32767))/32:n;
}
u16 video_bench_prepare(const Background *background) {
    volatile u16 *cfg=(volatile u16 *)0x31f3c0UL;
    if(!horizon_state) {
        MARK(95);pano_force(background);
        u16 mask=interrupt_mask();
        u16 active=upload_state?pending_artwork:artwork_active;
        u16 phase=upload_state?pending_artwork_phase:artwork_phase[active];
        u16 origin=upload_state?pending_artwork_origin:artwork_origin;
        interrupt_restore(mask);
        horizon_bank=active;horizon_phase=phase;horizon_origin=origin;
        if(background->detailed){horizon_phase=background->phase;horizon_origin=background->origin;if(phase!=horizon_phase)horizon_bank^=1;}
        horizon_pixels_needed=artwork_phase[horizon_bank]!=horizon_phase;
        horizon_state=3;
    }
    if(horizon_state==3) {
        if(!horizon_pixels_needed){horizon_state=2;return 1;}
        /* Nonblocking retry protects the previous producer. It never prevents
           geometry/raster of this already submitted frame from running. */
        if(upload_state==4){MARK(98);return 0;}
        const u16 *h=menu_horizon_source();
        cfg[0]=0x4850;cfg[1]=horizon_phase;cfg[2]=h[4];cfg[12]=horizon_bank;cfg[13]=horizon_origin;
        if(horizon_phase==3) {
            /* One-time restore is a direct copy of original ROM tiles. No DSP
               command, transform or persistent phase-zero staging in ROM. */
            const u16 *groups=horizon_groups(),*pixels=horizon_pixels();
            volatile u16 *dest=(volatile u16 *)0x31b000UL;MARK(100);
            for(u16 i=0;i<h[4];i++) {
                const u16 *source=pixels+groups[i*3+1]*2;
                __asm__ volatile(".rept 16\n move.w (%0)+,(%1)+\n .endr" : "+a"(source),"+a"(dest)::"memory","cc");
            }
            cfg[0]=0x4854;MARK(101);horizon_state=2;return 1;
        }
        u32 address=(u32)horizon_groups()>>1;cfg[3]=address;cfg[4]=0x0800|(address>>16);
        address=(u32)horizon_pixels()>>1;cfg[5]=(address>>1)&32767;cfg[6]=0x0800|(address>>16);cfg[14]=address&1;
        u16 shift;
        if(horizon_phase<3){shift=3-horizon_phase;cfg[7]=1;cfg[8]=2;cfg[9]=shift;cfg[10]=(8-shift)*2;cfg[11]=shift*2;}
        else {shift=horizon_phase-3;cfg[7]=0;cfg[8]=1;cfg[9]=8-shift;cfg[10]=shift*2;cfg[11]=(8-shift)*2;}
        horizon_request=0x3000|((++horizon_sequence)&4095);(void)STATUS;MARK(96);XST=horizon_request;horizon_state=1;return 0;
    }
    if(horizon_state==1) {
        if(!(STATUS&1))return 0;
        if(XST!=horizon_request||cfg[0]!=0x4854)horizon_fail();
        MARK(97);horizon_state=2;
    }
    return 1;
}
u16 video_bench_pending(void){return horizon_state==1||horizon_state==3;}
static void horizon_prepare_map(void) {
    if(horizon_map_origins[horizon_bank]!=horizon_origin){
    const u16 *recipe=horizon_recipe();u16 *dest=horizon_map(horizon_bank);
    u16 origin=horizon_origin/8,base=81+horizon_bank*119;
    for(u16 row=0;row<5;row++) {
        u16 column=origin;
        for(u16 x=0;x<64;x++) {
            u16 name=recipe[row*52+column];
            *dest++=name&0x8000?background_tile_address(base+(name&32767))/32:name;
            if(++column==52)column=0;
        }
    }
    horizon_map_origins[horizon_bank]=horizon_origin;
    }
    volatile u16 *cfg=(volatile u16 *)0x31f3c0UL;
    cfg[1]=horizon_phase;cfg[12]=horizon_bank;cfg[13]=horizon_origin;MARK(94);
}
'''

CPU_DMA=r'''
/* Work RAM has no SVP board DMA read delay. */
static void horizon_dma_cpu(u32 source,u16 destination,u16 bytes) {
    u16 words=bytes/2;source>>=1;
    CTRL=0x9300|(words&255);CTRL=0x9400|(words>>8);CTRL=0x9500|(source&255);
    CTRL=0x9600|((source>>8)&255);CTRL=0x9700|((source>>16)&127);
    L(0xc00004)=0x40000080|((u32)(destination&0x3fff)<<16)|(destination>>14);
    while(CTRL&2){}fifo();
}
'''

def genesis(text,candidate,map_offset):
    phase=PHASE_HELPER.replace('static const u16 pano_cadence=1;','static const u16 pano_cadence=0;')
    phase=phase.replace('if(cadence&0x4000) {','if(cadence&0x2000)((Background *)background)->phase=3;\n        else if(cadence&0x4000) {')
    text=text.replace('void video_init(void) {',phase+'\nvoid video_init(void) {',1)
    if not candidate:return text+'\nu16 video_bench_prepare(const Background *background){MARK(95);pano_force(background);return 1;}\nu16 video_bench_pending(void){return 0;}\n'
    text=text.replace('#include "genesis.h"','#include "genesis.h"\n#include "editor_renderer.h"\nconst u16 *menu_horizon_source(void);',1)
    decl='''static u16 horizon_map_origins[2];
static u16 horizon_state,horizon_sequence,horizon_request,horizon_bank,horizon_phase,horizon_origin,horizon_pixels_needed;
static const u16 *horizon_pixels(void),*horizon_common(void),*horizon_groups(void);
static u16 horizon_name(u16,u16);
'''
    text=text.replace('void video_init(void) {',decl+'\nvoid video_init(void) {',1)
    text=text.replace('DATA = background_maps[row];','DATA = horizon_name(row/64,row%64);',1)
    text=text.replace('const u16 *common = background_common;','const u16 *common=horizon_common(),*groups=horizon_groups(),*pixels=horizon_pixels();')
    text=text.replace('        const u16 *variant = background_banks + 3 * BACKGROUND_BANK_TILES * 16;','')
    old='''            const u16 *source = row < BACKGROUND_COMMON_TILES ? common + row * 16
                : variant + ((row - BACKGROUND_COMMON_TILES) % BACKGROUND_BANK_TILES) * 16;
            for (col = 0; col < 16; col++)
                DATA = source[col];'''
    new='''            u16 index=row<81?row:(row-81)%119;
            u16 valid=index<background_counts_data[row<81?0:1];
            u16 offset=valid?(row<81?common[index]:groups[index*3+1])*2:0;
            for(col=0;col<16;col++)DATA=valid?pixels[offset+col]:0;'''
    assert old in text;text=text.replace(old,new,1)
    text=text.replace('void video_pipeline_start(void) {',HELPERS.replace('HORIZON_MAP_OFFSET',str(map_offset))+'\nvoid video_pipeline_start(void) {',1)
    text=text.replace('    background_valid = 0;','    background_valid = 0;\n    horizon_state=0;horizon_map_origins[0]=horizon_map_origins[1]=65535;',1)
    needle='#ifdef TEST_LATE_VINT\n    /* Keep diagnostic predicate work'
    prepare='''    if(horizon_state!=2||horizon_bank!=pending_artwork||horizon_phase!=pending_artwork_phase||horizon_origin!=pending_artwork_origin)horizon_fail();
    if(pending_artwork!=artwork_active||pending_artwork_origin!=artwork_origin)horizon_prepare_map();
    horizon_state=0;
'''
    assert needle in text;text=text.replace(needle,prepare+needle,1)
    text=text.replace('const u16 *source = background_banks + pending_artwork_phase * BACKGROUND_BANK_TILES * 16;','const u16 *source=(const u16 *)0x31b000UL;',1)
    old='''            const u16 *source = background_patches +
                ((u32)(pending_artwork_origin / 16) * 2 + pending_artwork) * BACKGROUND_PATCH_WORDS;'''
    assert old in text;text=text.replace(old,'            const u16 *source=horizon_map(pending_artwork);',1)
    text=text.replace('            dma_artwork((u32)source, 0xa000 + BACKGROUND_PATCH_FIRST_ROW * 128, BACKGROUND_PATCH_WORDS * 2);','            horizon_dma_cpu((u32)source,0xa000+BACKGROUND_PATCH_FIRST_ROW*128,BACKGROUND_PATCH_WORDS*2);',1)
    text=text.replace('/* VDP DMA wraps its source inside each 128KB bank.',CPU_DMA+'\n/* VDP DMA wraps its source inside each 128KB bank.',1)
    return text

def game(text):
    text=text.replace('#include "genesis.h"','#include "genesis.h"\nu16 video_bench_prepare(const Background *);\nu16 video_bench_pending(void);',1)
    text=text.replace('static u16 raster_sequence, raster_pending, raster_ready;','static u16 raster_sequence, raster_pending, raster_ready, horizon_ready;',1)
    text=text.replace('    raster_ready = 0;','    raster_ready = 0;horizon_ready=0;',1)
    needle='    if (raster_ready && video_available()) {'
    assert needle in text;text=text.replace(needle,'''    if(raster_ready&&!horizon_ready){horizon_ready=video_bench_prepare(raster_background);if(!horizon_ready)return;}
'''+needle,1)
    text=text.replace('    if (line < 192 || line >= 224)','    if (!video_bench_pending() && (line < 192 || line >= 224))',1)
    assert text.count('    pad = pad_read();')==1;text=text.replace('    pad = pad_read();','    pad = pad_read();\n    MARK(102);',1)
    return text

def background(text,sources):
    # Host references remain available for qualification. All target expanded
    # banks/maps and padded common arrays are absent from the linked ELF.
    for theme in sources:
        for kind in ['common','banks','maps','patches']:
            pattern=rf'(static const u16 menu_{kind}_{theme}\[\].*?= \{{.*?\n\}};)'
            text,n=re.subn(pattern,r'#ifndef __m68k__\n\1\n#endif',text,flags=re.S);assert n==(2 if kind=='patches'else 1),(kind,theme,n)
    for kind in ['common','banks','maps','patches']:
        pattern=rf'(static const u16 \*const {kind}\[\].*?\nconst u16 \*menu_background_{kind}\(void\).*?\}})'
        text,n=re.subn(pattern,r'#ifndef __m68k__\n\1\n#endif',text,flags=re.S);assert n==1,(kind,n)
    import struct
    for theme,raw in sources.items():
        values=struct.unpack('>'+str(len(raw)//2)+'H',raw)
        text+='\nstatic const u16 horizon_'+theme+'[] __attribute__((aligned(4)))={'+','.join(map(str,values))+'};\n'
    text+='static const u16 *const horizon_sources[]={'+','.join('horizon_'+t for t in sources)+'};\n'
    return text+'const u16 *menu_horizon_source(void){return horizon_sources[editor_custom_active?editor_custom_horizon:theme[menu_track_index]];}\n'
