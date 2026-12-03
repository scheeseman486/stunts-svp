"""Exact geometry reuse backed by the already verified actor packet cache."""

def source(batch_complete):
    return CODE.replace('BATCH_COMPLETE',f'{batch_complete:04x}')+SELECTOR

CODE='''org a700
vehicle_geometry_begin:
    ld ext7, 0000
    ld r4, 80
    ld a, (r4)
    cmpi a, f200
    bra z=1, @vehicle_geometry_player
    cmpi a, f480
    bra z=0, @vehicle_geometry_miss
    ld a, fd00
    ld B[a0], a
    ld a, e900
    bra always, @vehicle_geometry_slot
vehicle_geometry_player:
    ld a, fa00
    ld B[a0], a
    ld a, e000
vehicle_geometry_slot:
    ld B[a1], a
    ld r4, 82
    ld a, (r4)
    ld x, a
    mod always, shl
    add a, x
    addi 12
    ld B[a2], a
    ld r4, a0
    ld a, (r4)
    ld ext6, a
    ld ext6, 0818
    ld ext3, -
    ld ext3, 474b
    ld r4, a2
    ld ext3, (r4)
    ld ext3, 0000
    ld r4, a0
    ld a, (r4)
    addi 20
    ld ext6, a
    ld ext6, 0818
    ld ext3, -
    ld r4, 80
    ld ext3, (r4)
    ld r4, 82
    ld ext3, (r4)
    ld r4, 84
    ld ext3, (r4+)
    ld ext3, (r4+)
    ld ext3, (r4)
    ld r4, 88
    ld ext3, (r4)
    ld r4, f1
    ld a, (r4)
    addi 14
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld x, 000c
    ld a, 03f9
    call always, a780
    ld r4, 80
    ld a, (r4)
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld r4, a2
    ld a, (r4)
    subi 12
    ld x, a
    call always, 03f9
    call always, @vehicle_geometry_lookup
    ret
vehicle_geometry_miss:
    ld a, 0000
    ret
vehicle_geometry_begin_end:
    ret
org ae80
vehicle_geometry_lookup:
    ld r4, a1
    ld a, (r4)
    ld ext6, a
    ld ext6, 0818
    ld -, ext3
    ld r4, c0
    ld x, 0017
vehicle_geometry_header:
    ld a, ext3
    ld (r4+), a
    ld a, x
    subi 01
    ld x, a
    bra z=0, @vehicle_geometry_header
    ld r4, c0
    ld a, (r4)
    cmpi a, 5643
    bra z=0, @vehicle_geometry_miss
    ld r4, cd
    ld a, (r4)
    cmpi 01
    bra z=0, @vehicle_geometry_miss
    ld r4, cc
    ld a, (r4)
    ld r4, a2
    cmp a, (r4)
    bra z=0, @vehicle_geometry_miss
    ld r4, a0
    ld a, (r4)
    addi 20
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld r4, a1
    ld a, (r4)
    addi 40
    ld ext6, a
    ld ext6, 0818
    ld -, ext3
    ld r4, a2
    ld x, (r4)
    call always, 03ee
    bra z=0, @vehicle_geometry_miss
    ld r4, f4
    ld a, (r4)
    ld r4, c1
    add a, (r4)
    cmpi a, 9001
    bra n=0, @vehicle_geometry_miss
    ld B[a4], a
    ld r4, d6
    ld a, (r4)
    ld x, a
    mod always, shl
    mod always, shl
    add a, x
    ld r4, f5
    add a, (r4)
    cmpi a, ca01
    bra n=0, @vehicle_geometry_miss
    ld B[a5], a
    ld r4, a1
    ld a, (r4)
    ld r4, a2
    add a, (r4)
    addi 40
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld r4, f4
    ld a, (r4)
    ld ext6, a
    ld ext6, 0818
    ld ext3, -
    ld r4, c1
    ld x, (r4)
    call always, 03f9
    call always, @vehicle_geometry_records
    ld ext6, f801
    ld ext6, 0818
    ld ext3, -
    ld r4, a4
    ld ext3, (r4+)
    ld ext3, (r4)
    ld r4, ce
    ld x, 0007
vehicle_geometry_report:
    ld a, (r4+)
    ld ext3, a
    ld a, x
    subi 01
    ld x, a
    bra z=0, @vehicle_geometry_report
    ld a, 0003
    ld B[f0], a
    ld a, 0001
    ret
vehicle_geometry_lookup_end:
    ret
org a580
vehicle_geometry_complete:
    ld ext7, 0000
    ld r4, f0
    ld a, (r4)
    cmpi 03
    bra z=0, BATCH_COMPLETE
    ld r4, f1
    ld a, (r4)
    ld ext6, a
    ld ext6, 0018
    ld -, ext2
    ld a, ext2
    cmpi a, f200
    bra z=1, @vehicle_report_player
    cmpi a, f480
    bra z=0, BATCH_COMPLETE
    ld a, fd02
    bra always, @vehicle_report_slot
vehicle_report_player:
    ld a, fa02
vehicle_report_slot:
    ld B[a0], a
    addi 01
    ld ext6, a
    ld ext6, 0818
    ld ext3, -
    ld ext6, f803
    ld ext6, 0818
    ld -, ext2
    ld x, 0007
vehicle_report_copy:
    ld a, ext2
    ld ext3, a
    ld a, x
    subi 01
    ld x, a
    bra z=0, @vehicle_report_copy
    ld ext6, f804
    ld ext6, 0018
    ld -, ext2
    ld a, ext2
    cmpi 00
    bra z=0, @vehicle_report_ineligible
    ld ext6, f809
    ld ext6, 0018
    ld -, ext2
    ld a, ext2
    cmpi 00
    bra z=0, @vehicle_report_ineligible
    ld a, 0001
    bra always, @vehicle_report_eligible
vehicle_report_ineligible:
    ld a, 0000
vehicle_report_eligible:
    ld x, a
    ld r4, a0
    ld a, (r4)
    ld ext6, a
    ld ext6, 0018
    ld ext3, -
    ld ext3, x
    bra always, BATCH_COMPLETE
vehicle_geometry_complete_end:
    ret
org af80
vehicle_geometry_records:
    ld r4, a1
    ld a, (r4)
    addi 20
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld r4, f5
    ld a, (r4)
    ld ext6, a
    ld ext6, 0818
    ld ext4, -
    ld r4, f4
    ld a, (r4)
    ld B[a7], a
    ld r4, 87
    ld y, (r4)
    ld r4, d6
    ld x, (r4)
vehicle_geometry_record:
    ld ext4, 0000
    ld ext4, y
    ld r4, a7
    ld a, (r4)
    ld ext4, a
    ld a, ext2
    ld ext4, a
    andi a, 07ff
    add a, (r4)
    ld (r4), a
    ld ext4, ffff
    ld a, y
    addi 01
    ld y, a
    ld a, x
    subi 01
    ld x, a
    bra z=0, @vehicle_geometry_record
    ret
vehicle_geometry_records_end:
    ret
'''

SELECTOR = """org a780
vehicle_geometry_select:
    ld B[fa], a
    ld a, x
    ld B[f9], a
    ld r4, ff
    ld a, (r4)
    cmpi 01
    bra z=1, @vehicle_geometry_resume
    ld a, @vehicle_geometry_resume
    ld B[fe], a
    ld a, 0001
    ld B[ff], a
    ld a, d000
    ld B[fd], a
    bra always, 04c0
vehicle_geometry_resume:
    ld st, 0060
    ld r4, f9
    ld x, (r4)
    ld r4, fa
    ld a, (r4)
    ld pc, a
vehicle_geometry_select_end:
    ret
"""
STREAMS = """org 03ee
vehicle_geometry_compare:
    ld a, ext2
    ld y, ext3
    cmp a, y
    bra z=0, @vehicle_geometry_compare_return
    ld a, x
    subi 01
    ld x, a
    bra z=0, @vehicle_geometry_compare
vehicle_geometry_compare_return:
    ret
vehicle_geometry_copy:
    ld ext3, ext2
    ld a, x
    subi 01
    ld x, a
    bra z=0, @vehicle_geometry_copy
    ret
"""
