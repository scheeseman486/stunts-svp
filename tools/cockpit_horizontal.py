"""Native-pixel horizontal selection for the static cockpit runtime.

The raster/projection remain 256x160. Packing selects tile-aligned columns,
retaining their original screen coordinates, focal length and background scroll.
"""

def bounds(view):
    x, y, w, h = (view[k] for k in ('x','y','w','h'))
    if any(type(n) is not int for n in (x,y,w,h)) or y != 16 or h != 128 or x < 0 or w < 8 or x+w > 256 or x%8 or w%8:
        raise ValueError('Runtime rectangle requires tile-aligned x/width, y=16, h=128')
    return x//8, w//8

def tile_indices(view):
    left, cols = bounds(view)
    return [64 + pair*64 + left*2 + i for pair in range(8) for i in range(cols*2)]

def pack_source(original, view):
    left, cols = bounds(view)
    def change(old,new):
        nonlocal original
        assert original.count(old)==1,(old,original.count(old))
        original=original.replace(old,new,1)
    change('    ld a, 5520','    ld a, '+format(0x55a0+left,'04x'))
    change('    ld a, 5000\n    ld B[09], a','    ld a, '+format(0x5080+left,'04x')+'\n    ld B[09], a')
    change('    ld r4, 01\n    ld a, (r4)\n    ld ext6, a',
           '    ld r4, 02\n    ld a, (r4)\n    addi a, '+format(0x400+left*32,'04x')+'\n    ld (r4), a\n    ld ext6, a')
    change('    cmpi a, 0280','    cmpi a, '+format(cols*16,'04x'))
    if cols!=32:
        change('    ld B[04], a','    ld B[04], a\n    ld a, '+format(cols*2,'04x')+'\n    ld B[0e], a\n    ld a, 0000')
        change('    ld r4, 04\n    ld a, (r4)\n    andi 01',
               '    ld r4, 0e\n    ld a, (r4)\n    subi 01\n    ld (r4), a\n    bra z=1, @next_pair\n    ld r4, 04\n    ld a, (r4)\n    andi 01')
        change('    ld a, (r4)\n    andi 3f\n    cmpi 3f\n    bra z=1, @next_pair\n','')
        change('next_pair:\n    ld r4, 09\n    ld a, (r4)\n    addi 21',
               'next_pair:\n    ld a, '+format(cols*2,'04x')+'\n    ld B[0e], a\n    ld r4, 02\n    ld a, (r4)\n    addi a, '+format((32-cols)*32,'04x')+'\n    ld (r4), a\n    addi 10\n    ld ext6, a\n    ld ext6, 0818\n    ld -, ext4\n    ld r4, 09\n    ld a, (r4)\n    addi '+format(65-cols,'02x'))
    from tile_pack_pipeline import source
    return source(original)
