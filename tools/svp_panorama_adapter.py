"""Generate private benchmark catalog overlays; production sources stay untouched."""
import re

PHASE_HELPER='''
/* Test fixture: controlled phase demand, independent of physical car roll. */
static const u16 pano_cadence=1;
static const u16 pano_phases[16]={0,1,2,3,4,5,6,0,6,5,4,3,2,1,0,3};
static void pano_force(const Background *background) {
    u16 cadence=*(const volatile u16 *)&pano_cadence;
    if(cadence&&background->detailed) {
        u16 tick=META[0];
        if(cadence&0x4000) {
            ((Background *)background)->phase=3;
            ((Background *)background)->origin=((tick/3)%26)*16;
        } else ((Background *)background)->phase=(cadence&0x8000)?3+(tick&1):pano_phases[(tick/cadence)&15];
    }
}
'''

HELPERS='''
static void pano_fail(void){RESULT=0x4641494c;MARK(255);for(;;){}}
static u16 *pano_map_buffer(void){return (u16 *)(editor_workspace.bytes+PANO_MAP_OFFSET);}
static void pano_decode(u16 flags,u16 bank,u16 phase,u16 origin) {
    const u16 *header=menu_panorama_source();
    volatile u16 *cfg=(volatile u16 *)0x31f3c0UL;
    if(header[0]!=0x5350||header[1]!=1||header[4]!=background_counts_data[0]||header[5]!=background_counts_data[1])pano_fail();
    const u16 *source=header+8,*recipe=source+header[3];
    cfg[0]=0x5041;cfg[1]=flags;cfg[2]=bank;cfg[3]=phase;cfg[4]=origin;
    cfg[5]=header[4];cfg[6]=header[5];cfg[7]=header[2];cfg[8]=header[3];
    u32 address=(u32)source>>1;cfg[9]=address;cfg[10]=0x0800|(address>>16);
    for(u16 row=0;row<5;row++){address=(u32)(recipe+row*52)>>1;cfg[16+row*2]=address;cfg[17+row*2]=0x0800|(address>>16);}
    u16 previous=META[12],request=0x6000|((++pano_sequence)&4095);
    (void)STATUS;MARK(96);XST=request;svp_wait(request);MARK(97);META[12]=previous;
    if(cfg[0]!=0x5042)pano_fail();
    pano_pattern_source=0x300000UL+(u32)cfg[14]*2;
    pano_map_source=0x300000UL+(u32)cfg[15]*2;
}
static void pano_initial(void){pano_decode(3,0,3,0);}
static u16 pano_name(u16 row,u16 column) {
    const u16 *header=menu_panorama_source(),*recipe=header+8+header[3];
    u16 name=row<16?0x740:row>20?0x741:recipe[(row-16)*52+(column>=52?column-52:column)];
    return name&0x8000?background_tile_address(81+(name&32767))/32:name;
}
void video_bench_prepare(const Background *background) {
    MARK(95);pano_force(background);
    u16 mask=interrupt_mask();
    u16 active=upload_state?pending_artwork:artwork_active;
    u16 phase=upload_state?pending_artwork_phase:artwork_phase[active];
    u16 origin=upload_state?pending_artwork_origin:artwork_origin;
    interrupt_restore(mask);
    pano_bank=active;pano_phase=phase;pano_origin=origin;
    if(background->detailed) {
        pano_phase=background->phase;pano_origin=background->origin;
        if(phase!=pano_phase)pano_bank^=1;
    }
    pano_flags=(pano_bank!=active||pano_origin!=origin)?1:0;
    if(artwork_phase[pano_bank]!=pano_phase)pano_flags|=2;
    if(pano_flags)pano_decode(pano_flags,pano_bank,pano_phase,pano_origin);
    pano_ready=1;
}
u16 video_svp_available(void) {
    if(upload_state==4){if(!pano_waiting){MARK(98);pano_waiting=1;}return 0;}
    if(pano_waiting){MARK(99);pano_waiting=0;}return 1;
}
'''

