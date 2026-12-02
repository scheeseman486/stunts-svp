"""Seven-phase row gathering plus H32 partial-column correction before packing."""
import svp_horizon_adapter as base
background=base.background

FIXTURE=r'''
static const u16 pano_cadence=0;
const u16 pano_sequence_start=1;
static const u16 pano_phases[16]={0,1,2,3,4,5,6,0,6,5,4,3,2,1,0,3};
static void pano_force(const Background *background){
    u16 cadence=*(const volatile u16 *)&pano_cadence;if(!cadence)return;
    Background *b=(Background *)background;u16 tick=META[0],yaw=b->key[4],phase=3;
    if(cadence&0x4000){phase=cadence&7;yaw=(((u32)(tick%416)*32+12)/13)&1023;}
    else if(!(cadence&0x2000))phase=(cadence&0x8000)?3+(tick&1):pano_phases[(tick/(cadence&255))&15];
    background_update(b,1,yaw,16384,0,16384,((s16)phase-3)*2048,b->key[3]);
}
'''

EDGE=r'''
u16 video_bench_edge_needed(const Background *b){
    const volatile u16 *v=(const volatile u16 *)0x31f260UL;
    return b->detailed&&b->mode==7&&(b->scroll[0]&15)>v[1]&&v[2]>v[1]&&v[4]>v[3];
}
static void horizon_edge_pointer(volatile u16 *d,const u16 *p){
    u32 a=(u32)p>>1;d[0]=(a>>1)&32767;d[1]=0x0800|(a>>16);d[2]=a&1;
}
u16 video_bench_edge_submit(const Background *b,u16 pixel_base){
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
    for(u16 i=0;i<160;i++)*dest++=*source++;
    W(0x31f3fe)=0;W(0x31f240)=pixel_base/2;W(0x31f220)=1;
    MARK(120);return 0;
}
'''

def header(text,candidate):
    if not candidate:return text
    # Keep a single fine phase across scanlines; VDP column fetches move with it.
    text=text.replace('    s32 numerator = center - a * 124;',
        '    s16 heading=background_heading(out,yaw);u16 fine=heading&15;\n'
        '    if(fine&&(center-magnitude*140<0||center+magnitude*140>b*BACKGROUND_MAX_HORIZON))return;\n'
        '    s32 numerator = center + a*((s16)fine-124);',1)
    text=text.replace('(background_heading(out, yaw) + 8) * b','(heading-(s16)fine+8)*b',1)
    text=text.replace('out->scroll[y] = (q * 16) & BACKGROUND_MAP_MASK;','out->scroll[y] = (q*16+fine)&BACKGROUND_MAP_MASK;',1)
    old='    s16 source_y = (y + BACKGROUND_SCREEN_TOP + background->vertical[x / 16]) & 511;'
    new='''    u16 f=(background->mode&4)?background->scroll[y]&15:0;
    s16 vertical=background->vertical[f&&x<f?0:(x-f)/16];
    if(f&&x<f){s32 a=background->key[0],b=background->key[1],n=80*b-(s32)background->key[2]*background->key[3]+a*((s16)f-140),q=n/b;if(n-q*b<0)q--;vertical=BACKGROUND_DETAIL_HORIZON-BACKGROUND_SCREEN_TOP-q;}
    s16 source_y=(y+BACKGROUND_SCREEN_TOP+vertical)&511;'''
    assert old in text;text=text.replace(old,new,1)
    return text

def genesis(text,candidate,map_offset):
    text=base.genesis(text,True,map_offset)
    text=text.replace('MARK(95);pano_force(background);','MARK(95);',1)
    # A previous pattern DMA may satisfy this miss during a nonblocking retry.
    # Snapshot residency and its producer together; do not produce an unused
    # result after the IRQ has already populated the desired cache slot.
    text=text.replace('    if(horizon_state==3) {','''    if(horizon_state==3) {
        u16 mask=interrupt_mask(),producer=upload_state==4;
        horizon_pixels_needed=artwork_phase[horizon_bank]!=horizon_phase;
        interrupt_restore(mask);''',1)
    text=text.replace('if(upload_state==4){MARK(98);return 0;}','if(producer){MARK(98);return 0;}',1)

    start=text.index('/* Test fixture:');end=text.index('static u16 horizon_map_origins',start)
    text=text[:start]+FIXTURE+'\n'+text[end:]
    text=text.replace('(++horizon_sequence)&4095','(++horizon_sequence)&2047')
    text+='\nvoid video_bench_frame(const Background *b){pano_force(b);}\n'
    text+=EDGE if candidate else '''
u16 video_bench_edge_needed(const Background *b){(void)b;return 0;}
u16 video_bench_edge_submit(const Background *b,u16 base){(void)b;(void)base;return 0;}
'''
    return text

def game(text):
    text=base.game(text)
    text=text.replace('= FRAME_SEQUENCE_START;','= *(const volatile u16 *)&pano_sequence_start;')
    text=text.replace('u16 video_bench_pending(void);','u16 video_bench_pending(void);\nvoid video_bench_frame(const Background *);\nu16 video_bench_edge_needed(const Background *);\nu16 video_bench_edge_submit(const Background *,u16);\nextern const u16 pano_sequence_start;',1)
    text=text.replace('raster_ready, horizon_ready;','raster_ready, horizon_ready, raster_edge;',1)
    text=text.replace('    MARK(11);\n    raster_background = stats.background;',
        '    video_bench_frame(stats.background);raster_edge=video_bench_edge_needed(stats.background);\n'
        '    u16 wire_sequence=(seq&2047)|(raster_edge?2048:0);W(0x312000)=wire_sequence;\n'
        '    if(raster_edge)(void)video_bench_edge_submit(stats.background,META[2]);\n'
        '    MARK(11);\n    raster_background = stats.background;',1)
    text=text.replace('    raster_sequence = seq;','    raster_sequence = wire_sequence;',1).replace('    XST = seq;\n}','    XST = wire_sequence;\n}',1)
    text=text.replace('        raster_ready = 1;\n        MARK(12);',
        '        if(raster_edge){raster_edge=0;if(W(0x31f3fe)!=0x4546){RESULT=0x4641494c;MARK(255);for(;;){}}MARK(121);}\n'
        '        raster_ready = 1;\n        MARK(12);',1)
    return text
