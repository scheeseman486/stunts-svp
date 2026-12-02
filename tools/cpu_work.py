"""Exact CPU work reductions; reference compilation keeps the original bodies."""
import json
from vehicle_render import change

SINGLE_AXIS='''    /* The live routine already removes identity products. Avoid its generic
       three-axis array/loop for the common one-axis and all-zero cases,
       preserving its exact static writes and returned storage address. */
    if(!((x|z)&1023)) {
        if(y&1023){mat_rot_y(axis,y);return axis;}
        static const struct MATRIX identity={.vals={16384,0,0,0,16384,0,0,0,16384}};
        result=identity;return &result;
    }
    if(!((y|z)&1023)){mat_rot_x(axis,x);return axis;}
    if(!((x|y)&1023)){mat_rot_z(axis,z);return axis;}
'''


# Constructor layouts in X, Y, Z order.
ROTATION_PATTERNS = [
    {0: 1, 4: 2, 5: 2, 7: 2, 8: 2},
    {0: 2, 2: 2, 4: 1, 6: 2, 8: 2},
    {0: 2, 1: 2, 3: 2, 4: 2, 8: 1},
]

def rotation_helpers():
    """Known-axis composition, retaining mat_multiply's actual raw indices.

    Pattern 1 is exactly +16384, 2 is a stored word; absent entries are zero.
    Keep each surviving Q14 truncation and the original output/store order.
    The first two axes need four products; a general matrix plus the final
    Y/Z axis needs twelve, instead of 27 per generic multiply. No cache.
    """
    def term(a,b,i,j):
        x,y=a.get(i,0),b.get(j,0)
        if not x or not y:return None
        if x==1:return f'b[{j}]'
        if y==1:return f'a[{i}]'
        return f'cpu_rotation_product(a[{i}],b[{j}])'
    def assignments(a,b):
        lines=[]
        # Match the recovered routine literally: output[group*3+item] is
        # sum(first[group*3+k] * second[item+3*k]), with per-term Q14.
        for group in range(3):
            for item in range(3):
                terms=[v for k in range(3)if(v:=term(a,b,group*3+k,item+3*k))]
                lines.append(f'        d[{group*3+item}]=(legacy_s16)('+(' + '.join(terms)if terms else'0')+');')
        return '\n'.join(lines)
    HELPERS='''static __inline__ legacy_s16 cpu_rotation_product(legacy_s16 a,legacy_s16 b) {
    #ifdef __m68k__
        legacy_s32 value;
        __asm__("muls.w %2,%0\\n add.l %0,%0\\n add.l %0,%0\\n swap %0"
                : "=&d"(value):"0"((legacy_s32)a),"dm"(b):"cc");
        return (legacy_s16)value;
    #else
        return (legacy_s16)(((legacy_s32)a*b)>>14);
    #endif
    }
    static __attribute__((noinline)) void cpu_rotation_pair(const struct MATRIX *left,
        const struct MATRIX *right,struct MATRIX *out,legacy_u16 kind) {
        const legacy_s16 *a=left->vals,*b=right->vals;legacy_s16 *d=out->vals;
        switch(kind) {
    '''
    for i in range(3):
        for j in range(3):
            if i!=j:
                HELPERS+=f'    case {i*3+j}:\n'+assignments(ROTATION_PATTERNS[i],ROTATION_PATTERNS[j])+'\n        return;\n'
    HELPERS+='''    default:mat_multiply((struct MATRIX*)left,(struct MATRIX*)right,out);return;
        }
    }
    static __attribute__((noinline)) void cpu_rotation_right_axis(const struct MATRIX *left,
        const struct MATRIX *right,struct MATRIX *out,legacy_u16 kind) {
        const legacy_s16 *a=left->vals,*b=right->vals;legacy_s16 *d=out->vals;
        switch(kind) {
    '''
    for j in [1,2]:HELPERS+=f'    case {j}:\n'+assignments(dict.fromkeys(range(9),2),ROTATION_PATTERNS[j])+'\n        return;\n'
    HELPERS+='''    default:mat_multiply((struct MATRIX*)left,(struct MATRIX*)right,out);return;
        }
    }
    '''
    return HELPERS