def genesis(text,candidate,map_offset):
    # Both controls run the same phase-demand fixture and real game pipeline.
    text=text.replace('void video_init(void) {', PHASE_HELPER+'\nvoid video_init(void) {',1)
    if not candidate:
        return text+'''\nvoid video_bench_prepare(const Background *background){MARK(95);pano_force(background);}
u16 video_svp_available(void){return 1;}
'''
    text=text.replace('#include "genesis.h"','#include "genesis.h"\n#include "editor_renderer.h"\nconst u16 *menu_panorama_source(void);',1)
    at='void video_init(void) {'
    declarations='''static u32 pano_pattern_source,pano_map_source;
static u16 pano_sequence,pano_bank,pano_phase,pano_origin,pano_flags,pano_ready,pano_waiting;
static void pano_initial(void);
static u16 pano_name(u16,u16);
'''
    text=text.replace(at,declarations+at,1)
    text=text.replace('    CTRL = 0x9200;','    CTRL = 0x9200;\n    pano_initial();',1)
    text=text.replace('        DATA = background_maps[row];','        DATA = pano_name(row/64,row%64);',1)
    text=text.replace('    artwork_active = 0;','    MARK(93);\n    artwork_active = 0;',1)
    text=text.replace('const u16 *common = background_common;','const volatile u16 *common = (const volatile u16 *)0x318000UL;')
    text=text.replace('const u16 *variant = background_banks + 3 * BACKGROUND_BANK_TILES * 16;','const volatile u16 *variant = (const volatile u16 *)pano_pattern_source;')
    old='''            const u16 *source = row < BACKGROUND_COMMON_TILES ? common + row * 16
                : variant + ((row - BACKGROUND_COMMON_TILES) % BACKGROUND_BANK_TILES) * 16;
            for (col = 0; col < 16; col++)
                DATA = source[col];'''
    new='''            u16 index=row<BACKGROUND_COMMON_TILES?row:(row-BACKGROUND_COMMON_TILES)%BACKGROUND_BANK_TILES;
            u16 valid=index<background_counts_data[row<BACKGROUND_COMMON_TILES?0:1];
            const volatile u16 *source=row<BACKGROUND_COMMON_TILES?common+index*16:variant+index*16;
            for(col=0;col<16;col++)DATA=valid?source[col]:0;'''
    assert old in text;text=text.replace(old,new,1)
    point='void video_pipeline_start(void) {'
    text=text.replace(point,HELPERS.replace('PANO_MAP_OFFSET',str(map_offset))+'\n'+point,1)
    text=text.replace('    background_valid = 0;','    background_valid = 0;\n    pano_ready=pano_waiting=0;',1)
    needle='#ifdef TEST_LATE_VINT\n    /* Keep diagnostic predicate work'
    addition='''    if(!pano_ready||pano_bank!=pending_artwork||pano_phase!=pending_artwork_phase||pano_origin!=pending_artwork_origin)pano_fail();
    if(pano_flags&1) {
        const volatile u16 *source=(const volatile u16 *)pano_map_source;u16 *dest=pano_map_buffer();
        for(u16 group=0;group<80;group++)__asm__ volatile(".rept 4\\n move.w (%0)+,(%1)+\\n .endr" : "+a"(source),"+a"(dest)::"memory","cc");
        MARK(94);
    }
    pano_ready=0;
'''
    assert needle in text;text=text.replace(needle,addition+needle,1)
    text=text.replace('const u16 *source = background_banks + pending_artwork_phase * BACKGROUND_BANK_TILES * 16;','const u16 *source=(const u16 *)pano_pattern_source;',1)
    old='''            const u16 *source = background_patches +
                ((u32)(pending_artwork_origin / 16) * 2 + pending_artwork) * BACKGROUND_PATCH_WORDS;'''
    assert old in text;text=text.replace(old,'            const u16 *source=pano_map_buffer();',1)
    old='            dma_artwork((u32)source, 0xa000 + BACKGROUND_PATCH_FIRST_ROW * 128, BACKGROUND_PATCH_WORDS * 2);'
    text=text.replace(old,'''            dma_cpu((u32)source,0xa000+BACKGROUND_PATCH_FIRST_ROW*128,BACKGROUND_PATCH_WORDS*2);''',1)
    at='/* VDP DMA wraps its source inside each 128KB bank.'
    cpu='''/* Work RAM has no SVP board DMA read delay. */
static void dma_cpu(u32 source,u16 destination,u16 bytes) {
    u16 words=bytes/2;source>>=1;
    CTRL=0x9300|(words&255);CTRL=0x9400|(words>>8);CTRL=0x9500|(source&255);
    CTRL=0x9600|((source>>8)&255);CTRL=0x9700|((source>>16)&127);
    L(0xc00004)=0x40000080|((u32)(destination&0x3fff)<<16)|(destination>>14);
    while(CTRL&2){}fifo();
}
'''
    assert at in text;text=text.replace(at,cpu+at,1)
    return text

def game(text):
    at='#include "genesis.h"'
    assert at in text;text=text.replace(at,at+'\nvoid video_bench_prepare(const Background *);\nu16 video_svp_available(void);',1)
    assert text.count('        raster_ready = 1;\n        MARK(12);')==1
    text=text.replace('        raster_ready = 1;\n        MARK(12);','        raster_ready = 1;\n        video_bench_prepare(raster_background);\n        MARK(12);',1)
    assert 'if (prepared && !raster_pending)'in text
    text=text.replace('if (prepared && !raster_pending)','if (prepared && !raster_pending && video_svp_available())',1)
    assert text.count('    pad = pad_read();')==1
    text=text.replace('    pad = pad_read();','    pad = pad_read();\n    MARK(102);',1)
    return text

def background(text,streams):
    # Raw art remains available to host references only. The target receives
    # compressed canonical words + reconstruction recipes, never native banks.
    for theme in streams:
        for kind in ['common','banks','maps','patches']:
            pattern=rf'(static const u16 menu_{kind}_{theme}\[\].*?= \{{.*?\n\}};)'
            text,n=re.subn(pattern,r'#ifndef __m68k__\n\1\n#endif /* native reference */',text,flags=re.S);assert n==(2 if kind=="patches"else 1),(kind,theme,n)
    for kind in ['common','banks','maps','patches']:
        pattern=rf'(static const u16 \*const {kind}\[\].*?\nconst u16 \*menu_background_{kind}\(void\).*?\}})'
        text,n=re.subn(pattern,r'#ifndef __m68k__\n\1\n#endif /* native reference */',text,flags=re.S);assert n==1,(kind,n)
    lines=[]
    for theme,data in streams.items():
        import struct
        words=struct.unpack('>'+str(len(data)//2)+'H',data)
        lines.append('static const u16 pano_'+theme+'[]={'+','.join(map(str,words))+'};')
    lines.append('static const u16 *const pano_sources[]={'+','.join('pano_'+t for t in streams)+'};')
    lines.append('const u16 *menu_panorama_source(void){return pano_sources[editor_custom_active?editor_custom_horizon:theme[menu_track_index]];}')
    return text+'\n'+'\n'.join(lines)+'\n'
