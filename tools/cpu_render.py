"""Opted-in CPU scene/fallback acceleration; historical controls stay intact."""
import json
import re
import struct
import subprocess
from project_paths import ROOT
from vehicle_render import change


def prepare(directory):
    (directory/'cpu-render.json').write_text(json.dumps(dict(format='stunts-cpu-render-v1',
        visible_lines=True,viewport_lines=True,cardinal_view_products=True,cone_accept=True,variant_stride=True,
        wheel_owner_map=True,wheel_owner_pose_cache=True,fixed_line_clipping=True),indent=2)+'\n')


def geometry(text):
    text=change(text,'static u16 clip_screen(',CLIP_LINE+'\nstatic u16 clip_screen(')
    start=text.index('            } else { /* Liang-Barsky-style endpoint clipping, four half planes. */')
    end=text.index('\n            if (!n)',start)
    return text[:start]+'''            } else {
                n=cpu_clip_line(p);
            }'''+text[end:]


CLIP_LINE='''/* Exact four-plane endpoint clipping. Specializing the axis/bound
   removes Point-by-value and long-coordinate setup from each identity plane.
   Keep the original plane order and signed-word interpolation, including its
   wrapped diagnostic behavior. No geometric approximation or early hull test. */
static __inline__ __attribute__((always_inline)) u16 cpu_clip_plane(
    Point *p,u16 axis,s16 bound,u16 greater) {
    s16 av=axis?p[0].y:p[0].x,bv=axis?p[1].y:p[1].x;
    u16 ai=greater?av>=bound:av<=bound,bi=greater?bv>=bound:bv<=bound;
    if(!ai && !bi)return 0;
    if(ai!=bi) {
        u16 v=ai?1:0;
        Point a=p[0],b=p[1];
        if(axis) {
            p[v].y=bound;
            p[v].x=interpolate(a.x,b.x,(s16)(bound-av),(s16)(bv-av));
        } else {
            p[v].x=bound;
            p[v].y=interpolate(a.y,b.y,(s16)(bound-av),(s16)(bv-av));
        }
    }
    return 2;
}
static __attribute__((noinline)) u16 cpu_clip_line(Point *p) {
    if(!cpu_clip_plane(p,0,0,1))return 0;
    if(!cpu_clip_plane(p,0,VIEW_W-1,0))return 0;
    if(!cpu_clip_plane(p,1,0,1))return 0;
    return cpu_clip_plane(p,1,VIEW_H-1,0);
}
'''


