"""Exact shared polar divisions and CPU wheel fallback reductions.

The general division wrapper and original recovered/runtime sources remain
unchanged. Selected transformations are explicit, regenerable and reversible.
"""
import json
from vector_contact import function
from vehicle_render import change

# Magnitudes in polarAngle are ordered strictly before dividing: 0 <= small
# < large <= 32768. Thus (small << 16) / large fits an unsigned word and its
# divisor is nonzero, even for wrapped -32768 inputs. Keep the ratio in a LONG
# afterward: rounding can carry to table index 256. For polarRadius2D the folded
# angle selects sin/cos in [11585,16384], and the numerator is <= 32768 << 14;
# its unsigned quotient also fits (<=46341). No zero/overflow guard is elided
# outside these independently validated domains.
DIVIDE='''static __inline__ __attribute__((always_inline)) legacy_u16 pf_divide_word(legacy_u32 numerator,legacy_u16 denominator) {
#ifdef __m68k__
    __asm__("divu.w %1,%0" : "+d"(numerator):"dm"(denominator):"cc");
    return (legacy_u16)numerator;
#else
    return (legacy_u16)(numerator/denominator);
#endif
}
'''
def physics(name,text,settings):
    if name!='math/math.c' or not settings.get('polar_divisions'):return text
    text=change(text,'legacy_s16 polarAngle(',DIVIDE+'legacy_s16 polarAngle(')
    text=change(text,'LEGACY_U32_DIV_OR_ZERO(LEGACY_U32_SHL((legacy_u16)z, 16U), (legacy_u16)y)',
        'pf_divide_word(LEGACY_U32_SHL((legacy_u16)z, 16U), (legacy_u16)y)')
    for value in ['y','z']:
        text=change(text,f'LEGACY_U32_DIV_OR_ZERO(\n\t\t\tLEGACY_U32_SHL((legacy_u16){value}, 14U), (legacy_u16)result)',
            f'pf_divide_word(\n\t\t\tLEGACY_U32_SHL((legacy_u16){value}, 14U), (legacy_u16)result)')
    return text

# Both hull sweeps retain signed-word differences, <=0 pop tests, duplicate
# handling and the original copy order. Each outer loop is bounded by n.
HULL='''static u16 wheel_hull_sorted(Point *p,u16 n,Point *out) {
#ifdef __m68k__
    _Static_assert(sizeof(Point)==4,"68000 point size");
    if(!n)return 0;
    Point *source=p,*end=out,*minimum=out+2;
    u16 remaining=n-1;
    s32 cross,other,ax,ay;
    __asm__ volatile(
        "1: cmpa.l %[minimum],%[end]\\n bcs.s 3f\\n"
        "2: move.w -8(%[end]),%[ax]\\n move.w -6(%[end]),%[ay]\\n"
        "move.w -4(%[end]),%[cross]\\n sub.w %[ax],%[cross]\\n"
        "move.w 2(%[source]),%[other]\\n sub.w %[ay],%[other]\\n muls.w %[other],%[cross]\\n"
        "move.w -2(%[end]),%[other]\\n sub.w %[ay],%[other]\\n"
        "move.w (%[source]),%[ay]\\n sub.w %[ax],%[ay]\\n muls.w %[ay],%[other]\\n"
        "sub.l %[other],%[cross]\\n bgt.s 3f\\n subq.l #4,%[end]\\n"
        "cmpa.l %[minimum],%[end]\\n bcc.s 2b\\n"
        "3: move.l (%[source])+,(%[end])+\\n dbra %[remaining],1b\\n"
        "move.l %[end],%[minimum]\\n addq.l #4,%[minimum]\\n subq.l #4,%[source]\\n"
        "move.w %[n],%[remaining]\\n subq.w #1,%[remaining]\\n beq.s 7f\\n subq.w #1,%[remaining]\\n"
        "4: subq.l #4,%[source]\\n cmpa.l %[minimum],%[end]\\n bcs.s 6f\\n"
        "5: move.w -8(%[end]),%[ax]\\n move.w -6(%[end]),%[ay]\\n"
        "move.w -4(%[end]),%[cross]\\n sub.w %[ax],%[cross]\\n"
        "move.w 2(%[source]),%[other]\\n sub.w %[ay],%[other]\\n muls.w %[other],%[cross]\\n"
        "move.w -2(%[end]),%[other]\\n sub.w %[ay],%[other]\\n"
        "move.w (%[source]),%[ay]\\n sub.w %[ax],%[ay]\\n muls.w %[ay],%[other]\\n"
        "sub.l %[other],%[cross]\\n bgt.s 6f\\n subq.l #4,%[end]\\n"
        "cmpa.l %[minimum],%[end]\\n bcc.s 5b\\n"
        "6: move.l (%[source]),(%[end])+\\n dbra %[remaining],4b\\n"
        "7:"
        :[source]"+&a"(source),[end]"+&a"(end),[minimum]"+&a"(minimum),[remaining]"+&d"(remaining),
         [cross]"=&d"(cross),[other]"=&d"(other),[ax]"=&d"(ax),[ay]"=&d"(ay)
        :[n]"dm"(n):"cc","memory");
    return end>out+1?(u16)(end-out)-1:0;
#else
ORIGINAL
#endif
}
'''
def geometry(text,settings):
    if settings.get('hull_asm'):
        old=function(text,'wheel_hull_sorted')
        body=old[old.index('{')+1:old.rfind('}')]
        text=text.replace(old,HULL.replace('ORIGINAL',body))
    if settings.get('rounded_wheel_scale'):
        old='    return (mul16(a, b) + 8192) >> 14;'
        new='#ifdef __m68k__\n    s32 value;\n    __asm__("muls.w %2,%0\\n add.l #8192,%0\\n add.l %0,%0\\n add.l %0,%0\\n swap %0"\n        :"=&d"(value):"0"((s32)a),"dm"(b):"cc");\n    return (s16)value;\n#else\n'+old+'\n#endif'
        text=change(text,old,new)
    if settings.get('fallback_o3'):
        text='#ifdef __m68k__\n#pragma GCC optimize("O3")\n#endif\n'+text
    return text

def prepare(directory,mode):
    marker=directory/'physics-fallback.json'
    if mode=='reference':marker.unlink(missing_ok=True);return
    settings=dict(format='stunts-physics-fallback-v1',mode=mode,
        polar_divisions=mode in ('physics','all'),hull_asm=mode in ('fallback','all'),
        rounded_wheel_scale=mode in ('fallback','all'),fallback_o3=mode in ('fallback','all'))
    path=directory/'cockpit_geometry.c'
    path.write_text(geometry(path.read_text(),settings))
    marker.write_text(json.dumps(settings,indent=2)+'\n')