def rotation(text, sparse=True):
    text=change(text,'    static struct MATRIX axis[3], temp, result;','    static struct MATRIX axis[3], temp, result;\n'+SINGLE_AXIS)
    if not sparse:return text
    text=change(text,'struct MATRIX *mat_rot_zxy(',rotation_helpers()+'\nstruct MATRIX *mat_rot_zxy(')
    text=change(text,'        mat_multiply(&axis[0], &axis[1], &result);',
        '        legacy_u16 pair=(order&1)?(!(x&1023)?5:!(z&1023)?3:2):(!(x&1023)?7:!(z&1023)?1:6);\n        cpu_rotation_pair(axis,axis+1,&result,pair);')
    text=change(text,'    mat_multiply(&axis[0], &axis[1], &temp);','    cpu_rotation_pair(axis,axis+1,&temp,(order&1)?3:6);')
    return change(text,'    mat_multiply(&temp, &axis[2], &result);','    cpu_rotation_right_axis(&temp,axis+2,&result,(order&1)?2:1);')


WHEEL_SCALE_OLD='    return (s16)(((s32)a * b + 8192) >> 14);'
WHEEL_SCALE_NEW='#if defined(__m68k__) && defined(STUNTS_CPU_WORK_SCENE)\n    s32 value;\n    /* Keep the original +8192 rounding before selecting Q14 bits 14..29. */\n    __asm__("muls.w %2,%0\\n add.l #8192,%0\\n add.l %0,%0\\n add.l %0,%0\\n swap %0"\n            : "=&d"(value) : "0"((s32)a), "dm"(b) : "cc");\n    return (s16)value;\n#else\n    return (s16)(((s32)a * b + 8192) >> 14);\n#endif'
WHEEL_LOOP_OLD='        for (u16 i = 0; i < 12; i++) {\n            const Vec3 *b = rig->base + i, *c = rig->centers + i / 6;\n            Vec3 *v = vertices + rig->index[i];\n            v->x =\n                (s16)((s16)(c->x + wheel_pose_scale(b->z, sine)) + wheel_pose_scale(b->x, cosine));\n            v->z =\n                (s16)((s16)(c->z + wheel_pose_scale(b->x, sine)) + wheel_pose_scale(b->z, cosine));\n        }'
WHEEL_LOOP_NEW='#ifdef STUNTS_CPU_WORK_SCENE\n        const Vec3 *b=rig->base;\n        const u16 *index=rig->index;\n        for(u16 w=0;w<2;w++) {\n            const Vec3 *c=rig->centers+w;\n            for(u16 j=0;j<WHEEL_CONTROLS;j++,b++,index++) {\n                Vec3 *v=vertices+*index;\n                v->x=(s16)((s16)(c->x+wheel_pose_scale(b->z,sine))+wheel_pose_scale(b->x,cosine));\n                v->z=(s16)((s16)(c->z+wheel_pose_scale(b->x,sine))+wheel_pose_scale(b->z,cosine));\n            }\n        }\n#else\n        for (u16 i = 0; i < 12; i++) {\n            const Vec3 *b = rig->base + i, *c = rig->centers + i / 6;\n            Vec3 *v = vertices + rig->index[i];\n            v->x =\n                (s16)((s16)(c->x + wheel_pose_scale(b->z, sine)) + wheel_pose_scale(b->x, cosine));\n            v->z =\n                (s16)((s16)(c->z + wheel_pose_scale(b->x, sine)) + wheel_pose_scale(b->z, cosine));\n        }\n#endif'

def wheel(text):
    return change(change(text,WHEEL_SCALE_OLD,WHEEL_SCALE_NEW),WHEEL_LOOP_OLD,WHEEL_LOOP_NEW)


PHYSICS_FILES=['track/trackobj.c','stateply/stateply_motion.c']
POSITION_INLINE='''static __inline__ __attribute__((always_inline)) void cpu_position_inline(
    struct VECTOR *destination,const struct VECTORLONG *source) {
    destination->x=(legacy_s16)(source->lx>>6);
    destination->y=(legacy_s16)(source->ly>>6);
    destination->z=(legacy_s16)(source->lz>>6);
}
'''

