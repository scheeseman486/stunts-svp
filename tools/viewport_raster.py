"""Runtime viewport descriptor, exact scissored raster and viewport-independent packer.

Private ROM helpers occupy direct cartridge program space below FC00, outside CPU/linker banks. Projection,
primitive commands, painter sorting and all video-mode code remain unchanged.
"""
from cockpit_horizontal import bounds

MAILBOX=0xF930
MAGIC=0x5650

def descriptor(view,playable=False):
    if playable:
        x,y,w,h=(view[k]for k in ('x','y','w','h'))
        assert all(type(n)is int for n in (x,y,w,h))
        assert 0<=x<=248 and 8<=w<=256 and x+w<=256 and not(x%8 or w%8)
        assert 0<=y<=144 and 16<=h<=160 and y+h<=160 and not(y%16 or h%16)
        left,cols=x//8,w//8
    else:left,cols=bounds(view)
    top,height=(view['y'],view['h'])if playable else(16,128)
    return [MAGIC,view['x'],view['x']+view['w'],top,top+height,left,cols,cols*(height//8),
            top*64+left*32,cols*2,(32-cols)*32,65-cols,cols*32]

def raster_source(text):
    start=text.index('    ld x, 00a0\nclear:')
    end=text.index('cleared:\n',start)
    text=text[:start]+'    call always, ec00\n'+text[end:]
    text=text.replace('cleared:\n    ld a, 0000','cleared:\n    ld a, 0000\n    ld B[0c], a',1)
    start=text.index('span_job:\n');end=text.index('next:\n',start)
    text=text[:start]+'span_job:\n    call always, ee00\n    bra always, @next\n'+text[end:]
    # A cache miss constructs a complete local-coordinate mask. Only its
    # eventual blit is scissored; keys/masks remain reusable across viewports.
    needle='trap_row:\n    ld y, (r2+)\n'
    assert text.count(needle)==1
    text=text.replace(needle,needle+'''viewport_row_gate:
    bra always, @viewport_row_test
viewport_row_test:
    ld r4, 40
    ld a, (r4)
    ld r4, b2
    cmp a, (r4+!)
    bra n=1, @advance_edges
    cmp a, (r4)
    bra n=0, @advance_edges
viewport_row_inside:
''',1)
    needle='row_ordered:\n'
    assert text.count(needle)==1
    text=text.replace(needle,needle+'''     bra always, @viewport_span_test
viewport_span_test:
    ld r4, 53
    ld a, (r4)
    ld r5, b0
    cmp a, (r5)
    bra n=0, @viewport_left_inside
    ld a, (r5)
    ld (r4), a
viewport_left_inside:
    ld r4, 54
    ld a, (r4)
    ld r5, b1
    cmp a, (r5)
    bra n=1, @viewport_right_inside
    ld a, (r5)
    ld (r4), a
viewport_right_inside:
    ld r4, 53
    cmp a, (r4)
    bra n=1, @advance_edges
    bra z=1, @advance_edges
viewport_span_inside:
''',1)
    needle='''    cmpi a, 0100
    bra n=0, @line_advance
'''
    assert text.count(needle)==1
    text=text.replace(needle,'''    ld r4, b0
    cmp a, (r4+)
    bra n=1, @line_advance
    cmp a, (r4)
    bra n=0, @line_advance
''',1)
    needle='''    cmpi a, 00a0
    bra n=0, @line_advance
'''
    assert text.count(needle)==1
    text=text.replace(needle,'''    ld r4, b2
    cmp a, (r4+)
    bra n=1, @line_advance
    cmp a, (r4)
    bra n=0, @line_advance
''',1)
    text=text.replace('polygon_loaded:\n','polygon_loaded:\n    call always, @viewport_polygon_bounds\n',1)
    text=text.replace('    call always, @init_pattern\n    ld r6, 46','    call always, @init_pattern\n    call always, f300\n    ld r6, 46',1)
    start=text.index('line:\n');end=text.index('line_pixel:\n',start)
    text=text[:start]+'line:\n    call always, f500\n    bra always, @line_pixel\n'+text[end:]
    text=text.replace('org 0380\n','''viewport_polygon_bounds:
    ld r4, 0c
    ld a, (r4)
    cmpi 00
    bra z=0, @viewport_polygon_unclipped
    ld r4, 70
    ld x, (r4)
    ld r5, 80
viewport_polygon_vertex:
    ld a, (r5+)
    ld r4, b0
    cmp a, (r4+)
    bra n=1, f300
    cmp a, (r4)
    bra n=0, f300
    ld a, (r5+)
    ld r4, b2
    cmp a, (r4+)
    bra n=1, f300
    cmp a, (r4)
    bra n=0, f300
    ld a, x
    subi 01
    ld x, a
    bra z=0, @viewport_polygon_vertex
viewport_polygon_unclipped:
    ld a, 0000
    bra always, f310
viewport_clear_blocks:
    ld r4, b8
    ld a, (r4)
    ld r4, 01
    add a, (r4)
    ld ext6, a
    ld ext6, 0818
    ld ext4, -
    ld r4, 05
    ld y, (r4)
    ld r4, b5
    ld a, (r4)
    mod always, shr
    ld ext7, 0000
    ld x, a
    cmpi 00
    bra z=1, @viewport_clear_half
viewport_clear_loop:
    ld ext4, y
    call always, @span_interior
    ld a, x
    subi 01
    ld x, a
    bra z=0, @viewport_clear_loop
viewport_clear_half:
    ld r4, b5
    ld a, (r4)
    andi 01
    bra z=1, @viewport_clear_pair_done
    call always, @viewport_half_run
viewport_clear_pair_done:
    ld r4, b8
    ld a, (r4)
    addi a, 0400
    ld (r4), a
    ld r4, b7
    ld a, (r4)
    subi 01
    ld (r4), a
    bra z=0, @viewport_clear_blocks
    ret
viewport_half_run:
    ld a, @last
    subi a, 001f
    ld pc, a
viewport_clear_blocks_end:
    ret
org 0380
''',1)
    return text

def wheel_source(text):
    # Preserve the full cache mask and use a clipped final blit on both hits
    # and misses. The existing hot cache code remains the full-frame oracle.
    return text.replace('call always, 0390','call always, f000')

def helpers(symbols):
    interior=symbols['viewport_clear_blocks'];last=symbols['last'];writer=symbols['write_span']
    return f'''org ec00
viewport_begin:
    ld ext6, f930
    ld ext6, 0818
    ld -, ext2
    ld a, ext2
    cmpi a, 5650
    bra z=0, @viewport_invalid
    ld r4, b0
    ld (r4+), ext2
    ld (r4+), ext2
    ld (r4+), ext2
    ld (r4), ext2
    ld a, ffff
    ld B[bf], a
    ld r4, b0
    ld a, (r4+)
    andi a, 0007
    bra z=0, @viewport_invalid
    ld a, (r4)
    andi a, 0007
    bra z=0, @viewport_invalid
    ld a, (r4)
    cmpi a, 0101
    bra n=0, @viewport_invalid
    ld r5, b0
    sub a, (r5)
    cmpi a, 0008
    bra n=1, @viewport_invalid
    ld a, ext2
    ld B[b4], a
    ld a, ext2
    ld B[b5], a
    ld -, ext2
    ld a, ext2
    ld B[b6], a
    ld a, 0008
    ld B[b7], a
    ld r4, b2
    ld a, (r4+)
    cmpi a, 0010
    bra z=0, @viewport_invalid
    ld a, (r4)
    cmpi a, 0090
    bra z=0, @viewport_invalid
    ld r4, b6
    ld a, (r4)
    ld B[b8], a
    call always, {interior:04x}
    # Transparent world backgrounds use zero sky/ground. A nonzero sky is
    # still painted with its original Y phase within the selected rectangle.
    ld r4, b2
    ld a, (r4)
    ld B[b8], a
sky_test:
    ld r4, 07
    ld a, (r4)
    cmpi 00
    bra z=1, @viewport_return
    ld r4, b8
    ld a, (r4)
    ld r4, 06
    cmp a, (r4)
    bra n=0, @viewport_return
    ld r4, b3
    cmp a, (r4)
    bra n=0, @viewport_return
    addi a, a000
    ld a, (a)
    ld r4, b0
    ld x, (r4)
    ld B[b9], a
    ld a, x
    mod always, shr
    mod always, shr
    addi a, a100
    ld a, (a)
    ld r4, b9
    add a, (r4)
    ld r4, 01
    add a, (r4)
    ld ext6, a
    ld ext6, 4018
    ld ext4, -
    ld r4, 07
    ld y, (r4)
    ld r4, b5
    ld a, (r4)
    mod always, shl
    ld x, a
sky_pixel_words:
    ld ext4, y
    ld a, x
    subi 01
    ld x, a
    bra z=0, @sky_pixel_words
    ld r4, b8
    ld a, (r4)
    addi 01
    ld (r4), a
    bra always, @sky_test
viewport_return:
    ld ext7, 0000
    ret
viewport_invalid:
    ld ext3, dead
    bra always, 0420
org ee00
viewport_raw_span:
    ld r4, a0
    ld (r4+), ext1
    ld (r4+), ext1
    ld (r4+), ext1
    ld (r4+), ext1
    ld (r4), ext1
    ld r4, a1
    ld a, (r4)
    cmpi a, 0001
    bra n=1, @viewport_invalid
    cmpi a, 0041
    bra n=0, @viewport_invalid
    ld r4, a0
    ld a, (r4)
    ld x, a
    mod always, shr
    andi a, 000f
    ld B[a5], a
    ld a, x
'''+'''    mod always, shr
'''*6+f'''    andi a, 00f0
    ld r4, a5
    or a, (r4)
    ld (r4), a
    ld r4, b2
    cmp a, (r4+)
    bra n=1, @raw_return
    cmp a, (r4)
    bra n=0, @raw_return
    ld a, x
'''+'''    mod always, shr
'''*4+f'''    andi a, 003e
    ld B[a6], a
    ld a, x
    andi a, 0001
    ld r4, a6
    or a, (r4)
    ld (r4), a
    ld r4, a1
    add a, (r4)
    ld B[a7], a
    ld r4, b0
    ld a, (r4)
    mod always, shr
    mod always, shr
    ld r4, a6
    cmp a, (r4)
    bra n=1, @raw_left_done
    bra z=1, @raw_left_done
    ld (r4), a
    ld r4, a3
    ld a, (r4)
    ld B[a2], a
raw_left_done:
    ld r4, b1
    ld a, (r4)
    mod always, shr
    mod always, shr
    ld r4, a7
    cmp a, (r4)
    bra n=0, @raw_right_done
    ld (r4), a
    ld r4, a3
    ld a, (r4)
    ld B[a4], a
raw_right_done:
    ld r4, a7
    ld a, (r4)
    ld r4, a6
    sub a, (r4)
    bra n=1, @raw_return
    bra z=1, @raw_return
    ld r6, a
    ld a, (r4)
    addi a, a100
    ld a, (a)
    ld x, a
    ld r4, a5
    ld a, (r4)
    addi a, a000
    ld a, (a)
    add a, x
    ld r4, 01
    add a, (r4)
    ld ext6, a
    ld ext6, 4418
    ld ext4, -
    ld r4, a2
    ld x, (r4+)
    ld y, (r4+)
    ld a, (r4)
    ld B[05], a
    ld a, r6
    cmpi 01
    bra z=0, @raw_write
    ld a, x
    ld r4, 05
    and a, (r4)
    ld x, a
raw_write:
    call always, {writer:04x}
raw_return:
    ret
org f000
viewport_cache_blit:
    ld ext7, 0000
    ld a, 0000
    ld B[3b], a
viewport_blit_row:
    ld r4, 37
    ld a, (r4)
    ld r4, 3b
    add a, (r4)
    ld B[3c], a
    ld r4, b2
    cmp a, (r4+)
    bra n=1, @viewport_blit_next_row
    cmp a, (r4)
    bra n=0, @viewport_blit_next_row
    ld a, 0000
    ld B[3e], a
viewport_blit_word:
    ld r4, 3e
    ld a, (r4)
    mod always, shl
    mod always, shl
    ld r4, 36
    add a, (r4)
    ld B[3d], a
    ld r4, b0
    cmp a, (r4+)
    bra n=1, @viewport_blit_next_word
    cmp a, (r4)
    bra n=0, @viewport_blit_next_word
    ld r4, 3b
    ld a, (r4)
    mod always, shl
    ld r4, 0d
    add a, (r4)
    addi 20
    ld B[3f], a
    ld r4, 3e
    ld a, (r4)
    andi a, 0002
'''+'''    mod always, shl
'''*4+'''    ld r4, 3f
    add a, (r4)
    ld B[3f], a
    ld r4, 3e
    ld a, (r4)
    andi a, 0001
    ld r4, 3f
    add a, (r4)
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld a, ext2
    ld B[3f], a
    ld r4, 3d
    ld a, (r4)
    mod always, shr
    mod always, shr
    addi a, a100
    ld a, (a)
    ld x, a
    ld r4, 3c
    ld a, (r4)
    addi a, a000
    ld a, (a)
    add a, x
    ld r4, 01
    add a, (r4)
    ld ext6, a
    ld ext6, 4418
    ld ext4, -
    ld r4, 3f
    ld ext4, (r4)
viewport_blit_next_word:
    ld r4, 3e
    ld a, (r4)
    addi 01
    ld (r4), a
    ld r4, 38
    cmp a, (r4)
    bra n=1, @viewport_blit_word
viewport_blit_next_row:
    ld r4, 3b
    ld a, (r4)
    addi 01
    ld (r4), a
    ld r4, 39
    cmp a, (r4)
    bra n=1, @viewport_blit_row
    ret
'''

def clip_helpers(symbols):
    row=symbols['viewport_row_gate']+1;span=symbols['row_ordered']+1
    return f'''org f300
viewport_force_clip:
    ld a, 0001
    bra always, f310
org f310
viewport_set_gates:
    ld r4, bf
    cmp a, (r4)
    bra z=1, @viewport_gates_return
    ld (r4), a
    cmpi 00
    bra z=0, @viewport_clipped_targets
    ld x, {symbols['viewport_row_inside']:04x}
    ld y, {symbols['viewport_span_inside']:04x}
    bra always, @viewport_write_gates
viewport_clipped_targets:
    ld x, {symbols['viewport_row_test']:04x}
    ld y, {symbols['viewport_span_test']:04x}
viewport_write_gates:
    ld ext6, {0x8000+row:04x}
    ld ext6, 081c
    ld ext4, -
    ld ext4, x
    ld ext6, {0x8000+span:04x}
    ld ext6, 081c
    ld ext4, -
    ld ext4, y
viewport_gates_return:
    ret
'''

def pack_source(original):
    from cockpit_horizontal import pack_source as fixed
    text=fixed(original,dict(x=0,y=16,w=8,h=128))
    init='''    ld ext6, f930
    ld ext6, 0818
    ld -, ext1
    ld st, 0020
    ld a, ext1
    cmpi a, 5650
    bra z=0, @bad_viewport
'''
    for i in range(1,13):init+=f'    ld a, ext1\n    ld B[{0x10+i:02x}], a\n'
    text=text.replace('    ld ext6, f920\n',init+'    ld ext6, f920\n',1)
    for address in ['55a0','5080']:
        text=text.replace('    ld a, '+address+'\n    ld B[09], a',
                          '    ld r4, 15\n    ld a, (r4)\n    addi a, '+address+'\n    ld B[09], a',1)
    text=text.replace('    addi a, 0400\n','    ld r5, 18\n    add a, (r5)\n',1)
    text=text.replace('    cmpi a, 0010\n','    ld r5, 17\n    cmp a, (r5)\n',1)
    assert text.count('    ld a, 0002\n    ld B[0e], a')==2
    text=text.replace('    ld a, 0002\n    ld B[0e], a','    ld r5, 19\n    ld a, (r5)\n    ld B[0e], a')
    text=text.replace('    addi a, 03e0\n','    ld r5, 1a\n    add a, (r5)\n',1)
    text=text.replace('    addi 40\n    bra always, @name_cursor','    ld r5, 1b\n    add a, (r5)\n    bra always, @name_cursor',1)
    return text+'''\nbad_viewport:
    ld ext3, dead
    bra always, 0420
'''

def playable_sources(span_source,helper_source,packed_source):
    """The playable build can restore its original 256x160 chase viewport.

    Keep the qualified placement-trial ABI and sources byte-identical unless
    explicitly requested. Rows remain aligned to paired 8px tiles.
    """
    helper_source=helper_source.replace('    ld a, 0008\n    ld B[b7], a', '''    ld r4, b3
    ld a, (r4)
    ld r4, b2
    sub a, (r4)
    mod always, shr
    mod always, shr
    mod always, shr
    mod always, shr
    ld B[b7], a''',1)
    helper_source=helper_source.replace('''    cmpi a, 0010
    bra z=0, @viewport_invalid
    ld a, (r4)
    cmpi a, 0090
    bra z=0, @viewport_invalid''','''    andi a, 000f
    bra z=0, @viewport_invalid
    ld a, (r4)
    cmpi a, 00a1
    bra n=0, @viewport_invalid
    andi a, 000f
    bra z=0, @viewport_invalid''',1)
    for address in ['55a0','5080']:
        old='    ld r4, 15\n    ld a, (r4)\n    addi a, '+address
        # name map row = top/8, at 32 words per logical row.
        new='''    ld r5, 13
    ld a, (r5)
    mod always, shl
    mod always, shl
    mod always, shl
    ld r5, 15
    add a, (r5)
    addi a, '''+format(int(address,16)-128,'04x')
        assert old in packed_source
        packed_source=packed_source.replace(old,new,1)
    return span_source,helper_source,packed_source

def install(rom,directory,playable=False,vehicle=False,replay=False):
    """Build one shared raster/packing program for every vehicle descriptor."""
    import subprocess,re,struct
    from pathlib import Path
    from project_paths import ROOT
    from svp_kernels import sources
    from overlay_loader import LENGTH_TABLE_WORD
    from rom_layout import HORIZON_START,HORIZON_END,svp_program_word
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    asm=ROOT/'.cache/tooling/ssp16asm/release/ssp16asm'
    def assemble(name,source):
        p=directory/(name+'.svp');b=directory/(name+'.bin');p.write_text(source)
        r=subprocess.run([str(asm),str(p),str(b)],cwd=ROOT,check=True,capture_output=True,text=True)
        assert 'Application error'not in r.stdout,r.stdout
        symbols={k:int(v,16)for k,v in re.findall(r'(?m)^(\w+) -> ([0-9A-Fa-f]+)$',r.stdout)}
        return b.read_bytes(),symbols
    base=sources();span_source=raster_source(base['span_renderer'])
    if vehicle:
        from vehicle_render import raster
        span_source=raster(span_source)
    if replay and vehicle:
        import pmin_raster
        span_source=pmin_raster.raster_source(span_source)
    span,symbols=assemble('viewport-span',span_source)
    assert symbols['viewport_clear_blocks_end']<=0x380 and symbols['pattern_ready']<0x380 and symbols['wheel_begin']==0x380 and len(span)<=2048,symbols
    from edge_slopes import install as install_slopes, SELECTED
    install_slopes(rom, SELECTED, symbols, allow_relocation=True)
    # Only these two branch operands are mutable. Never patch an opcode,
    # the wheel entry/cache region, program ROM or an unbounded address.
    for gate,target in [('viewport_row_gate','viewport_row_test'),('row_ordered','viewport_span_test')]:
        operand=symbols[gate]+1
        assert operand<0x380 and struct.unpack_from('>H',span,operand*2)[0]==symbols[target]
    assert all(0<=symbols[name]<0x380 for name in ['viewport_row_inside','viewport_span_inside'])
    line=base['span_renderer'].split('line:\n',1)[1].split('line_pixel:\n',1)[0]
    line=line.replace('call always, @init_pattern',f"call always, {symbols['init_pattern']:04x}")
    helper_text=helpers(symbols)+clip_helpers(symbols)+'\norg f500\nviewport_line_init:\n'+line+'    ret\n'
    if vehicle:
        # Raw-span scratch must not alias the persistent actor cache context.
        import re as _re
        start=helper_text.index('org ee00\n');end=helper_text.index('org f000\n',start)
        raw=helper_text[start:end]
        for i in range(8):
            raw=raw.replace(f'B[a{i:x}]',f'B[8{i:x}]')
            raw=_re.sub(r'(?<=, )a'+str(i)+r'(?=\n)',f'8{i:x}',raw)
        helper_text=helper_text[:start]+raw+helper_text[end:]
    packed_text=pack_source((ROOT/'src/svp/tile_pack.svp').read_text())
    if playable:_,helper_text,packed_text=playable_sources('',helper_text,packed_text)
    if replay:
        # The replay scissor ends after an odd number of tile rows.
        # The paired clear/pack still covers the final, transparent half.
        begin = '    sub a, (r4)\n    mod always, shr'
        check = '    cmpi a, 00a1\n    bra n=0, @viewport_invalid\n    andi a, 000f'
        assert begin in helper_text and check in helper_text
        helper_text = helper_text.replace(begin, '    sub a, (r4)\n    addi 0f\n    mod always, shr', 1)
        helper_text = helper_text.replace(check, check.replace('000f', '0007'), 1)
    if replay and vehicle:
        packed_text=pmin_raster.pack_source(packed_text)
        helper_text=pmin_raster.helpers(helper_text,symbols)
        header = '    ld r4, 81\n    ld a, (r4)\n    cmpi a, 0001\n'
        assert helper_text.count(header) == 1
        helper_text = helper_text.replace(header, header.replace(
            '    cmpi a, 0001\n', '    cmpi a, 0000\n    bra n=1, ef00\n    cmpi a, 0001\n'))
        helper_text += '\n' + (ROOT/'src/svp/crash_fire.svp').read_text()
    helper,hs=assemble('viewport-helpers',helper_text)
    svp_program_word(0x1d800,len(helper)-0x1d800)
    assert hs['viewport_return']<0xee00 and hs['raw_return']<0xf000
    if replay and vehicle:
        assert hs['raw_return']<0xef00 and hs['fire_stamp_end']<=0xf000
    wheel,wheel_labels=assemble('viewport-wheel',wheel_source(base['wheel']))
    horizon_word=svp_program_word(HORIZON_START,HORIZON_END-HORIZON_START)
    assert wheel_labels['wheel_octagon_return']<horizon_word and HORIZON_END<=2*wheel_labels['wheel_next'], 'Wheel code overlaps reserved horizon ROM'
    from tile_pack_pipeline import editor_source
    packed,packed_symbols=assemble('viewport-pack',editor_source(packed_text))
    pack_words=packed_symbols['editor_pack_end'];assert pack_words<=0x280
    assert len(packed)<=2048 and len(wheel)<=0x1a000
    rom[0x18000:len(wheel)]=wheel[0x18000:]
    rom[0x1a800:0x1b000]=span.ljust(2048,b'\0')
    rom[0x1d000:0x1d800]=packed.ljust(2048,b'\0')
    assert not any(rom[0x1d800:len(helper)]),'Viewport helper ROM area is occupied'
    rom[0x1d800:len(helper)]=helper[0x1d800:]
    for index,words in [(2,len(span)//2),(5,pack_words),(7,len(packed)//2)]:struct.pack_into('>H',rom,LENGTH_TABLE_WORD*2+index*2,words)
    return dict(span_words=len(span)//2,pack_words=pack_words,editor_ui_words=len(packed)//2,helper_bytes=len(helper)-0x1d800,iram_symbols=symbols)
