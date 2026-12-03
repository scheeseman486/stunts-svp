"""Exact SVP cloud packet reuse in the unused tail of tile dictionary scratch."""
import re
import struct
import subprocess
from project_paths import ROOT


def install(rom,directory):
    from geometry_pipeline import direct_ram
    from overlay_loader import dispatcher_source
    directory.mkdir(parents=True,exist_ok=True)
    assembler=ROOT/'.cache/tooling/ssp16asm/release/ssp16asm'
    def assemble(name,text):
        src=directory/(name+'.svp');dest=directory/(name+'.bin');src.write_text(text)
        p=subprocess.run([assembler,src,dest],cwd=ROOT,check=True,capture_output=True,text=True)
        assert 'Application error'not in p.stdout,p.stdout
        return dest.read_bytes(),{k:int(v,16)for k,v in re.findall(r'(?m)^(\w+) -> ([0-9A-Fa-f]+)$',p.stdout)}
    _,labels=assemble('dispatcher-labels',dispatcher_source())
    complete=labels['batch_complete']
    assert struct.unpack_from('>2H',rom,0xf700*2)==(0x4800,0xa700)
    assert struct.unpack_from('>7H',rom,0xa580*2)==(0x08f0,0,0x1cf0,0x0330,0x7803,0x4c50,complete)
    assert '5A00..5C7F' in (ROOT/'src/svp/tile_pack.svp').read_text()
    source=CODE.replace('COMPLETE',f'{complete:04x}')
    # The first cloud is reached while matrix IRAM may still be resident.
    # Reuse the existing guarded geometry-work selector for its stream loops.
    for entry in ['03ee','03f9']:
        source=source.replace('    call always, '+entry,
                              '    ld a, '+entry+'\n    call always, a780')
    binary,symbols=assemble('cloud-packets',direct_ram(source)[0])
    assert symbols['cloud_end']<=0xc000,(symbols['cloud_end'],hex(symbols['cloud_end']))
    assert not any(rom[0xba00*2:len(binary)]),'Cloud helper overlaps existing SVP ROM'
    rom[0xba00*2:len(binary)]=binary[0xba00*2:]
    struct.pack_into('>H',rom,0xf701*2,symbols['cloud_begin'])
    struct.pack_into('>2H',rom,0xa580*2,0x4c00,symbols['cloud_complete'])
    return dict(helper_rom_words=[0xba00,len(binary)//2],symbols=symbols,
                persistent_dram_word_ranges=[[0x5c80,0x5e40],[0x5e40,0x6000]],
                slot_words=448,header_words=32,packet_capacity_words=416,
                key='immutable ROM mesh and face source plus all twelve completed transform words',
                eligibility='first two cloud instances; no CPU fallbacks/errors; <=416 packet words; <=48 commands',
                copied_packets_exact=True,no_additional_iram_overlay=True)


CODE=r'''org ba00
cloud_begin:
    ld st, 0060
    ld ext7, 0000
    ld r4, f1
    ld a, (r4)
    addi 2a
    ld ext6, a
    ld ext6, 0018
    ld -, ext2
    ld a, ext2
    cmpi a, 5c80
    bra z=1, @cloud_slot
    cmpi a, 5e40
    bra z=0, a700
cloud_slot:
    ld B[d0], a
    ld ext6, a
    ld ext6, 0818
    ld -, ext3
    ld a, ext3
    cmpi a, 434c
    bra z=0, @cloud_miss
    ld r4, d0
    ld a, (r4)
    addi 08
    ld ext6, a
    ld ext6, 0818
    ld -, ext3
    ld r4, f1
    ld a, (r4)
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld x, 0003
    call always, 03ee
    bra z=0, @cloud_miss
    ld r4, f1
    ld a, (r4)
    addi 04
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld x, 0003
    call always, 03ee
    bra z=0, @cloud_miss
    ld r4, f1
    ld a, (r4)
    addi 14
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld x, 000c
    call always, 03ee
    bra z=0, @cloud_miss
    # Read the bounded saved report. Key excludes descriptor scratch/order.
    ld r4, d0
    ld a, (r4)
    addi 01
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld r4, d1
    ld x, 0007
cloud_report_read:
    ld a, ext2
    ld (r4+), a
    ld a, x
    subi 01
    ld x, a
    bra z=0, @cloud_report_read
    ld r4, d1
    ld a, (r4)
    cmpi 00
    bra n=1, @cloud_miss
    cmpi a, 01a1
    bra n=0, @cloud_miss
    ld r4, f4
    add a, (r4)
    cmpi a, 9001
    bra n=0, @cloud_miss
    ld B[d8], a
    ld r4, d2
    ld a, (r4)
    cmpi 00
    bra n=1, @cloud_miss
    cmpi 31
    bra n=0, @cloud_miss
    ld r4, d3
    ld a, (r4)
    cmpi 00
    bra n=1, @cloud_miss
    cmpi 04
    bra n=0, @cloud_miss
    ld x, a
    mod always, shl
    mod always, shl
    add a, x
    ld r4, f5
    add a, (r4)
    cmpi a, ca01
    bra n=0, @cloud_miss
    ld B[d9], a
    ld r4, d1
    ld a, (r4)
    cmpi 00
    bra z=1, @cloud_hit_records
    ld x, a
    ld r4, d0
    ld a, (r4)
    addi 20
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld r4, f4
    ld a, (r4)
    ld ext6, a
    ld ext6, 0818
    ld ext3, -
    call always, 03f9
cloud_hit_records:
    ld r4, f4
    ld a, (r4)
    ld B[da], a
    ld r4, 87
    ld a, (r4)
    ld B[db], a
    ld r4, d3
    ld a, (r4)
    ld B[dc], a
    cmpi 00
    bra z=1, @cloud_hit_report
    ld r4, d0
    ld a, (r4)
    addi 1a
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld r4, f5
    ld a, (r4)
    ld ext6, a
    ld ext6, 0818
    ld ext4, -
cloud_hit_record:
    ld ext4, 0000
    ld r4, db
    ld a, (r4)
    ld ext4, a
    addi 01
    ld (r4), a
    ld r4, da
    ld a, (r4)
    ld ext4, a
    ld a, ext2
    ld ext4, a
    andi a, 07ff
    add a, (r4)
    ld (r4), a
    ld ext4, ffff
    ld r4, dc
    ld a, (r4)
    subi 01
    ld (r4), a
    bra z=0, @cloud_hit_record
cloud_hit_report:
    ld ext6, f801
    ld ext6, 0818
    ld ext3, -
    ld r4, d8
    ld ext3, (r4+)
    ld ext3, (r4)
    ld r4, d2
    ld ext3, (r4)
    ld ext3, 0000
    ld r4, d4
    ld ext3, (r4+)
    ld ext3, (r4+)
    ld ext3, (r4+)
    ld ext3, (r4)
    ld ext3, 0000
    ld r4, f1
    ld a, (r4)
    addi 2b
    ld ext6, a
    ld ext6, 0018
    ld ext3, -
    ld ext3, 0001
    ld r4, d0
    ld a, (r4)
    addi 1d
    call always, @cloud_counter
    ld a, 0003
    ld B[f0], a
    ld a, 0001
    ret
cloud_miss:
    ld r4, d0
    ld a, (r4)
    ld ext6, a
    ld ext6, 0018
    ld ext3, -
    ld ext3, 0000
    addi 08
    ld ext6, a
    ld ext6, 0818
    ld ext3, -
    ld r4, 80
    ld ext3, (r4+)
    ld ext3, (r4+)
    ld ext3, (r4)
    ld r4, 84
    ld ext3, (r4+)
    ld ext3, (r4+)
    ld ext3, (r4)
    ld r4, f1
    ld a, (r4)
    addi 14
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld x, 000c
    call always, 03f9
    ld r4, f1
    ld a, (r4)
    addi 2b
    ld ext6, a
    ld ext6, 0818
    ld ext3, -
    ld ext3, 0000
    ld r4, f4
    ld ext3, (r4+)
    ld ext3, (r4)
    ld a, 0000
    ret

cloud_complete:
    ld st, 0060
    ld ext7, 0000
    ld r4, f0
    ld a, (r4)
    cmpi 03
    bra z=0, a582
    ld r4, f1
    ld a, (r4)
    addi 2a
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld a, ext2
    cmpi a, 5c80
    bra z=1, @cloud_complete_slot
    cmpi a, 5e40
    bra z=0, a582
cloud_complete_slot:
    ld B[d0], a
    ld a, ext2
    cmpi 01
    bra z=1, COMPLETE
    ld a, ext2
    ld B[da], a
    ld a, ext2
    ld B[d4], a
    ld ext6, f804
    ld ext6, 0018
    ld -, ext2
    ld a, ext2
    cmpi 00
    bra z=0, COMPLETE
    ld ext6, f809
    ld ext6, 0018
    ld -, ext2
    ld a, ext2
    cmpi 00
    bra z=0, COMPLETE
    ld ext6, f801
    ld ext6, 0818
    ld -, ext2
    ld a, ext2
    ld r4, da
    sub a, (r4)
    cmpi 00
    bra n=1, COMPLETE
    cmpi a, 01a1
    bra n=0, COMPLETE
    ld B[d1], a
    ld a, ext2
    ld B[d5], a
    ld a, ext2
    cmpi 00
    bra n=1, COMPLETE
    cmpi 31
    bra n=0, COMPLETE
    ld B[d2], a
    ld a, 0000
    ld B[d3], a
    ld B[d6], a
    ld B[d7], a
    ld B[d8], a
    ld B[d9], a
cloud_scan_records:
    ld r4, d4
    ld a, (r4)
    ld r4, d5
    cmp a, (r4)
    bra z=1, @cloud_scan_done
    addi 03
    ld ext6, a
    ld ext6, 0018
    ld -, ext2
    ld a, ext2
    ld B[db], a
    andi a, 7800
    bra z=0, COMPLETE
    ld r4, db
    ld a, (r4)
    andi a, 07ff
    cmpi 00
    bra z=1, @cloud_scan_next
    ld x, a
    ld r4, d6
    add a, (r4)
    ld (r4), a
    ld r4, d8
    ld a, x
    add a, (r4)
    ld (r4), a
    ld r4, d9
    ld a, (r4)
    addi 01
    ld (r4), a
    ld r4, d7
    ld a, (r4)
    addi 01
    ld (r4), a
    cmpi 10
    call z=1, @cloud_flush_chunk
cloud_scan_next:
    ld r4, d4
    ld a, (r4)
    addi 05
    ld (r4), a
    bra always, @cloud_scan_records
cloud_scan_done:
    ld r4, d7
    ld a, (r4)
    cmpi 00
    call z=0, @cloud_flush_chunk
    ld r4, d3
    ld a, (r4)
    cmpi 04
    bra n=0, COMPLETE
    ld r4, d8
    ld a, (r4)
    ld r4, d1
    cmp a, (r4)
    bra z=0, COMPLETE
    ld r4, d9
    ld a, (r4)
    ld r4, d2
    cmp a, (r4)
    bra z=0, COMPLETE
    ld r4, d1
    ld a, (r4)
    cmpi 00
    bra z=1, @cloud_save_report
    ld x, a
    ld r4, da
    ld a, (r4)
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld r4, d0
    ld a, (r4)
    addi 20
    ld ext6, a
    ld ext6, 0818
    ld ext3, -
    call always, 03f9
cloud_save_report:
    ld r4, d0
    ld a, (r4)
    addi 01
    ld ext6, a
    ld ext6, 0818
    ld ext3, -
    ld r4, d1
    ld ext3, (r4+)
    ld ext3, (r4+)
    ld ext3, (r4)
    ld ext6, f805
    ld ext6, 0818
    ld -, ext2
    ld x, 0004
    call always, 03f9
    ld r4, d0
    ld a, (r4)
    ld ext6, a
    ld ext6, 0018
    ld ext3, -
    ld ext3, 434c
    addi 1e
    call always, @cloud_counter
    bra always, COMPLETE
cloud_flush_chunk:
    ld r4, d3
    ld a, (r4)
    cmpi 03
    bra n=0, @cloud_flush_return
    ld r4, d0
    add a, (r4)
    addi 1a
    ld ext6, a
    ld ext6, 0018
    ld ext3, -
    ld r4, d7
    ld a, (r4)
    subi 01
    mod always, shl
    mod always, shl
    mod always, shl
    mod always, shl
    mod always, shl
    mod always, shl
    mod always, shl
    mod always, shl
    mod always, shl
    mod always, shl
    mod always, shl
    ld r4, d6
    or a, (r4)
    ori a, 8000
    ld ext3, a
    ld a, 0000
    ld B[d6], a
    ld B[d7], a
    ld r4, d3
    ld a, (r4)
    addi 01
    ld (r4), a
cloud_flush_return:
    ret
cloud_counter:
    ld B[dd], a
    ld ext6, a
    ld ext6, 0018
    ld -, ext2
    ld a, ext2
    addi 01
    ld x, a
    ld r4, dd
    ld a, (r4)
    ld ext6, a
    ld ext6, 0018
    ld ext3, -
    ld ext3, x
    ret
cloud_end:
    ret
'''