def scene(text):
    text=change(text,'static Tile tiles[23];','static Tile tiles[23];\n'+OWNER_MAP)
    text=change(text,'    build_tile_templates();','    build_tile_templates();\n    cpu_owner_build(sector);')
    start=text.index('static __attribute__((noinline)) void wheel_ownership(')
    end=text.index('#else /* SCENE_CPU_REFERENCE */',start)
    old='''        for (s16 i = 22; i > best; i--)
            if (tiles[i].marker != 2 &&
                c == (camera.position.x >> 10) + track_lookahead[sector][i][0] &&
                r == (camera.position.z >> 10) - track_lookahead[sector][i][1]) {
                best = i;
                car_c = c;
                car_r = r;
            }'''
    new='''#ifndef SCENE_NO_GRID_CACHE
        s16 dc=c-(camera.position.x>>10),dr=r-(camera.position.z>>10);
        if(dc>=-4 && dc<=4 && dr>=-4 && dr<=4) {
            s16 candidate=cpu_owner[(dc+4)*16+dr+4];
            if(candidate>best) {best=candidate;car_c=c;car_r=r;}
        }
#else
'''+old+'''
#endif'''
    text=text[:start]+change(text[start:end],old,new)+text[end:]
    start=text.index('static __attribute__((noinline)) void wheel_ownership(')
    end=text.index('#else /* SCENE_CPU_REFERENCE */',start)
    body=text[start:end]
    body=change(body,'''    s16 rotation[9], car_c = -1, car_r = -1, best = -1, bias = 0;
    geometry_rotation(rotation, -pose->angles.x, -pose->angles.y, -pose->angles.z);''','''    if(pose->crash==2){*out_c=-1;*out_r=-1;*out_bias=0;return;}
    CpuOwnerPose *cached=cpu_owner_pose(pose,wheel_coords);
    const s16 *rotation=cached->rotation;
    s16 car_c=-1,car_r=-1,best=-1,bias=0;''')
    body=change(body,'''        const Vec3 *p = wheel_coords + w;
        s16 wx =
            product(p->x, rotation[0]) + product(p->y, rotation[1]) + product(p->z, rotation[2]);
        s16 wz =
            product(p->x, rotation[6]) + product(p->y, rotation[7]) + product(p->z, rotation[8]);''','''        s16 wx=cached->offsets[w][0],wz=cached->offsets[w][1];''')
    text=text[:start]+OWNER_POSE+body+text[end:]
    text=change(text,'''    v->forward = product(dx, sy) + product(dz, cy);
    v->x = product(dx, cy) - product(dz, sy);''','''    if (!(camera.yaw&255)) {
        switch((camera.yaw>>8)&3) {
        case 0:v->forward=dz;v->x=dx;break;
        case 1:v->forward=dx;v->x=(s16)-dz;break;
        case 2:v->forward=(s16)-dz;v->x=(s16)-dx;break;
        default:v->forward=(s16)-dx;v->x=dz;break;
        }
    } else {
        v->forward=product(dx,sy)+product(dz,cy);
        v->x=product(dx,cy)-product(dz,sy);
    }''')
    # The original integer promotions/wrap remain before the s32 cast. A
    # nonpositive left side cannot exceed a nonnegative right side. Retain
    # the comparison when depth/radius arithmetic produces a negative RHS.
    for axis,width in [('x','cull_width'),('x','128'),('y','cull_height'),('y','80')]:
        term=f'(({axis} < 0 ? -{axis} : {axis}) - radius)'
        old=f'if ((s32){term} * 168 > (s32)(z + radius) * {width})'
        new=f'if (({term} > 0 || (z + radius) < 0) && (s32){term} * 168 > (s32)(z + radius) * {width})'
        text=change(text,old,new)
    text=change(text,'    object_count = scene_overflow = 0;','''    object_count = scene_overflow = 0;
    const u16 cpu_phase_offset=((tick>>3)&1)*sizeof(Instance);''')
    return change(text,'''    u16 variant = (high ? 2 : 0) | ((tick >> 3) & 1);
        const Instance *road = g->road + variant, *overlay = g->overlay + variant;''','''    u16 offset=cpu_phase_offset+(high?2*sizeof(Instance):0);
        const Instance *road=(const Instance*)((const u8*)g->road+offset);
        const Instance *overlay=(const Instance*)((const u8*)g->overlay+offset);''')


OWNER_MAP='''#ifndef SCENE_NO_GRID_CACHE
/* Exact inverse of the original 23-cell ownership walk, including marked
   continuation cells. Ascending writes retain the largest matching index.
   Rebuild with the existing grid cache lifecycle and original lookahead table. */
static s8 cpu_owner[9*16];
static void cpu_owner_build(u16 sector) {
    for(u16 i=0;i<9*16;i++)cpu_owner[i]=-1;
    for(u16 i=0;i<23;i++)if(tiles[i].marker!=2) {
        s16 dc=track_lookahead[sector][i][0],dr=-track_lookahead[sector][i][1];
        cpu_owner[(dc+4)*16+dr+4]=i;
    }
}
#endif
'''

OWNER_POSE='''/* Cache only the exact orientation/local-wheel products. World
   position, fractional motion, camera, tile ownership and bias stay live. */
typedef struct {Vec3 angles;u16 coords[12];s16 rotation[9],offsets[4][2];u16 valid;} CpuOwnerPose;
_Static_assert(sizeof(Vec3)==12*sizeof(u16)/4,"Wheel-coordinate cache requires packed Vec3 words");
static CpuOwnerPose cpu_owner_poses[2];
static u16 cpu_owner_next;
static __attribute__((noinline)) CpuOwnerPose *cpu_owner_pose(
    const TrackPose *pose,const Vec3 *coords) {
    const u16 *words=(const u16*)coords;
    for(u16 i=0;i<2;i++) {
        CpuOwnerPose *p=cpu_owner_poses+i;
        if(!p->valid || p->angles.x!=pose->angles.x || p->angles.y!=pose->angles.y ||
           p->angles.z!=pose->angles.z)continue;
        u16 k;for(k=0;k<12;k++)if(p->coords[k]!=words[k])break;
        if(k==12){cpu_owner_next=i^1;return p;}
    }
    CpuOwnerPose *p=cpu_owner_poses+cpu_owner_next;cpu_owner_next^=1;
    p->angles=pose->angles;
    for(u16 k=0;k<12;k++)p->coords[k]=words[k];
    geometry_rotation(p->rotation,-pose->angles.x,-pose->angles.y,-pose->angles.z);
    for(u16 w=0;w<4;w++) {
        const Vec3 *v=coords+w;const s16 *r=p->rotation;
        p->offsets[w][0]=product(v->x,r[0])+product(v->y,r[1])+product(v->z,r[2]);
        p->offsets[w][1]=product(v->x,r[6])+product(v->y,r[7])+product(v->z,r[8]);
    }
    p->valid=1;return p;
}
'''


