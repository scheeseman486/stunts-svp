"""Exact general matrix-vector and shared collision math reductions.

No runtime caches or world/model exceptions. The recovered canonical source
remains unchanged; selected transforms live in the dedicated CPU source tree.
"""
import json
from project_paths import ROOT

def function(text,name):
    at=text.index(name+'(');start=text.rfind('\n',0,at)+1
    brace=text.index('{',at);depth=1;end=brace+1
    while depth:
        depth+=(text[end]=='{')-(text[end]=='}');end+=1
    return text[start:end]+'\n'

def axes(text):
    extra='''cmpi.w #16384,(%a1)
bne.w .Lvc_try_z
move.l 2(%a1),%d0
bne.w .Lvc_try_z
move.w 6(%a1),%d0
or.w 12(%a1),%d0
bne.w .Lvc_try_z
move.l %a2,%d0
sub.l %a1,%d0
addq.l #4,%d0
cmpi.l #22,%d0
bcs.w .Lvc_dense
move.w (%a0),(%a2)+
'''
    def product(matrix,vector,first):
        return f'move.w {matrix}(%a1),%d0\nmuls.w {vector}(%a0),%d0\nadd.l %d0,%d0\nadd.l %d0,%d0\nswap %d0\n'+('move.w %d0,%d1\n'if first else'add.w %d0,%d1\nmove.w %d1,(%a2)+\n')
    extra+=product(8,2,True)+product(14,4,False)+product(10,2,True)+product(16,4,False)
    extra+='''bra.w 7f
.Lvc_try_z:
cmpi.w #16384,16(%a1)
bne.w .Lvc_dense
move.l 10(%a1),%d0
bne.w .Lvc_dense
move.w 4(%a1),%d0
or.w 14(%a1),%d0
bne.w .Lvc_dense
move.l %a2,%d0
sub.l %a1,%d0
addq.l #4,%d0
cmpi.l #22,%d0
bcs.w .Lvc_dense
'''
    extra+=product(0,0,True)+product(6,2,False)+product(2,0,True)+product(8,2,False)
    extra+='move.w 4(%a0),(%a2)+\nbra.w 7f\n.Lvc_dense:\n'
    at='    "99:\\n"\n'
    assert text.count(at)==1
    return text.replace(at,at+''.join('    '+json.dumps(line+'\n')+'\n'for line in extra.splitlines()))

def wheel_batch(text):
    old=function(text,'rotate_wheel_offsets')
    product='''static __inline__ __attribute__((always_inline)) legacy_s16 vc_wheel_product(legacy_s16 a,legacy_s16 b) {
#ifdef __m68k__
    legacy_s32 value;
    __asm__("muls.w %2,%0\\n add.l %0,%0\\n add.l %0,%0\\n swap %0"
        : "=&d"(value):"0"((legacy_s32)a),"dm"(b):"cc");
    return (legacy_s16)value;
#else
    return (legacy_s16)(((legacy_s32)a*b)>>14);
#endif
}
'''
    begin=old.index('{')+1
    fast='''
    const legacy_s16 *m=rotation->vals;
    __UINTPTR_TYPE__ delta=(__UINTPTR_TYPE__)offsets-(__UINTPTR_TYPE__)rotation;
    if(delta+sizeof(*offsets)*PLAYER_PHYSICS_WHEEL_COUNT-1 >=
       sizeof(*rotation)+sizeof(*offsets)*PLAYER_PHYSICS_WHEEL_COUNT-1) {
        if(m[4]==16384 && !(m[1]|m[3]|m[5]|m[7])) {
            legacy_s16 a=m[0],b=m[6],c=m[2],d=m[8];
            if(a==16384 && d==16384 && !(b|c))return;
            for(legacy_u16 i=0;i<PLAYER_PHYSICS_WHEEL_COUNT;i++) {
                legacy_s16 x=offsets[i].x,z=offsets[i].z;
                offsets[i].x=(legacy_s16)(vc_wheel_product(a,x)+vc_wheel_product(b,z));
                offsets[i].z=(legacy_s16)(vc_wheel_product(c,x)+vc_wheel_product(d,z));
            }
            return;
        }
        if(m[0]==16384 && !(m[1]|m[2]|m[3]|m[6])) {
            legacy_s16 a=m[4],b=m[7],c=m[5],d=m[8];
            for(legacy_u16 i=0;i<PLAYER_PHYSICS_WHEEL_COUNT;i++) {
                legacy_s16 y=offsets[i].y,z=offsets[i].z;
                offsets[i].y=(legacy_s16)(vc_wheel_product(a,y)+vc_wheel_product(b,z));
                offsets[i].z=(legacy_s16)(vc_wheel_product(c,y)+vc_wheel_product(d,z));
            }
            return;
        }
    }
'''
    return text.replace(old,product+old[:begin]+fast+old[begin:])

def collision_math(text):
    old='legacy_s32 quotient = LEGACY_S32_DIV_OR_ZERO(sum, NORMAL_INNER_PRODUCT_SCALE);'
    assert text.count(old)==1
    text=text.replace(old,'legacy_s32 quotient = sum / NORMAL_INNER_PRODUCT_SCALE;')
    old=function(text,'multiply_and_scale')
    new='''legacy_s16 multiply_and_scale(legacy_s16 left,legacy_s16 right) {
#ifdef __m68k__
    legacy_s32 value;
    __asm__("muls.w %2,%0\\n add.l #8192,%0\\n add.l %0,%0\\n add.l %0,%0\\n swap %0"
        : "=&d"(value):"0"((legacy_s32)left),"dm"(right):"cc");
    return (legacy_s16)value;
#else
    return (legacy_s16)(((legacy_s32)left*right+8192)>>14);
#endif
}'''
    return text.replace(old,new)

PHYSICS_FILES=['math/math.c','stateply/stateply_motion.c']
def physics(name,text,settings):
    if name=='math/math.c' and settings.get('collision_math'):return collision_math(text)
    if name=='stateply/stateply_motion.c' and settings.get('wheel_batch'):return wheel_batch(text)
    return text

def prepare(directory,mode):
    marker=directory/'vector-contact.json';source=directory/'vector_math_68000.c'
    if mode=='reference':
        marker.unlink(missing_ok=True);source.unlink(missing_ok=True);return
    settings=dict(format='stunts-vector-contact-v1',mode=mode,
        matrix_axes=mode in ('axes','all'),wheel_batch=mode in ('wheels','all'),
        collision_math=mode in ('math','all'))
    if settings['matrix_axes']:source.write_text(axes((ROOT/'src/simulation/math_68000.c').read_text()))
    else:source.unlink(missing_ok=True)
    marker.write_text(json.dumps(settings,indent=2)+'\n')
