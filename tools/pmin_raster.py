"""Mask the centered opaque strip in the last tile pair of a raised dashboard.

The workshop compiler checks the symmetric mask geometry. The viewport
descriptor supplies the number of visible columns on either side. PMIN and
JAGU run one clear, line, span, sprite-blit and dictionary implementation.
"""
def pack_source(text):
    # Both name snapshots already contain the immutable covered cells. Skip
    # whole tile pairs, including the padding below the last visible line.
    init = '    ld B[1c], a'
    assert text.count(init) == 1
    text = text.replace(init,init+'\n    call always, f340')
    # The first visible row can occupy the lower half of the first pair.
    text = text.replace('    ld a, (r5)\n    mod always, shl\n    mod always, shl\n    mod always, shl\n    ld r5, 15',
                        '    ld a, (r5)\n    andi a, 00f0\n    mod always, shl\n    mod always, shl\n    mod always, shl\n    ld r5, 15')
    hook='    ld r5, 17\n    cmp a, (r5)\n    bra z=0, @tile'
    assert text.count(hook)==1
    return text.replace(hook,'''    ld r5, 1d
    cmp a, (r5)
    bra z=0, @pmin_pack_count
    ld r5, 1f
    add a, (r5)
    ld (r4), a
    ld r4, 02
    ld a, (r4)
    ld r5, 20
    add a, (r5)
    ld (r4), a
    ld ext6, a
    ld ext6, 0818
    ld -, ext4
    ld r4, 09
    ld a, (r4)
    ld r5, 1e
    add a, (r5)
    ld (r4), a
    ld r4, 0e
    ld a, (r4)
    ld r5, 1f
    sub a, (r5)
    ld (r4), a
    bra always, @tile
pmin_pack_count:
'''+hook)

def raster_source(text):
    # Split the polygon writer into a callable row and its edge step. Both
    # pieces of a clipped span use the same pattern and original edge state.
    begin=text.index('viewport_span_inside:\n')
    end=text.index('advance_edges:\n',begin)
    row=text[begin:end].split('\n',1)[1]
    row=row.replace('    bra always, @advance_edges','    ret').replace('    call always, @write_span','    bra always, @write_span')
    text=text[:begin]+'''viewport_span_inside:
    dw 0740 # ld a, B[40]: native scanline
    cmpi a, 0080
    bra n=0, f180
pmin_span_normal:
    call always, @pmin_draw_row
    bra always, @advance_edges
pmin_draw_row:
'''+row+text[end:]
    # Only the final eight rows can hit the mask. All other rows keep the
    # ordinary line writer and address arithmetic.
    hook='    bra n=0, @line_advance\n    addi a, a000'
    assert text.count(hook)==1
    text=text.replace(hook,'''    bra n=0, @line_advance
    cmpi a, 0080
    bra n=1, @pmin_line_visible
    ld r4, b3
    ld a, (r4)
    cmpi a, 0088
    bra z=0, @pmin_line_restore
    ld r4, 61
    ld a, (r4)
    ld r5, ba
    cmp a, (r5+)
    bra n=1, @pmin_line_restore
    cmp a, (r5)
    bra n=1, @line_advance
pmin_line_restore:
    ld r4, 62
    ld a, (r4)
pmin_line_visible:
    addi a, a000''')
    return text

