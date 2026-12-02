"""Accepted native-horizon source format, fine H-scroll and shared-SVP runtime.

The code derives from the qualified seven-phase/H32 adapters. No forced pose,
phase cadence, test sequence initializer or per-frame test hook is emitted.
"""
import re,struct,json,hashlib,subprocess
from pathlib import Path
from project_paths import ROOT
from svp_horizon_source import generate
from rom_layout import BANKS, HORIZON_START, HORIZON_END, svp_program_word

THEMES=['DESERT','TROPICAL','ALPINE','CITY','COUNTRY']
KERNEL_START=HORIZON_START
SLOTS_START=HORIZON_END-8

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
u16 horizon_prepare(const Background *background) {
    volatile u16 *cfg=(volatile u16 *)0x31f3c0UL;
    if(!horizon_state) {
        MARK(95);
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
        u16 mask=interrupt_mask(),producer=upload_state==4;
        horizon_pixels_needed=artwork_phase[horizon_bank]!=horizon_phase;
        interrupt_restore(mask);
        if(!horizon_pixels_needed){horizon_state=2;return 1;}
        /* Nonblocking retry protects the previous producer. It never prevents
           geometry/raster of this already submitted frame from running. */
        if(producer){MARK(98);return 0;}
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
        horizon_request=0x3000|((++horizon_sequence)&2047);(void)STATUS;MARK(96);XST=horizon_request;horizon_state=1;return 0;
    }
    if(horizon_state==1) {
        if(!(STATUS&1))return 0;
        if(XST!=horizon_request||cfg[0]!=0x4854)horizon_fail();
        MARK(97);horizon_state=2;
    }
    return 1;
}
u16 horizon_pending(void){return horizon_state==1||horizon_state==3;}
static void horizon_prepare_map(void) {
    if(horizon_map_origins[horizon_bank]!=horizon_origin) {
        const u16 *recipe=horizon_recipe();
        u16 *dest=horizon_map(horizon_bank);
        u16 origin=horizon_origin/8,base=81+horizon_bank*119;
        for(u16 row=0;row<5;row++,recipe+=52,dest+=64) {
            /* Decode each rotated row once. The VDP window repeats its first
               12 names because the texture is 52 tiles wide. */
            u16 x=0;
            for(u16 col=origin;col<52;col++) {
                u16 name=recipe[col];
                dest[x++]=name&0x8000?background_tile_address(base+(name&32767))/32:name;
            }
            for(u16 col=0;col<origin;col++) {
                u16 name=recipe[col];
                dest[x++]=name&0x8000?background_tile_address(base+(name&32767))/32:name;
            }
            for(u16 col=0;col<12;col++)dest[52+col]=dest[col];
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

EDGE=r'''
u16 horizon_edge_needed(const Background *b){
    const volatile u16 *v=(const volatile u16 *)0x31f260UL;
    return b->detailed&&b->mode==7&&(b->scroll[0]&15)>v[1]&&v[2]>v[1]&&v[4]>v[3];
}
static void horizon_edge_pointer(volatile u16 *d,const u16 *p){
    u32 a=(u32)p>>1;d[0]=(a>>1)&32767;d[1]=0x0800|(a>>16);d[2]=a&1;
}
u16 horizon_edge_submit(const Background *b,u16 pixel_base){
    volatile u16 *d=(volatile u16 *)0x30b400UL,*v=(volatile u16 *)0x31f260UL;
    u16 fine=b->scroll[0]&15; s32 a=b->key[0],den=b->key[1];
    s32 n=80*den-(s32)b->key[2]*b->key[3]+a*((s16)fine-140),q=n/den;
    if(n-q*den<0)q--;
    d[0]=0x4544;d[1]=pixel_base/2;d[2]=fine;d[3]=b->phase;d[4]=b->origin;d[5]=32-q;
    horizon_edge_pointer(d+6,horizon_pixels());horizon_edge_pointer(d+9,horizon_common());
    horizon_edge_pointer(d+12,horizon_groups());horizon_edge_pointer(d+15,horizon_recipe());
    d[18]=v[1]/4;d[19]=(fine+3)/4;d[20]=v[3];d[21]=v[4];
    d[22]=(fine&3)?(u16)(65535UL<<(16-(fine&3)*4)):65535;d[23]=(-fine)&3;
    for(u16 i=0;i<4;i++)d[24+i]=b->key[i];d[28]=BACKGROUND_SCREEN_TOP;d[29]=b->mode;d[30]=d[31]=0;
    const u16 *source=b->scroll;volatile u16 *dest=d+32;
    /* Both buffers are word-aligned on the 68000. Copy pairs of scroll
       words to the SVP in an unrolled burst before handing off the job. */
    for(u16 i=0;i<BACKGROUND_LINES/16;i++) {
        __asm__ volatile(".rept 8\n move.l (%0)+,(%1)+\n .endr"
                         : "+a"(source),"+a"(dest)::"memory","cc");
    }
    W(0x31f3fe)=0;W(0x31f240)=pixel_base/2;W(0x31f220)=1;
    MARK(120);return 0;
}
'''

def header(text):
    # Keep a single fine phase across scanlines; VDP column fetches move with it.
    text=text.replace('    s32 numerator = center - a * 124;',
        '    s16 heading=background_heading(out,yaw);u16 fine=heading&15;\n'
        '    /* Near the pitch limit, keep scenery with the aligned column\n'
        '       fetches supported by the narrow footprint above. */\n'
        '    if(center-magnitude*140<0||center+magnitude*140>b*BACKGROUND_MAX_HORIZON)fine=0;\n'
        '    s32 numerator = center + a*((s16)fine-124);',1)
    text=text.replace('(background_heading(out, yaw) + 8) * b','((heading&~15)+8)*b',1)
    text=text.replace('out->scroll[y] = (q * 16) & BACKGROUND_MAP_MASK;','out->scroll[y] = (q*16+fine)&BACKGROUND_MAP_MASK;',1)
    old='    s16 source_y = (y + BACKGROUND_SCREEN_TOP + background->vertical[x / 16]) & 511;'
    new='''    u16 f=(background->mode&4)?background->scroll[y]&15:0;
    s16 vertical=background->vertical[f&&x<f?0:(x-f)/16];
    if(f&&x<f){s32 a=background->key[0],b=background->key[1],n=80*b-(s32)background->key[2]*background->key[3]+a*((s16)f-140),q=n/b;if(n-q*b<0)q--;vertical=BACKGROUND_DETAIL_HORIZON-BACKGROUND_SCREEN_TOP-q;}
    s16 source_y=(y+BACKGROUND_SCREEN_TOP+vertical)&511;'''
    assert old in text;text=text.replace(old,new,1)
    return text

def genesis(text):
    text=text.replace('#include "genesis.h"','#include "genesis.h"\n#include "editor_renderer.h"\n#include "editor_track.h"\nconst u16 *menu_horizon_source(void);',1)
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
    text=text.replace('void video_pipeline_start(void) {',HELPERS.replace('HORIZON_MAP_OFFSET','EDITOR_DRIVING_SCRATCH_OFFSET')+'\nvoid video_pipeline_start(void) {',1)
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
    return text+EDGE

def game_base(text):
    text=text.replace('#include "genesis.h"','#include "genesis.h"\nu16 horizon_prepare(const Background *);\nu16 horizon_pending(void);',1)
    text=text.replace('static u16 raster_sequence, raster_pending, raster_ready;','static u16 raster_sequence, raster_pending, raster_ready, horizon_ready;',1)
    text=text.replace('    raster_ready = 0;','    raster_ready = 0;horizon_ready=0;',1)
    needle='    if (raster_ready && video_available()) {'
    assert needle in text;text=text.replace(needle,'''    if(raster_ready&&!horizon_ready){horizon_ready=horizon_prepare(raster_background);if(!horizon_ready)return;}
'''+needle,1)
    text=text.replace('    if (line < 192 || line >= 224)','    if (!horizon_pending() && (line < 192 || line >= 224))',1)
    assert text.count('    pad = pad_read();')==1;text=text.replace('    pad = pad_read();','    pad = pad_read();\n    MARK(102);',1)
    return text

def game(text):
    text=game_base(text)
    text=text.replace('u16 horizon_pending(void);','u16 horizon_pending(void);\nu16 horizon_edge_needed(const Background *);\nu16 horizon_edge_submit(const Background *,u16);',1)
    text=text.replace('raster_ready, horizon_ready;','raster_ready, horizon_ready, raster_edge;',1)
    text=text.replace('    MARK(11);\n    raster_background = stats.background;',
        '    raster_edge=horizon_edge_needed(stats.background);\n'
        '    u16 wire_sequence=(seq&2047)|(raster_edge?2048:0);W(0x312000)=wire_sequence;\n'
        '    if(raster_edge)(void)horizon_edge_submit(stats.background,META[2]);\n'
        '    MARK(11);\n    raster_background = stats.background;',1)
    text=text.replace('    raster_sequence = seq;','    raster_sequence = wire_sequence;',1).replace('    XST = seq;\n}','    XST = wire_sequence;\n}',1)
    text=text.replace('        raster_ready = 1;\n        MARK(12);',
        '        if(raster_edge){raster_edge=0;if(W(0x31f3fe)!=0x4546){RESULT=0x4641494c;MARK(255);for(;;){}}MARK(121);}\n'
        '        raster_ready = 1;\n        MARK(12);',1)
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
        # Keep the streams in the single 128 KiB linker bank. CPU text
        # growth must never push a stream across the SVP bank boundary.
        text+='\nstatic const u16 horizon_'+theme+'[] __attribute__((aligned(4),section(".rom_extra_mid.horizon")))={'+','.join(map(str,values))+'};\n'
    text+='static const u16 *const horizon_sources[]={'+','.join('horizon_'+t for t in sources)+'};\n'
    return text+'const u16 *menu_horizon_source(void){return horizon_sources[editor_custom_active?editor_custom_horizon:theme[menu_track_index]];}\n'


def prepare(catalog):
    streams={};metadata={}
    for theme in THEMES:
        folder=catalog/('background-'+theme);stream,info=generate(folder)
        assert all((v>>4)and(v&15)for v in stream[16:16+info['unique_tiles']*32])
        (folder/'horizon-source.bin').write_bytes(stream)
        streams[theme]=stream;metadata[theme]=info
    for name,fn in [('menu_genesis.c',genesis),('menu_game.c',game),('cockpit_background.h',header)]:
        path=catalog/name;path.write_text(fn(path.read_text()))
    path=catalog/'menu_background.c';path.write_text(background(path.read_text(),streams))
    emitted=(catalog/'menu_genesis.c').read_text()+(catalog/'menu_game.c').read_text()
    assert not any(n in emitted for n in ['pano_cadence','pano_force','pano_sequence_start','horizon_frame('])
    (catalog/'horizon-runtime.json').write_text(json.dumps(dict(format='svp-native-horizon-v1',source_bytes=sum(len(x)for x in streams.values()),themes=metadata,phases=7,fine_scroll_pixels=1,worker_rom_start=KERNEL_START,worker_protected_end=HORIZON_END,map_stage_bytes=1280,untilted_horizon_svp_work=0),indent=2)+'\n')


def validate_linked(path,catalog):
    from editor_baked_validation import symbols
    syms=symbols(Path(path));meta=json.loads((catalog/'horizon-runtime.json').read_text())
    assert meta['format']=='svp-native-horizon-v1'
    assert not any(n.startswith(('menu_common_','menu_banks_','menu_maps_','menu_patches_'))for n in syms)
    assert not any(n in syms for n in ['pano_cadence','pano_force','pano_sequence_start'])
    for theme in THEMES:
        item=syms['horizon_'+theme];assert item['bytes']==meta['themes'][theme]['source_bytes']
        a=item['address'];assert a//0x20000==(a+item['bytes']-1)//0x20000,(theme,'source crosses SVP ROM bank')
    return meta


def install(rom,game):
    from svp_horizon_fine_bench import install as original_install
    # Compile the accepted worker; only its ROM load address and four-word
    # wheel slot directory move. IRAM instructions/entry addresses are retained.
    dest=game/'horizon-kernels';dest.mkdir(exist_ok=True)
    source=ROOT/'src/svp/horizon.svp';binary=dest/'horizon.bin'
    result=subprocess.run([str(ROOT/'.cache/tooling/ssp16asm/release/ssp16asm'),str(source),str(binary)],check=True,text=True,capture_output=True)
    assert 'Application error'not in result.stdout,result.stdout
    (dest/'assembly.log').write_text(result.stdout+result.stderr)
    labels={k:int(v,16)for k,v in re.findall(r'(?m)^(\w+) -> ([0-9A-Fa-f]+)$',result.stdout)}
    kernel=bytearray(binary.read_bytes());at=(labels['edge_patch_shift']+1)*2
    assert struct.unpack_from('>H',kernel,at)[0]==0
    struct.pack_into('>H',kernel,at,0x8000+labels['edge_shift']+1)
    size=(labels['horizon_end']+1)*2
    worker_word=svp_program_word(KERNEL_START,size)
    slot_word=svp_program_word(SLOTS_START,8)
    assert KERNEL_START+size<=SLOTS_START
    assert all(end<=KERNEL_START or start>=HORIZON_END for start,end in BANKS.values()), 'Horizon reservation overlaps a linker bank'
    assert not any(rom[KERNEL_START:HORIZON_END]), 'Horizon reservation is occupied'
    edge_load=labels['edge_worker_load']*2
    assert struct.unpack_from('>3H',kernel,edge_load)==(0x0830,0,0x0ffd)
    struct.pack_into('>H',kernel,edge_load+2,worker_word)
    binary.write_bytes(kernel);(dest/'labels.json').write_text(json.dumps(labels,indent=2)+'\n')
    patched,code=original_install(rom,kernel,labels,KERNEL_START,SLOTS_START)
    rom[:]=patched
    region=rom[0xc80:0xd00];needle=struct.pack('>H',0xf000);at=region.index(needle)+0xc80;assert region.count(needle)==1
    struct.pack_into('>H',rom,at,0xf800);struct.pack_into('>H',rom,at+4,labels['edge_raster_hook'])
    from svp_horizon_fine_bench import relocate
    rom[:],relocation=relocate(rom,game,slot_word)
    code.update(relocation,worker_rom_start=KERNEL_START,worker_rom_end=KERNEL_START+size,wheel_slot_rom_start=SLOTS_START,ordinary_dispatch_added_instructions=0)
    return code
