"""Bounded convex-quad path in unused A800..AFFF program ROM."""
def source(near, labels):
    target=lambda name: f"{labels[name]:04x}"
    code="""org a800
quad_face:
    cmpi 04
    bra z=0, FALLBACK
    ld r4, 41
    ld a, (r4)
""" + "    mod always, shr\n"*8 + """    andi a, 00ff
    ld B[5f], a
    ld a, (r4)
    andi a, 00ff
    ld (r4), a
    ld a, 0000
    ld B[46], a
    ld a, ffff
    ld B[47], a
    ld a, 0004
    ld B[49], a
    ld r5, 43
    ld r6, 60
    ld r0, 80
quad_vertex:
    ld r4, 49
    ld a, (r4)
    cmpi 01
    bra z=1, @quad_fourth
    ld a, (r5+)
    bra always, @quad_fetch
quad_fourth:
    ld r4, 5f
    ld a, (r4)
quad_fetch:
    ld r4, 14
    add a, (r4)
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld (r0+), ext2
    ld (r0+), ext2
    ld (r0+), ext2
    ld a, ext2
    ld (r6+), a
    ld a, ext2
    ld (r6+), a
    ld a, ext2
    ld x, a
    ld r4, 46
    or a, (r4)
    ld (r4), a
    ld a, x
    ld r4, 47
    and a, (r4)
    ld (r4), a
    ld r4, 49
    ld a, (r4)
    subi 01
    ld (r4), a
    bra z=0, @quad_vertex
    ld r4, 46
    ld a, (r4)
    andi 40
    bra z=0, ERROR
    ld r4, 47
    ld a, (r4)
    cmpi 00
    bra z=0, REJECT
    ld r4, 46
    ld a, (r4)
    andi 20
    bra z=0, REJECT
    ld a, (r4)
    andi 10
    bra z=0, @quad_near
    ld r4, 60
    ld r0, 40
    ld x, 0008
quad_copy:
    ld a, (r4+)
    ld (r0+), a
    ld a, x
    subi 01
    ld x, a
    bra z=0, @quad_copy
    ld a, 0004
    ld B[4f], a
    ld r4, 41
    ld a, (r4)
    andi 01
    bra z=0, @quad_clip_view
    call always, b900
    ld r4, 4a
    ld a, (r4)
    cmpi 00
    bra z=1, BACKFACE
    bra always, @quad_clip_view
quad_near:
    call always, aa00
    ld r4, 4a
    ld a, (r4)
    cmpi 02
    bra z=1, FALLBACK
    cmpi 03
    bra z=1, REJECT
    cmpi 00
    bra z=1, BACKFACE
    ld a, 000f
    ld B[46], a
quad_clip_view:
    ld r4, 46
    ld a, (r4)
    andi 0f
    cmpi 00
    call z=0, 0360
    ld r4, 4f
    ld a, (r4)
    cmpi 09
    bra n=0, FALLBACK
    ld a, 0000
    ld B[46], a
    bra always, READY
"""
    for key,name in [("FALLBACK","fallback"),("ERROR","face_error"),("REJECT","reject"),("BACKFACE","backface"),("READY","polygon_ready")]:
        code=code.replace(key,target(name))
    cold=near.split("org b900",1)[0].replace("org b500","org aa00")
    cold=cold.replace("ld x, 0009\nnear_domain:","ld x, 000c\nnear_domain:")
    cold=cold.replace("ld a, 0003\n    ld B[ce], a","ld a, 0004\n    ld B[ce], a",1)
    cold=cold.replace("call always, b200","call always, 0300").replace("call always, b300","call always, 0340")
    return code+cold