def helpers(text,s):
    # Raster bounds retain the true top scanline. The clear starts at the
    # aligned backing pair and the packer discards its uniform upper padding.
    text=text.replace('    andi a, 000f\n    bra z=0, @viewport_invalid',
                      '    andi a, 0007\n    bra z=0, @viewport_invalid',1)
    hook=f"    call always, {s['viewport_clear_blocks']:04x}"
    assert text.count(hook)==1
    text=text.replace(hook,'''    call always, @pmin_clear''',1)
    raw='raw_right_done:\n'
    text=text.replace(raw,raw+"""    ld r4, b3
    ld a, (r4)
    cmpi a, 0088
    bra z=0, @pmin_raw_draw
    ld r4, 85
    ld a, (r4)
    cmpi a, 0080
    bra n=0, @pmin_raw_split
pmin_raw_draw:
""")
    # Return to the raw span's caller after writing each clipped piece.
    blit='    bra n=0, @viewport_blit_next_word\n'
    text=text.replace(blit,blit+"""    ld r4, b3
    ld a, (r4)
    cmpi a, 0088
    bra z=0, @pmin_blit_visible
    ld r4, 3c
    ld a, (r4)
    cmpi a, 0080
    bra n=1, @pmin_blit_visible
    ld r4, 3d
    ld a, (r4)
    ld r5, ba
    cmp a, (r5)
    bra n=1, @pmin_blit_visible
    ld r5, bb
    cmp a, (r5)
    bra n=1, @viewport_blit_next_word
pmin_blit_visible:
""")
    sky='    ld x, a\nsky_pixel_words:'
    assert text.count(sky)==1
    text=text.replace(sky,"""    ld x, a
    ld r4, b3
    ld a, (r4)
    cmpi a, 0088
    bra z=0, @sky_pixel_words
    ld r4, b8
    ld a, (r4)
    cmpi a, 0080
    bra n=1, @sky_pixel_words
    ld r4, 8a
    ld x, (r4)
pmin_sky_left:
    ld ext4, y
    ld a, x
    subi 01
    ld x, a
    bra z=0, @pmin_sky_left
    ld r4, 8b
    ld a, (r4)
    addi a, a100
    ld a, (a)
    ld r4, b9
    add a, (r4)
    ld r4, 01
    add a, (r4)
    ld ext6, a
    ld ext6, 4018
    ld ext4, -
    ld r4, 8a
    ld x, (r4)
sky_pixel_words:""")
    # Helpers live in the gap after the wheel blitter, before the gate setter.
    return text+f'''
org f180
    ld r4, b3
    ld a, (r4)
    cmpi a, 0088
    bra z=0, {s['pmin_span_normal']:04x}
    ld r4, 0c
    ld a, (r4)
    cmpi 00
    bra z=0, {s['pmin_span_normal']:04x}
    bra always, @pmin_span
pmin_clear:
    ld r4, b3
    ld a, (r4)
    cmpi a, 0088
    bra z=0, {s['viewport_clear_blocks']:04x}
    ld ext6, f93d
    ld ext6, 0818
    ld -, ext2
    ld a, ext2
    cmpi 00
    bra z=0, @mask_clear_bounds
    ld a, 0010  # Empty centered mask: two adjoining 16-column halves.
mask_clear_bounds:
    ld B[be], a
    mod always, shl
    ld B[8a], a
    mod always, shl
    mod always, shl
    ld B[ba], a
    ld a, 0100
    ld r4, ba
    sub a, (r4)
    ld B[bb], a
    mod always, shr
    mod always, shr
    ld B[8b], a
    mod always, shl
    mod always, shl
    mod always, shl
    mod always, shl
    addi a, 2000
    ld B[bc], a
    ld a, 0008
    ld B[b7], a
    call always, {s['viewport_clear_blocks']:04x}
    ld r4, be
    ld a, (r4)
    ld B[b5], a
    ld a, 0001
    ld B[b7], a
    call always, {s['viewport_clear_blocks']:04x}
    ld r4, bc
    ld a, (r4)
    ld B[b8], a
    ld a, 0001
    ld B[b7], a
    call always, {s['viewport_clear_blocks']:04x}
    ld a, 0020
    ld B[b5], a
    ret
pmin_span:
    ld r4, 40
    ld a, (r4)
    cmpi a, 0080
    bra n=1, {s['pmin_span_normal']:04x}
    ld r4, 53
    ld a, (r4)
    ld r5, bb
    cmp a, (r5)
    bra n=0, {s['pmin_span_normal']:04x}
    ld r4, 54
    ld a, (r4)
    ld r5, ba
    cmp a, (r5)
    bra z=1, {s['pmin_span_normal']:04x}
    bra n=1, {s['pmin_span_normal']:04x}
    ld B[bc], a
    ld r4, 53
    ld a, (r4)
    ld r5, ba
    cmp a, (r5)
    bra n=0, @pmin_span_right
    ld r5, ba
    ld a, (r5)
    ld B[54], a
    call always, {s['pmin_draw_row']:04x}
pmin_span_right:
    ld r4, bc
    ld a, (r4)
    ld r5, bb
    cmp a, (r5)
    bra z=1, {s['advance_edges']:04x}
    bra n=1, {s['advance_edges']:04x}
    ld B[54], a
    ld r5, bb
    ld a, (r5)
    ld B[53], a
    bra always, {s['pmin_span_normal']:04x}
pmin_raw_split:
    ld r4, 86
    ld a, (r4)
    ld r5, 8b
    cmp a, (r5)
    bra n=0, @pmin_raw_draw
    ld r4, 87
    ld a, (r4)
    ld r5, 8a
    cmp a, (r5)
    bra z=1, @pmin_raw_draw
    bra n=1, @pmin_raw_draw
    ld B[bc], a
    ld r4, 84
    ld a, (r4)
    ld B[bd], a
    ld r4, 86
    ld a, (r4)
    ld r5, 8a
    cmp a, (r5)
    bra n=0, @pmin_raw_right
    ld r5, 8a
    ld a, (r5)
    ld B[87], a
    ld r4, 83
    ld a, (r4)
    ld B[84], a
    call always, @pmin_raw_draw
pmin_raw_right:
    ld r4, bc
    ld a, (r4)
    ld r5, 8b
    cmp a, (r5)
    bra z=1, @raw_return
    bra n=1, @raw_return
    ld B[87], a
    ld r4, bd
    ld a, (r4)
    ld B[84], a
    ld r4, 83
    ld a, (r4)
    ld B[82], a
    ld r5, 8b
    ld a, (r5)
    ld B[86], a
    bra always, @pmin_raw_draw
org f340
mask_pack_init:
    ld a, ext1
    cmpi 00
    bra z=0, @mask_pack_setup
    ld a, ffff
    bra always, @mask_pack_first
mask_pack_setup:
    mod always, shl
    ld B[20], a
    addi a, 0200
    ld B[1d], a
    ld a, 0020
    ld r4, 20
    sub a, (r4)
    ld B[1e], a
    mod always, shl
    ld B[1f], a
    mod always, shl
    mod always, shl
    mod always, shl
    mod always, shl
    ld B[20], a
    ld r4, 1d
    ld a, (r4)
mask_pack_first:
    ld B[1d], a
    ret
org f2a0
pmin_actor_cache_admit:
    ld r4, b3
    ld a, (r4)
    cmpi a, 0088
    bra z=0, @pmin_cache_yes
    ld r4, c9
    ld a, (r4)
    cmpi a, 0081
    bra n=1, @pmin_cache_yes
    ld r4, c6
    ld a, (r4)
    ld r5, 8b
    cmp a, (r5)
    bra n=0, @pmin_cache_yes
    ld r4, c7
    ld a, (r4)
    ld r5, 8a
    cmp a, (r5)
    bra z=1, @pmin_cache_yes
    bra n=1, @pmin_cache_yes
    ld a, 0000
    ret
pmin_cache_yes:
    ld a, 0001
    ret
'''