CENTER=r"""
static struct TRACKOBJECT *cpu_object_center(legacy_u8 tile,legacy_s16 row,legacy_s16 column) {
    struct TRACKOBJECT *object=&trkObjectList[tile];
    legacy_u8 multi=(legacy_u8)object->ss_multiTileFlag;
    if(multi&MULTI_TILE_ROW_EDGE_FLAG)elem_zCenter=(legacy_s16)terrainpos[row];
    if(multi&MULTI_TILE_COLUMN_EDGE_FLAG)elem_xCenter=(legacy_s16)track_column_position((legacy_u16)column);
    return object;
}
static __inline__ legacy_s16 cpu_collision_abs(legacy_s16 value) {
    return value<0?LEGACY_S16_WRAP_NEGATE(value):value;
}
static void cpu_rotate_sample(struct TRACK_OBJECT_SAMPLE *sample,legacy_s16 angle) {
    struct VECTOR *a=&sample->position,*b=&sample->next_position;
    legacy_s16 x=a->x,nx=b->x;
    switch((legacy_u16)angle) {
    case ANGLE_QUARTER_TURN:
        a->x=LEGACY_S16_WRAP_NEGATE(a->z);a->z=x;
        b->x=LEGACY_S16_WRAP_NEGATE(b->z);b->z=nx;break;
    case ANGLE_HALF_TURN:
        a->x=LEGACY_S16_WRAP_NEGATE(x);a->z=LEGACY_S16_WRAP_NEGATE(a->z);
        b->x=LEGACY_S16_WRAP_NEGATE(nx);b->z=LEGACY_S16_WRAP_NEGATE(b->z);break;
    case ANGLE_THREE_QUARTER_TURN:
        a->x=a->z;a->z=LEGACY_S16_WRAP_NEGATE(x);
        b->x=b->z;b->z=LEGACY_S16_WRAP_NEGATE(nx);break;
    }
}
"""

def physics(name,text):
    if name not in PHYSICS_FILES:return text
    if name=='stateply/stateply_motion.c':
        at=text.index('/* Wheel positions are long-precision;')
        return text[:at]+'#if defined(STUNTS_CPU_WORK) && defined(__m68k__)\n'+POSITION_INLINE+'#define physics_position_to_vector cpu_position_inline\n#endif\n'+text[at:]
    start=text.index('static legacy_s16 track_object_sample(')
    brace=text.index('\n{',start)+2
    end=text.index('\n}\n',brace)
    old=text[brace:end]
    new=old
    new=change(new,'\tlegacy_s16 element_orientation = 0;','\tlegacy_s16 element_orientation = 0;\n\tstruct TRACKOBJECT *track_object;')
    import re
    new,count=re.subn(r'track_object_tile_center\(([^;]+)\);',r'track_object=cpu_object_center(\1);',new);assert count==4
    new=change(new,'\t\ttrack_tile = subst_hillroad_track(terrain_tile, track_tile);','\t\ttrack_tile = subst_hillroad_track(terrain_tile, track_tile);\n\t\ttrack_object=&trkObjectList[track_tile];')
    new=change(new,'\tstruct TRACKOBJECT *track_object = &trkObjectList[track_tile];','')
    new=change(new,'\ttrack_rotate_local(&sample->position, element_orientation);\n\ttrack_rotate_local(&sample->next_position, element_orientation);','\tcpu_rotate_sample(sample,element_orientation);')
    new=new.replace('absolute_word(', 'cpu_collision_abs(')
    text=text[:brace]+'\n#ifdef STUNTS_CPU_WORK\n'+new+'\n#else\n'+old+'\n#endif'+text[end:]
    return text[:start]+'#ifdef STUNTS_CPU_WORK\n'+CENTER+'#endif\n'+text[start:]


def prepare(directory,mode):
    marker=directory/'cpu-work.json'
    if mode=='reference':
        marker.unlink(missing_ok=True);(directory/'cpu_rotation_68000.c').unlink(missing_ok=True);(directory/'cpu_wheel_pose.h').unlink(missing_ok=True);return
    selected=dict(format='stunts-cpu-work-v1',mode=mode,rotation_single_axis=mode in('rotation','all','previous'),rotation_sparse_axes=mode in('rotation','all'),wheel_pose=mode in('scene','all','previous'),collision_query=mode in('physics','all','previous'),inline_positions=mode in('physics','all','previous'),hot_units_o3=mode in('compile','all','previous'))
    from project_paths import ROOT
    if selected['rotation_single_axis']:(directory/'cpu_rotation_68000.c').write_text(rotation((ROOT/'src/rotation_68000.c').read_text(),sparse=selected['rotation_sparse_axes']))
    else:(directory/'cpu_rotation_68000.c').unlink(missing_ok=True)
    if selected['wheel_pose']:
        (directory/'cpu_wheel_pose.h').write_text(wheel((ROOT/'src/engine/wheel_pose.h').read_text()))
        path=directory/'menu_scene.c';path.write_text('#ifdef STUNTS_CPU_WORK_SCENE\n#include "cpu_wheel_pose.h"\n#endif\n'+path.read_text())
    else:(directory/'cpu_wheel_pose.h').unlink(missing_ok=True)
    marker.write_text(json.dumps(selected,indent=2)+'\n')