def install(rom,directory):
    """Projected lines share the original geometry record/child emitter.

    Near-plane, domain and unsupported cases retain CPU fallback.
    No additional IRAM or memory overlay transfers are required.
    """
    from svp_kernels import sources
    from geometry_pipeline import direct_ram
    directory.mkdir(parents=True,exist_ok=True)
    def assemble(name,text):
        src=directory/(name+'.svp');dst=directory/(name+'.bin');src.write_text(text)
        result=subprocess.run([ROOT/'.cache/tooling/ssp16asm/release/ssp16asm',src,dst],cwd=ROOT,
                              check=True,capture_output=True,text=True)
        assert 'Application error'not in result.stdout,result.stdout
        return dst.read_bytes(),{k:int(v,16)for k,v in re.findall(r'(?m)^(\w+) -> ([0-9A-Fa-f]+)$',result.stdout)}
    _,labels=assemble('geometry-labels',sources()['geometry'])
    # The existing non-triangle dispatch enters the quad helper. Replace only
    # its non-quad fallback destination; all original IRAM words remain exact.
    assert struct.unpack_from('>H',rom,0xa802*2)[0]==labels['fallback']
    struct.pack_into('>H',rom,0xa802*2,0xb700)
    source=LINE
    for token,name in [('FALLBACK','fallback'),('ERROR','face_error'),('EMIT_RECORD','emit_record'),('REJECT','reject')]:
        source=source.replace(token,f'{labels[name]:04x}')
    data,symbols=assemble('visible-lines',direct_ram(source)[0])
    assert symbols['visible_line_end']<0xb900
    assert not any(rom[0x16e00:len(data)]),'Visible-line helper overlaps existing program ROM'
    rom[0x16e00:len(data)]=data[0x16e00:]
    return dict(visible_line_rom_range=[0xb700,len(data)//2],quad_fallback_operand=0xa802,
                original_geometry_iram_unchanged=True)


LINE='''org b700
visible_line:
    cmpi 02
    bra z=0, FALLBACK
    ld ext7, 0000
    ld a, 0000
    ld B[46], a
    ld a, ffff
    ld B[47], a
    ld r5, 43
    ld r6, 60
visible_line_vertex:
    ld a, (r5+)
    ld r4, 14
    add a, (r4)
    addi 03
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld (r6+), ext2
    ld (r6+), ext2
    ld a, ext2
    ld x, a
    ld r4, 46
    or a, (r4)
    ld (r4), a
    ld a, x
    ld r4, 47
    and a, (r4)
    ld (r4), a
    ld a, r5
    cmpi 45
    bra z=0, @visible_line_vertex
    ld r4, 46
    ld a, (r4)
    andi 40
    bra z=0, FALLBACK
    ld r4, 47
    ld a, (r4)
    cmpi 00
    bra z=0, REJECT
    ld r4, 46
    ld a, (r4)
    andi 20
    bra z=0, REJECT
    ld a, (r4)
    andi a, ff90
    bra z=0, FALLBACK
    # Most lines are completely visible. Keep that path short.
    ld r4, 60
    ld a, (r4+)
    cmpi 00
    bra n=1, @visible_line_clip
    cmpi a, 0100
    bra n=0, @visible_line_clip
    ld a, (r4+)
    cmpi 00
    bra n=1, @visible_line_clip
    cmpi a, 00a0
    bra n=0, @visible_line_clip
    ld a, (r4+)
    cmpi 00
    bra n=1, @visible_line_clip
    cmpi a, 0100
    bra n=0, @visible_line_clip
    ld a, (r4)
    cmpi 00
    bra n=1, @visible_line_clip
    cmpi a, 00a0
    bra n=0, @visible_line_clip
    bra always, @visible_line_points_ready
visible_line_clip:
    # This domain bounds every subtraction/product exactly as in the CPU's
    # projected-coordinate path. Wider diagnostic inputs retain CPU fallback.
    ld r4, 60
    ld r0, 60
    ld x, 0004
visible_line_domain:
    ld a, (r4+)
    cmpi a, c000
    bra n=1, FALLBACK
    cmpi a, 4000
    bra n=0, FALLBACK
    ld (r0+), a
    ld a, x
    subi 01
    ld x, a
    bra z=0, @visible_line_domain
    ld a, 0000
    ld B[50], a
visible_line_plane:
    ld r4, 50
    ld a, (r4)
    mod always, shr
    andi a, ffff
    ld B[c0], a
    ld x, a
    ld a, 0000
    ld B[c1], a
    ld r4, 50
    ld a, (r4)
    andi 01
    bra z=1, @visible_line_bound
    ld a, x
    cmpi 00
    bra z=0, @visible_line_bottom
    ld a, 00ff
    bra always, @visible_line_set_bound
visible_line_bottom:
    ld a, 009f
visible_line_set_bound:
    ld B[c1], a
visible_line_bound:
    ld r4, c0
    ld a, (r4)
    addi 60
    ld r0, a
    call always, @visible_line_inside
    ld B[c7], a
    ld r4, c0
    ld a, (r4)
    addi 62
    ld r0, a
    call always, @visible_line_inside
    ld B[c8], a
    ld x, a
    ld r4, c7
    or a, (r4)
    bra z=1, REJECT
    ld a, x
    cmp a, (r4)
    bra z=1, @visible_line_next_plane
    ld a, (r4)
    mod always, shl
    addi 60
    ld r2, a
    ld r0, 60
    ld r4, c3
    ld a, (r0+)
    ld (r4+), a
    ld a, (r0+)
    ld (r4+), a
    ld a, (r0+)
    ld (r4+), a
    ld a, (r0)
    ld (r4), a
    ld a, 0000
    ld B[cc], a
    call always, 00c6
visible_line_next_plane:
    ld ext7, 0000
    ld r4, 50
    ld a, (r4)
    addi 01
    ld (r4), a
    cmpi 04
    bra z=0, @visible_line_plane
    ld r0, 60
    ld r4, 60
    ld a, (r0+)
    ld (r4+), a
    ld a, (r0+)
    ld (r4+), a
    ld a, (r0+)
    ld (r4+), a
    ld a, (r0)
    ld (r4), a
visible_line_points_ready:
    ld r4, 60
    ld r5, 62
    ld a, (r4+)
    sub a, (r5+)
    mod n=1, neg
    ld x, a
    ld a, (r4)
    sub a, (r5)
    mod n=1, neg
    cmp a, x
    bra n=0, @visible_line_extent
    ld a, x
visible_line_extent:
    addi 01
    ld B[49], a
    # Preserve the original total-span overflow check before emitting data.
    ld x, a
    ld a, ffff
    sub a, x
    ld x, a
    ld r4, 26
    ld a, (r4)
    # The limit is >=ff00. A low-half counter always fits; otherwise both
    # operands are in the same signed half and subtraction cannot overflow.
    cmpi a, 8000
    bra n=1, @visible_line_spans_fit
    cmp a, x
    bra n=1, @visible_line_spans_fit
    bra z=0, FALLBACK
visible_line_spans_fit:
    ld r4, 15
    ld a, (r4)
    addi 06
    ld r4, 1a
    cmp a, (r4)
    bra n=1, @visible_line_command_fit
    bra z=0, ERROR
visible_line_command_fit:
    ld r4, 16
    ld a, (r4)
    addi 05
    ld r4, 19
    cmp a, (r4)
    bra n=1, @visible_line_record_fit
    bra z=0, ERROR
visible_line_record_fit:
    ld a, 0006
    ld B[4b], a
    ld r4, 25
    ld a, (r4)
    addi 01
    ld (r4), a
    ld r4, 41
    ld a, (r4)
    andi 04
    bra z=0, @visible_line_checker
    ld ext3, 0003
    bra always, @visible_line_emit
visible_line_checker:
    ld ext3, 0005
visible_line_emit:
    ld r4, 42
    ld ext3, (r4)
    ld r4, 60
    ld ext3, (r4+)
    ld ext3, (r4+)
    ld ext3, (r4+)
    ld ext3, (r4)
    bra always, EMIT_RECORD
visible_line_inside:
    ld a, (r0)
    ld x, a
    ld r4, 50
    ld a, (r4)
    andi 01
    bra z=1, @visible_line_lower
    ld r4, c1
    ld a, (r4)
    sub a, x
    bra always, @visible_line_inside_test
visible_line_lower:
    ld a, x
    ld r4, c1
    sub a, (r4)
visible_line_inside_test:
    cmpi 00
    bra n=1, @visible_line_outside
    ld a, 0001
    ret
visible_line_outside:
    ld a, 0000
    ret
visible_line_end:
    ret
'''
