"""Twelve-unit close plane with an overflow-safe cold projection path.

The ordinary z>=64 vertex loop keeps its instruction count and addresses.
Only the previous near rejection branch changes destination. Close coordinates
use Q11 reciprocals and clamp the full product before shifting into AH.
"""
from project_paths import ROOT
from vehicle_render import change

NEAR = 12


def cpu(text):
    text=change(text,'s16 reciprocal = div16((s32)focal * 8192, z);\n    s32 projected = mul16(coordinate, reciprocal) >> 13;',
        'u16 shift=z<64?11:13;\n    s16 reciprocal=div16((s32)focal*(z<64?2048:8192),z);\n    s32 projected=mul16(coordinate,reciprocal)>>shift;')
    return change(text,'camera->near_z != 64','camera->near_z != 12')


def prepare(directory):
    path=directory/'cockpit_geometry.c';path.write_text(cpu(path.read_text()))
    (directory/'renderer_reference_geometry.c').write_text(cpu((ROOT/'src/engine/geometry.c').read_text()))
    path=directory/'menu_scene.c';text=path.read_text()
    text=change(text,'camera.near_z = 64;','camera.near_z = 12;')
    text=change(text,'if (z + radius < 64 ||','if (z + radius < 12 ||')
    text=text.replace('if(z>64 &&','if(z>12 &&').replace('if(far_z<=64)','if(far_z<=12)')
    text=text.replace('height for the fixed 64-unit near plane','height with the twelve-unit near plane')
    path.write_text(text)


def geometry(text):
    text=change(text,'    bra n=1, @vertex_near','    bra n=1, b340')
    return change(text,'    ld y, a\n    ld ext7, 0000\n    ld r6, 00',
        'near_vertex_resume:\n    ld y, a\n    ld ext7, 0000\n    ld r6, 00')


def clipping(text):
    # Only clipping-plane constants, never scratch addresses A[40].
    text=change(text,'near_inside:\n    cmpi a, 0040','near_inside:\n    cmpi a, 000c')
    assert text.count('    ld a, 0040\n')==2
    text=text.replace('    ld a, 0040\n','    ld a, 000c\n')
    text=change(text,'    ld a, (r1)\n    addi a, 8000',
        '    ld a, (r1)\n    ld B[32], a\n    addi a, 8000')
    # The helper consumes P directly; no truncation can occur before clamping.
    for clamp in ('b300','0340'):
        old='    ld a, p\n    mod always, shl\n    mod always, shl\n    call always, '+clamp
        text=text.replace(old,'    call always, b3a0')
    assert text.count('call always, b3a0')==2
    return change(text,'# Full signed shoelace sum.',
        'close_clip_end:\n    dw 0000\n\n# Full signed shoelace sum.')


def helpers(labels):
    return '''org b340
close_vertex:
    cmpi a, 000c
    bra n=1, VERTEX_NEAR
    ld r4, 30
    ld a, (r4+)
    cmpi a, e001
    bra n=1, VERTEX_DOMAIN
    cmpi a, 2000
    bra n=0, VERTEX_DOMAIN
    ld a, (r4+)
    cmpi a, e001
    bra n=1, VERTEX_DOMAIN
    cmpi a, 2000
    bra n=0, VERTEX_DOMAIN
    ld a, (r4)
    addi a, 8000
    ld y, (a)
    ld r4, 30
    ld x, (r4+)
    call always, @close_scaled
    addi 80
    ld ext2, a
    ld B[33], a
    ld x, (r4)
    call always, @close_scaled
    ld x, a
    ld a, 0050
    sub a, x
    ld ext2, a
    ld B[34], a
    bra always, RESUME
close_vertex_end:
    dw 0000
org b3a0
close_component:
    ld r6, 32
    ld a, (r6)
    cmpi a, 0040
    bra n=1, @close_scaled
    ld a, p
    mod always, shl
    mod always, shl
    bra always, 0340
close_scaled:
    ld a, p
    # P is twice the signed product. Clamp before four shifts can wrap.
    cmpi a, 03e8
    bra n=0, @close_positive
    cmpi a, fc18
    bra n=1, @close_negative
    mod always, shl
    mod always, shl
    mod always, shl
    mod always, shl
    ld ext7, 0000
    ret
close_positive:
    ld a, 3e80
    ld ext7, 0000
    ret
close_negative:
    ld a, c180
    ld ext7, 0000
    ret
close_helpers_end:
    dw 0000
org b3f0
    bra always, @close_vertex_end
    bra always, @close_helpers_end
'''.replace('VERTEX_NEAR',f'{labels["vertex_near"]:04x}').replace('VERTEX_DOMAIN',f'{labels["vertex_domain"]:04x}').replace('RESUME',f'{labels["near_vertex_resume"]:04x}')


def install(rom,directory,assemble,fast_quad_area=False):
    import struct
    from svp_kernels import sources
    original=sources()
    before,old_labels=assemble('geometry-before',original['geometry'])
    modified,new_labels=assemble('geometry-close',geometry(original['geometry']))
    assert all(new_labels[k]==v for k,v in old_labels.items())
    assert len(modified)==len(before)<=0x600
    assert rom[0x1a000:0x1a600]==before.ljust(0x600,b'\0')
    rom[0x1a000:0x1a600]=modified.ljust(0x600,b'\0')
    # Shared near-inside entry in the existing divider overlay, before the
    # immutable vehicle stream helpers at 03EE. All other IRAM words stay put.
    assert struct.unpack_from('>H',rom,0x1a000+0x3e5*2)[0]==64
    struct.pack_into('>H',rom,0x1a000+0x3e5*2,NEAR)
    blob,labels=assemble('close-projection',helpers(new_labels))
    assert labels['close_vertex_end']<=0xb3a0 and labels['close_helpers_end']<=0xb3f0
    start,end=0xb340*2,labels['close_helpers_end']*2
    assert not any(rom[start:end]),'Close projection helper overlaps program ROM'
    rom[start:end]=blob[start:end]
    close=clipping(original['geometry_near'])
    if fast_quad_area:close=change(close,'    call always, b900','    call always, a900')
    near,near_labels=assemble('close-clipping',close)
    assert near_labels['close_clip_end']<0xb700 and len(near)<=0xba00*2
    # B700..B900 holds the independent SVP line helper. The assembler's
    # zero-filled gap between near clipping and B900's area code is not code
    # owned by this routine and must never be copied over that helper.
    lines=bytes(rom[0xb700*2:0xb900*2])
    assert rom[0xb900*2:len(near)]==near[0xb900*2:]
    rom[0xb500*2:0xb700*2]=near[0xb500*2:0xb700*2].ljust(0x400,b'\0')
    assert rom[0xb700*2:0xb900*2]==lines
    for z in range(NEAR,64):struct.pack_into('>H',rom,0x10000+z*2,168*2048//z)
    return dict(near_z=NEAR,ordinary_vertex_addresses_unchanged=True,
        close_projection_range=[0xb340,labels['close_helpers_end']],close_reciprocal_shift=11,
        ordinary_reciprocal_shift=13,clamp_before_shift=True,visible_line_rom_preserved=True)
