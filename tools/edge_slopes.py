"""Exact SVP slope tables; midpoint coding preserves floor rounding under sign.

The selected format retains nonnegative deltas at odd heights. Two program-ROM
directory arrays map each height to its row and a suffix of arithmetic shifts.
The temporary return-stack dispatch consumes the same depth as step_prepare;
Y remains one for the complete address/product/half-pixel path.
"""
import struct
import re

TABLE_START = 0x40000
DIRECTORY_START = 0x17c00
DIRECTORY_BYTES = 960
MODES = ('full', 'full-fast', 'reflection', 'odd', 'combined')
SELECTED = 'combined'
TABLE_END = 0x54140


def layout(mode):
    if mode in ('full', 'full-fast'):
        return dict(mode=mode,table_bytes=160*513*4,directory_bytes=0,end=0x90280)
    rows=80 if mode in ('odd','combined') else 160
    columns=257 if mode in ('reflection','combined') else 513
    size=rows*columns*4
    return dict(mode=mode,table_bytes=size,directory_bytes=(640 if mode=='combined' else DIRECTORY_BYTES),end=TABLE_START+size)


def tables(mode, symbols=None):
    meta=layout(mode)
    if mode in ('full','full-fast'):
        return b''.join(struct.pack('>i',dx*65536//dy)for dy in range(1,161)for dx in range(-256,257)),b''
    folded=mode in ('reflection','combined')
    odds=mode in ('odd','combined')
    heights=list(range(1,161,2))if odds else list(range(1,161))
    deltas=range(257)if folded else range(-256,257)
    values=[]
    for dy in heights:
        for dx in deltas:
            n=dx*65536;q,r=divmod(n,dy)
            values.append(2*q+bool(r)if folded else q)
    high=[];low=[];shifts=[]
    for dy in range(1,161):
        shift=(dy&-dy).bit_length()-1 if odds else 0
        row=(dy>>shift)//2 if odds else dy-1
        address=TABLE_START//2+row*len(deltas)*2+(0 if folded else 512)
        high.append(0x0800+(address>>16));low.append(address&65535);shifts.append((symbols['slope_shift_done']-shift-int(folded)) if symbols else shift+int(folded))
    directory=struct.pack('>320H',*low,*shifts)if mode=='combined' else struct.pack('>480H',*high,*low,*shifts)
    table=b''.join(struct.pack('>i',v)for v in values)
    assert len(table)==meta['table_bytes'] and len(directory)==meta['directory_bytes']
    return table,directory


def install(rom,mode,symbols=None,allow_relocation=False):
    table,directory=tables(mode,symbols)
    rewrite_table=True
    if allow_relocation:
        assert mode==SELECTED
        if rom[TABLE_START:TABLE_START+len(table)]==table:
            # Live installation follows ELF packing. The reclaimed tail may
            # already contain CPU assets and must never be cleared here.
            rewrite_table=False
        else:
            # Historical renderer probes contain a known full table. Permit
            # conversion only when every old table byte is accounted for.
            legacy,_=tables('full')
            assert rom[TABLE_START:0x90280]==legacy, 'Unrecognized slope table'
    if directory:
        assert symbols is not None, 'Slope dispatch addresses require assembled raster symbols'
        old=rom[DIRECTORY_START:DIRECTORY_START+len(directory)]
        if any(old):
            # A later viewport install relocates only its shift-dispatch words.
            stable=len(directory)-320
            assert allow_relocation and old[:stable]==directory[:stable], 'Slope directory overlaps SVP code'
            assert all(0<=w[0]<0x400 for w in struct.iter_unpack('>H',old[stable:])), 'Invalid previous slope dispatch'
        rom[DIRECTORY_START:DIRECTORY_START+len(directory)]=directory
    if rewrite_table:
        rom[TABLE_START:0x90280]=bytes(0x90280-TABLE_START)
        rom[TABLE_START:TABLE_START+len(table)]=table
    return layout(mode)


def source(original,mode):
    assert mode in MODES
    if mode=='full':return original
    begin=original.index('    subi 01\n',original.index('    bra z=1, @edge_horizontal\n'))
    finish=original.index('edge_no_round_carry:\n',begin)
    read_end=original.index('    ld x, a\n    ld r4, 95\n',begin)
    if mode=='full-fast':
        lookup=original[begin:read_end]+'''    ld x, a
    ld r4, 95
    ld a, (r4)
    ld ext7, x
'''
    else:
        folded=mode in ('reflection','combined')
        lookup='''    subi 01
    ld r6, a
    ld r4, 92
    ld a, (r4)
    ld r4, 90
    sub a, (r4)
'''
        if folded:lookup+='''    ld B[9f], a
    mod n=1, neg
'''
        lookup+='''    ld x, a
    ld y, 0001
    ld a, r6
    addi a, bea0
    ld ext7, (a)
    ld a, r6
    addi a, be00
    ld a, (a)
    add a, p
    ld ext6, ext7
    ld ext6, a
    ld -, ext2
    ld a, r6
    addi a, bf40
    ld stack, (a)
'''
        if mode=='combined':
            lookup=lookup.replace('    ld a, r6\n    addi a, be00\n    ld a, (a)\n','    ld a, 0802\n').replace('addi a, bea0','addi a, be00').replace('addi a, bf40','addi a, bea0')
        if folded:lookup+='''    dw 079f # ld a, B[9f]; previous pointer is dead
    cmpi 00
'''
        lookup+='''    ld a, ext2
    ld ext7, ext2
'''
        if folded:lookup+='    mod n=1, neg\n'
        lookup+='    ret\n'
        for shift in range(8,0,-1):lookup+=f'slope_shift_{shift}:\n    mod always, shr\n'
        lookup+='''slope_shift_done:
    ld B[95], a
    ld r4, 96
    ld (r4), ext7
'''
    # floor(q/2)+0x7fff == floor((q+65534)/2), including negative
    # slopes. The full 32-bit add replaces the old fractional carry branch.
    center='''    ld x, 7fff
    ld y, 0001
    add a, p
    mod always, shr
    ld r4, 90
    add a, (r4)
    ld B[97], a
    ld r4, 98
    ld (r4), ext7
'''
    if mode!='full-fast':center=center.replace('    ld y, 0001\n','')
    # R1 is dead between wheel expansion and raster stepping. The wheel ROM
    # initializes it before use and does not read it during wheel_resume.
    # Holding the height there leaves the output pointer in R6 throughout.
    assert not re.search(r'\br1\b',original)
    if mode!='full-fast':
        lookup=lookup.replace('ld r6, a','ld r1, a').replace('ld a, r6','ld a, r1')
    text=original[:begin]+lookup+center+original[finish:]
    # R5 remains the edge-index pointer for the complete horizontal-edge
    # walk. It is not overwritten until step_prepare, after that walk ends.
    # Keep it live instead of saving/reloading it on every candidate vertex.
    old='''edge_init:
    ld a, r5
    ld B[9c], a
    ld a, r6
    ld B[9d], a
edge_horizontal:
    ld r4, 9c
    ld a, (r4)
    ld r5, a
'''
    assert text.count(old)==1
    walk=text.split('edge_horizontal:\n',1)[1].split('    bra z=1, @edge_horizontal\n',1)[0]
    assert walk.count('ld r5,')==1
    # The entries now have identical work. Use one label; this assembler does
    # not resolve consecutive label aliases reliably.
    text=text.replace(old,'edge_init:\n',1).replace('@edge_horizontal','@edge_init')
    restore='    ld r4, 9d\n    ld a, (r4)\n    ld r6, a\n'
    assert text.count(restore)==1
    return text.replace(restore,'',1)
