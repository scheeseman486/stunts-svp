"""Exact fixed-quad area test, without the general ROM shoelace loop.

For four projected points, area = cross(p2-p0, p3-p1). Coordinates are
clamped before reaching this path, so differences fit signed words. Opposite
product signs are handled before subtraction: the SSP doubles products, and
their difference could overflow even though the undoubled area fits.
"""
from vehicle_render import change

HORIZONTAL='''/* Keep each Q14 truncation before addition/subtraction. The
   non-cardinal path does not need four repeated zero/unit coefficient tests.
   Four independent products also let the compiler allocate operands once. */
static __inline__ __attribute__((always_inline)) void scene_horizontal(
    s16 dx,s16 dz,s16 *x,s16 *forward) {
#ifdef __m68k__
    s32 xc,zs,xs,zc;
    __asm__("muls.w %8,%0\\n add.l %0,%0\\n add.l %0,%0\\n swap %0\\n"
            "muls.w %9,%1\\n add.l %1,%1\\n add.l %1,%1\\n swap %1\\n"
            "muls.w %9,%2\\n add.l %2,%2\\n add.l %2,%2\\n swap %2\\n"
            "muls.w %8,%3\\n add.l %3,%3\\n add.l %3,%3\\n swap %3"
            : "=&d"(xc),"=&d"(zs),"=&d"(xs),"=&d"(zc)
            : "0"((s32)dx),"1"((s32)dz),"2"((s32)dx),"3"((s32)dz),"d"(cy),"d"(sy) : "cc");
    *x=(s16)xc-(s16)zs;*forward=(s16)xs+(s16)zc;
#else
    *x=product(dx,cy)-product(dz,sy);
    *forward=product(dx,sy)+product(dz,cy);
#endif
}
'''


def scene(text,horizontal=False):
    if horizontal:
        text=change(text,'static ViewCenter *view_center(',HORIZONTAL+'\nstatic ViewCenter *view_center(')
        text=change(text,'        v->forward=product(dx,sy)+product(dz,cy);\n        v->x=product(dx,cy)-product(dz,sy);',
                    '        scene_horizontal(dx,dz,&v->x,&v->forward);')
    # Signs plus road/overlay and both actors can occupy all five slots.
    # Derive capacity from the actual array instead of retaining solo's four.
    return change(text,'    u16 order[4];','    u16 order[sizeof(local_objects)/sizeof(local_objects[0])];')

AREA='''org a980
quad_fast_area:
    ld r0, 44
    ld a, (r0)
    ld r1, 40
    sub a, (r1)
    ld x, a
    ld r0, 47
    ld a, (r0)
    ld r1, 43
    sub a, (r1)
    ld y, a
    ld a, p
    ld B[ea], a
    ld x, ext7
    ld a, x
    ld B[eb], a
    ld r0, 45
    ld a, (r0)
    ld r1, 41
    sub a, (r1)
    ld x, a
    ld r0, 46
    ld a, (r0)
    ld r1, 42
    sub a, (r1)
    ld y, a
    ld a, p
    cmpi 00
    bra n=1, @quad_second_negative
    ld r4, ea
    ld a, (r4)
    cmpi 00
    bra n=1, @quad_area_backface
    bra always, @quad_area_subtract
quad_second_negative:
    ld r4, ea
    ld a, (r4)
    cmpi 00
    bra n=0, @quad_area_visible
quad_area_subtract:
    ld r4, ea
    ld a, (r4+)
    ld ext7, (r4)
    sub a, p
    bra n=1, @quad_area_backface
    bra z=1, @quad_area_backface
quad_area_visible:
    ld a, 0001
    ld B[4a], a
    ld ext7, 0000
    ret
quad_area_backface:
    ld a, 0000
    ld B[4a], a
    ld ext7, 0000
    ret
quad_fast_area_end:
    dw 0000
'''


def source(text):
    hot,cold=text.split('org aa00',1)
    start=hot.index('quad_vertex:\n');end=hot.index('    ld r4, 46\n',hot.index('    bra z=0, @quad_vertex\n',start))
    original=hot[start:end]
    fourth=original.split('quad_fourth:\n',1)[1].split('quad_fetch:\n',1)[0]
    fetch=original.split('quad_fetch:\n',1)[1]
    tail='    ld r4, 49\n    ld a, (r4)\n    subi 01\n    ld (r4), a\n    bra z=0, @quad_vertex\n'
    assert fetch.endswith(tail)
    fetch=fetch[:-len(tail)]
    hot=hot[:start]+''.join(('    ld a, (r5+)\n'if i<3 else fourth)+fetch for i in range(4))+'    ld a, 0000\n    ld B[49], a\n'+hot[end:]
    begin=hot.index('    ld x, 0008\nquad_copy:\n');end=hot.index('    ld a, 0004\n',begin)
    hot=hot[:begin]+('    ld a, (r4+)\n    ld (r0+), a\n'*8)+hot[end:]
    hot=change(hot,'    call always, b900','    call always, a900')
    cold=change(cold,'    call always, b900','    call always, a900')
    dispatch='''quad_fast_hot_end:
    dw 0000
org a900
quad_area_dispatch:
    ld r4, 4f
    ld a, (r4)
    cmpi 04
    bra z=1, a980
    bra always, b900
'''
    return hot+dispatch+AREA+'org aa00'+cold
