"""Exact actor pixel caching, scoped by the original shape-bounded sorter.

Packets remain unchanged. A hit requires identical packets and viewport. Misses
render into bounded temporary DRAM, then composite through the original nibble
mask write mode. CPU scene preparation can overlap this without touching caches.
"""
from vehicle_render import change

def backend(text):
    text=change(text,'    svp_error = 0;', '''    svp_error = 0;
    volatile u16 *actors=(volatile u16*)0x31f280;
    actors[0]=actors[1]=65535;actors[2]=actors[3]=0;actors[12]=0;''')
    return change(text,'        DescriptorCache *cached = descriptor_cache + (end - first);', '''        if(m->vertex_dram==0xF200 || m->vertex_dram==0xF480) {
            u16 actor=m->vertex_dram==0xF480;
            volatile u16 *actors=(volatile u16*)0x31f280;
            actors[actor]=end<<FACE_ORDER_BITS;
            if(actors[2+actor]<2)actors[2+actor]++;
        }
        DescriptorCache *cached = descriptor_cache + (end - first);''')

def sorter(text):
    text=change(text,'flatten:\n','flatten:\n    call always, fa40\n')
    needle='    ld r4, 33\n    ld a, (r4)\n    andi a, 07ff\n    ld x, a\n'
    # This location is after read_record in the flatten pass only.
    assert text.count(needle)==1
    tracking='''    ld r4, 31
    ld a, (r4)
    andi a, fe00
    ld r4, 80
    cmp a, (r4)
    call z=0, fa80
    ld r4, 33
    ld a, (r4)
    andi a, 07ff
    bra z=1, @pixel_no_packet
    ld r4, 81
    add a, (r4)
    ld (r4), a
    ld r4, 33
    ld a, (r4)
    andi a, 7800
    ld x, a
    ld y, 0010
    ld a, p
    addi 01
    ld r4, 82
    add a, (r4)
    ld (r4), a
pixel_no_packet:
'''
    text=change(text,needle,tracking+needle)
    text=change(text,'complete:\n    bra always, 04a0','complete:\n    call always, fb40\n    bra always, 04a0')
    shifts='    andi a, 7800\n'+'    mod always, shr\n'*11
    return change(text,shifts,'    andi a, 7800\n    ld x, a\n    ld y, 0010\n    ld a, p\n')

def raster(text):
    text=change(text,'cleared:\n','cleared:\n    call always, a420\n')
    text=change(text,'\njob:\n','''
job:
    dw 0702 # remaining original commands
    dw 67a0 # cmp a, B[a0]: next actor boundary
    call z=1, a480
''')
    needle='    bra z=0, @wheel_resume\n'
    text=change(text,needle,needle+'''    dw 0702
    dw 67a1 # last command of an active cache miss
    call z=1, a600
''')
    return text+'''\norg 03e1
pixel_raster_copy4:
    ld ext4, ext2
    ld a, x
    subi 01
    ld x, a
    bra z=0, @pixel_raster_copy4
    ret
pixel_raster_copy3:
    ld ext3, ext2
    ld a, x
    subi 01
    ld x, a
    bra z=0, @pixel_raster_copy3
    ret
pixel_raster_compare:
    ld a, ext2
    ld y, ext3
    cmp a, y
    bra z=0, @pixel_raster_compare_return
    ld a, x
    subi 01
    ld x, a
    bra z=0, @pixel_raster_compare
pixel_raster_compare_return:
    ret
pixel_raster_streams_end:
    ret
'''

# Internal B[80..84] belongs to the sorter here; raster uses A0..DF. Keep EXT1
# (record input) and EXT2 (flattened packet output) untouched by these hooks.
SORT_HELPERS='''org fa40
pixel_sort_initialize:
    ld a, ffff
    ld B[80], a
    ld B[83], a
    ld a, 9006
    ld B[81], a
    ld a, 0000
    ld B[82], a
    ld ext6, f944
    ld ext6, 0818
    ld ext4, -
    ld ext4, a
    ld ext4, a
    ld ext4, a
    ld ext4, a
    ld ext4, a
    ld ext4, a
    ld ext4, a
    ld ext4, a
    ret
org fa80
pixel_sort_shape:
    ld B[84], a
    call always, @pixel_sort_close
    ld r4, 84
    ld a, (r4)
    ld B[80], a
    ld ext6, f940
    ld ext6, 0818
    ld -, ext3
    ld a, ext3
    ld B[85], a
    ld a, ext3
    ld B[86], a
    ld a, ext3
    cmpi 01
    bra z=0, @pixel_sort_actor1
    ld r4, 85
    ld a, (r4)
    ld r4, 84
    cmp a, (r4)
    bra z=0, @pixel_sort_actor1
    ld a, f944
    bra always, @pixel_sort_open
pixel_sort_actor1:
    ld a, ext3
    cmpi 01
    bra z=0, @pixel_sort_none
    ld r4, 86
    ld a, (r4)
    ld r4, 84
    cmp a, (r4)
    bra z=0, @pixel_sort_none
    ld a, f948
pixel_sort_open:
    ld B[83], a
    ld ext6, a
    ld ext6, 0818
    ld ext4, -
    ld r4, 81
    ld a, (r4)
    ld ext4, a
    ld ext4, a
    ld r4, 82
    ld a, (r4)
    ld ext4, a
    ld ext4, a
    ret
pixel_sort_none:
    ld a, ffff
    ld B[83], a
    ret
org fb00
pixel_sort_close:
    ld r4, 83
    ld a, (r4)
    cmpi a, ffff
    bra z=1, @pixel_sort_return
    addi 01
    ld ext6, a
    ld ext6, 0018
    ld ext4, -
    ld r4, 81
    ld ext4, (r4)
    ld r4, 83
    ld a, (r4)
    addi 03
    ld ext6, a
    ld ext6, 0018
    ld ext4, -
    ld r4, 82
    ld ext4, (r4)
pixel_sort_return:
    ret
org fb40
pixel_sort_finish:
    call always, @pixel_sort_close
    ld ext6, f94c
    ld ext6, 0018
    ld ext4, -
    ld ext4, 5643
    ret
org fbc0
pixel_cache_boot:
    ld st, 0060
    ld ext6, e000
    ld ext6, 0018
    ld ext4, -
    ld ext4, 0000
    ld ext6, e900
    ld ext6, 0018
    ld ext4, -
    ld ext4, 0000
    ld ext6, f94c
    ld ext6, 0018
    ld ext4, -
    ld ext4, 0000
    bra always, 0420
'''

MAIN='''org a420
pixel_frame:
    ld ext7, 0000
    ld a, ffff
    ld B[a0], a
    ld B[a1], a
    ld a, 0000
    ld B[a6], a
    ld B[a7], a
    ld r4, 01
    ld a, (r4)
    ld B[a4], a
    ld r4, 02
    ld a, (r4)
    ld B[a5], a
    ld ext6, f94c
    ld ext6, 0018
    ld -, ext3
    ld a, ext3
    cmpi a, 5643
    bra z=0, @pixel_frame_return
    ld ext6, f944
    ld ext6, 0818
    ld -, ext3
    ld r4, a8
    ld x, 0008
pixel_ranges:
    ld a, ext3
    ld (r4+), a
    ld a, x
    subi 01
    ld x, a
    bra z=0, @pixel_ranges
    ld r4, ab
    ld a, (r4)
    ld r4, aa
    sub a, (r4)
    bra n=1, @pixel_range1
    bra z=1, @pixel_range1
    ld a, 0001
    ld B[a6], a
pixel_range1:
    ld r4, af
    ld a, (r4)
    ld r4, ae
    sub a, (r4)
    bra n=1, @pixel_frame_return
    bra z=1, @pixel_frame_return
    ld r4, a6
    ld a, (r4)
    ori 02
    ld (r4), a
pixel_frame_return:
    bra always, @pixel_schedule
org a480
pixel_begin:
    ld ext7, 0000
    ld r4, a2
    ld a, (r4)
    cmpi 00
    bra z=0, @pixel_begin1
    ld r4, a6
    ld a, (r4)
    andi 02
    ld (r4), a
    ld a, e000
    ld B[a3], a
    ld a, fa00
    ld B[c5], a
    ld r4, a8
    bra always, @pixel_begin_data
pixel_begin1:
    ld r4, a6
    ld a, (r4)
    andi 01
    ld (r4), a
    ld a, e900
    ld B[a3], a
    ld a, fd00
    ld B[c5], a
    ld r4, ac
pixel_begin_data:
    ld a, (r4+)
    ld B[c0], a
    ld x, a
    ld a, (r4+)
    ld B[c1], a
    sub a, x
    ld B[c2], a
    ld a, (r4+)
    ld x, a
    ld a, (r4)
    ld B[c3], a
    sub a, x
    ld B[c3], a
    call always, @pixel_schedule
    call always, @pixel_current_geometry
    ld r4, c2
    ld a, (r4)
    cmpi 01
    bra n=1, @pixel_begin_return
    ld r4, c4
    add a, (r4)
    addi 40
    cmpi a, 0901
    bra n=0, @pixel_begin_return
    call always, @pixel_lookup
    cmpi 01
    bra z=1, @pixel_hit
    cmpi 02
    bra z=1, @pixel_miss
    cmpi 03
    bra z=1, @pixel_begin_return
    # First sighting only records a candidate. Rendering rapidly changing
    # opponents directly avoids paying an auxiliary image capture each time.
    call always, @pixel_store_candidate
    ld a, 5642
    call always, @pixel_set_magic
    bra always, @pixel_begin_return
pixel_hit:
    call always, @pixel_blit_cached
    ld r4, c1
    ld a, (r4)
    ld ext6, a
    ld ext6, 0818
    ld -, ext1
    ld r4, 02
    ld a, (r4)
    ld r4, c3
    sub a, (r4)
    ld B[02], a
    ld a, stack
    ld r4, 02
    ld a, (r4)
    cmpi 00
    bra z=1, @pixel_skip_done
    ld a, RASTER_JOB
    bra always, @pixel_restore_work
pixel_skip_done:
    ld a, RASTER_DONE
    bra always, @pixel_restore_work
pixel_miss:
    call always, @pixel_current_geometry
    call always, @pixel_bounds_entry
    cmpi 00
    bra z=1, @pixel_bypass
    call always, @pixel_store_key
    call always, @pixel_clear_aux
    ld r4, cd
    ld a, (r4)
    ld B[01], a
    ld r4, 02
    ld a, (r4)
    ld r4, c3
    sub a, (r4)
    addi 01
    ld B[a1], a
    ld a, 0001
    ld B[a7], a
    bra always, @pixel_begin_return
pixel_bypass:
    ld a, 5641
    call always, @pixel_set_magic
pixel_begin_return:
    bra always, @pixel_return_work
org a540
pixel_schedule:
    ld a, ffff
    ld B[a0], a
    ld r4, a6
    ld a, (r4)
    cmpi 00
    bra z=1, @pixel_schedule_return
    cmpi 01
    bra z=1, @pixel_schedule0
    cmpi 02
    bra z=1, @pixel_schedule1
    ld r4, aa
    ld a, (r4)
    ld r4, ae
    cmp a, (r4)
    bra n=0, @pixel_schedule1
pixel_schedule0:
    ld a, 0000
    ld B[a2], a
    ld r4, aa
    bra always, @pixel_schedule_save
pixel_schedule1:
    ld a, 0001
    ld B[a2], a
    ld r4, ae
pixel_schedule_save:
    ld a, (r4)
    ld x, a
    ld r4, a5
    ld a, (r4)
    sub a, x
    ld B[a0], a
pixel_schedule_return:
    ret
org a600
pixel_finish:
    ld ext7, 0000
    ld r4, a4
    ld a, (r4)
    ld B[01], a
    call always, @pixel_capture_entry
    ld r4, a3
    ld a, (r4)
    ld ext6, a
    ld ext6, 0018
    ld ext3, -
    ld ext3, 5643
    ld a, ffff
    ld B[a1], a
    ld a, 0000
    ld B[a7], a
    bra always, @pixel_return_work
pixel_set_magic:
    ld x, a
    ld r4, a3
    ld a, (r4)
    ld ext6, a
    ld ext6, 0018
    ld ext3, -
    ld ext3, x
    ret
org a630
pixel_bounds_entry:
    ld a, 00a0
    bra always, @pixel_load_work
org a640
pixel_lookup:
    bra always, f600
org a650
pixel_capture_entry:
    ld a, @pixel_capture_aux
    bra always, @pixel_load_work
org a660
pixel_load_work:
    ld B[fa], a
    ld a, x
    ld B[f9], a
    ld r4, ff
    ld a, (r4)
    cmpi 06
    bra z=1, @pixel_enter_work
    ld a, @pixel_enter_work
    ld B[fe], a
    ld a, 0006
    ld B[ff], a
    ld a, ab00
    ld B[fd], a
    bra always, 04c0
pixel_enter_work:
    ld st, 0060
    ld r4, f9
    ld x, (r4)
    ld r4, fa
    ld a, (r4)
    ld pc, a
org a680
pixel_return_work:
    ld a, stack
pixel_restore_work:
    ld B[f8], a
    ld r4, ff
    ld a, (r4)
    cmpi 02
    bra z=1, @pixel_raster_resume
    ld a, @pixel_raster_resume
    ld B[fe], a
    ld a, 0002
    ld B[ff], a
    ld a, d400
    ld B[fd], a
    ld a, ffff
    ld B[bf], a
    bra always, 04c0
pixel_raster_resume:
    ld st, 0060
    ld r4, f8
    ld a, (r4)
    ld pc, a
org a6c0
pixel_current_geometry:
    ld r4, c5
    ld a, (r4)
    addi 01
    ld ext6, a
    ld ext6, 0018
    ld -, ext2
    ld a, ext2
    ld B[c4], a
    ret
'''

LOOKUP='''org 0000
pixel_lookup_work:
    ld st, 0060
    ld r4, a3
    ld a, (r4)
    ld ext6, a
    ld ext6, 0818
    ld -, ext3
    ld r4, d0
    ld x, 0015
pixel_header_read:
    ld a, ext3
    ld (r4+), a
    ld a, x
    subi 01
    ld x, a
    bra z=0, @pixel_header_read
    ld a, 5644
    ld r4, d0
    sub a, (r4)
    ld B[ef], a
    cmpi 01
    bra n=1, @pixel_lookup_no
    cmpi 04
    bra n=0, @pixel_lookup_no
    ld r4, d1
    ld a, (r4)
    ld r4, c2
    cmp a, (r4)
    bra z=0, @pixel_lookup_no
    ld r4, db
    ld a, (r4)
    ld r4, c3
    cmp a, (r4)
    bra z=0, @pixel_lookup_no
    ld r4, d7
    ld r5, b0
    ld x, 0004
pixel_view_compare:
    ld a, (r4+)
    cmp a, (r5+)
    bra z=0, @pixel_lookup_no
    ld a, x
    subi 01
    ld x, a
    bra z=0, @pixel_view_compare
    ld r4, c0
    ld a, (r4)
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld r4, dc
    ld a, (r4)
    ld B[c4], a
    ld r4, a3
    add a, (r4)
    addi 40
    ld ext6, a
    ld ext6, 0818
    ld -, ext3
    ld r4, c2
    ld x, (r4)
pixel_key_compare:
    ld a, ext2
    ld y, ext3
    cmp a, y
    bra z=0, @pixel_lookup_no
    ld a, x
    subi 01
    ld x, a
    bra z=0, @pixel_key_compare
    ld r4, d2
    ld a, (r4+)
    ld B[c6], a
    ld a, (r4+)
    ld B[ca], a
    ld a, (r4+)
    ld B[c8], a
    ld a, (r4)
    ld B[cb], a
    ld r4, ef
    ld a, (r4)
    ret
pixel_lookup_no:
    ld a, 0000
    ret
'''

# Bounds accepts exactly the existing packet formats. Unsupported/oversized or
# clipped actors take the original path. All bounds are conservative, including
# integer wheel perimeter/rim rounding and the rear-perimeter translation.
STREAMS='''org 0070
pixel_compare_words:
    ld st, 0060
pixel_stream_compare:
    ld a, ext2
    ld y, ext3
    cmp a, y
    bra z=0, @pixel_stream_different
    ld a, x
    subi 01
    ld x, a
    bra z=0, @pixel_stream_compare
    ld a, 0001
    ret
pixel_stream_different:
    ld a, 0000
    ret
org 0088
pixel_copy_words:
    ld st, 0060
pixel_stream_copy:
    ld a, ext2
    ld ext3, a
    ld a, x
    subi 01
    ld x, a
    bra z=0, @pixel_stream_copy
    ret
'''

BOUNDS='''org 00a0
pixel_bounds:
    ld a, 0000
    ld B[d0], a
    ld B[d1], a
    ld B[d2], a
    ld a, 0100
    ld B[c6], a
    ld a, 0000
    ld B[c7], a
    ld B[c9], a
    ld a, 00a0
    ld B[c8], a
    ld r4, c0
    ld a, (r4)
    ld B[ce], a
    ld r4, c3
    ld a, (r4)
    ld B[cf], a
pixel_bounds_job:
    ld r4, ce
    ld a, (r4)
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld a, ext2
    cmpi 02
    bra z=1, @pixel_bounds_poly
    cmpi 04
    bra z=1, @pixel_bounds_poly
    cmpi 03
    bra z=1, @pixel_bounds_line
    cmpi 05
    bra z=1, @pixel_bounds_line
    cmpi 06
    bra z=1, @pixel_bounds_wheel
    bra always, @pixel_bounds_no
pixel_bounds_poly:
    ld a, ext2
    ld B[e0], a
    mod always, shl
    addi 03
    ld B[e1], a
    ld -, ext2
    bra always, @pixel_bounds_points
pixel_bounds_line:
    ld -, ext2
    ld a, 0002
    ld B[e0], a
    ld a, 0006
    ld B[e1], a
pixel_bounds_points:
    ld a, ext2
    ld B[e2], a
    ld a, ext2
    ld B[e3], a
    call always, @pixel_point
    ld r4, e0
    ld a, (r4)
    subi 01
    ld (r4), a
    bra z=0, @pixel_bounds_points
    bra always, @pixel_bounds_next
pixel_bounds_wheel:
    ld -, ext2
    ld -, ext2
    ld -, ext2
    ld r4, e4
    ld x, 0008
pixel_wheel_read:
    ld a, ext2
    ld (r4+), a
    ld a, x
    subi 01
    ld x, a
    bra z=0, @pixel_wheel_read
    ld r4, e4
    ld r5, e6
    ld r6, e2
    call always, @pixel_wheel_axis
    ld r4, e5
    ld r5, e7
    ld r6, e3
    call always, @pixel_wheel_axis
    call always, @pixel_point
    ld r4, ed
    ld a, (r4+)
    ld B[e2], a
    ld a, (r4)
    ld B[e3], a
    call always, @pixel_point
    ld a, 000c
    ld B[e1], a
pixel_bounds_next:
    ld r4, e1
    ld a, (r4)
    ld r4, d2
    add a, (r4)
    ld (r4), a
    ld r4, d1
    ld a, (r4)
    addi 01
    ld (r4), a
    cmpi 10
    bra z=1, @pixel_chunk_flush
    ld r4, cf
    ld a, (r4)
    cmpi 01
    bra z=0, @pixel_chunk_ready
pixel_chunk_flush:
    ld r4, d1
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
    ld r4, d2
    or a, (r4)
    ori a, 8000
    ld B[d3], a
    ld r4, d0
    ld a, (r4)
    addi 80
    ld r0, a
    ld r4, d3
    ld a, (r4)
    ld (r0), a
    ld r4, d0
    ld a, (r4)
    addi 01
    ld (r4), a
    ld a, 0000
    ld B[d1], a
    ld B[d2], a
pixel_chunk_ready:
    ld r4, ce
    ld a, (r4)
    ld r4, e1
    add a, (r4)
    ld B[ce], a
    ld r4, cf
    ld a, (r4)
    subi 01
    ld (r4), a
    bra z=0, @pixel_bounds_job
    ld r4, c6
    ld a, (r4)
    ld r4, b0
    cmp a, (r4)
    bra n=1, @pixel_bounds_no
    ld r4, c7
    ld a, (r4)
    addi 01
    ld r4, b1
    cmp a, (r4)
    bra n=0, @pixel_bounds_no
    ld B[c7], a
    ld r4, c8
    ld a, (r4)
    ld r4, b2
    cmp a, (r4)
    bra n=1, @pixel_bounds_no
    ld r4, c9
    ld a, (r4)
    addi 01
    ld r4, b3
    cmp a, (r4)
    bra n=0, @pixel_bounds_no
    ld B[c9], a
    ld r4, c6
    ld a, (r4)
    mod always, shr
    mod always, shr
    # Keep the auxiliary base even: cell increment depends on physical word
    # parity. An extra transparent word on the left preserves that alignment.
    andi a, fffe
    ld (r4), a
    ld x, a
    ld r4, c7
    ld a, (r4)
    addi 03
    mod always, shr
    mod always, shr
    andi a, ffff
    ld (r4), a
    sub a, x
    ld B[ca], a
    ld x, a
    ld r4, c9
    ld a, (r4)
    ld r4, c8
    sub a, (r4)
    ld B[cb], a
    ld y, a
    ld a, p
    ld x, ext7
    ld a, x
    mod always, shr
    andi a, ffff
    ld r4, c2
    add a, (r4)
    ld r4, c4
    add a, (r4)
    addi 40
    cmpi a, 0901
    bra n=0, @pixel_bounds_no
    ld r4, c8
    ld a, (r4)
    addi a, a000
    ld a, (a)
    ld x, a
    ld r4, c6
    ld a, (r4)
    addi a, a100
    ld a, (a)
    add a, x
    ld x, a
    ld a, c000
    sub a, x
    ld B[cd], a
    ld r4, c9
    ld a, (r4)
    subi 01
    addi a, a000
    ld a, (a)
    ld x, a
    ld r4, c7
    ld a, (r4)
    subi 01
    addi a, a100
    ld a, (a)
    add a, x
    ld r4, cd
    add a, (r4)
    cmpi a, d800
    bra n=0, @pixel_bounds_no
    ld a, 0001
    ret
pixel_bounds_no:
    ld a, 0000
    ret
pixel_point:
    ld r4, e2
    ld a, (r4+)
    ld x, a
    ld r5, c6
    cmp a, (r5)
    bra n=0, @pixel_minx
    ld (r5), a
pixel_minx:
    ld a, x
    ld r5, c7
    cmp a, (r5)
    bra n=1, @pixel_maxx
    ld (r5), a
pixel_maxx:
    ld a, (r4)
    ld x, a
    ld r5, c8
    cmp a, (r5)
    bra n=0, @pixel_miny
    ld (r5), a
pixel_miny:
    ld a, x
    ld r5, c9
    cmp a, (r5)
    bra n=1, @pixel_maxy
    ld (r5), a
pixel_maxy:
    ret
pixel_wheel_axis:
    # For each axis, |u|+|v|+|rear-centre|+2 bounds all three perimeters.
    ld a, (r4)
    ld B[ec], a
    ld a, (r5+)
    ld r4, ec
    sub a, (r4)
    cmpi 00
    mod n=1, neg
    ld B[ef], a
    ld -, (r5+)
    ld a, (r5+)
    sub a, (r4)
    cmpi 00
    mod n=1, neg
    ld r4, ef
    add a, (r4)
    ld (r4), a
    ld -, (r5+)
    ld a, (r5)
    ld r4, ec
    sub a, (r4)
    cmpi 00
    mod n=1, neg
    ld r4, ef
    add a, (r4)
    addi 02
    ld x, a
    ld r4, ec
    ld a, (r4)
    sub a, x
    ld (r6), a
    ld a, (r4)
    add a, x
    ld a, r6
    addi 0b
    ld r4, a
    ld r5, ec
    ld a, (r5)
    add a, x
    ld (r4), a
    ret
'''

COPY='''org 0240
pixel_store_key:
    ld r4, a3
    ld a, (r4)
    ld ext6, a
    ld ext6, 0818
    ld ext3, -
    ld ext3, 0000
    ld r4, c2
    ld ext3, (r4)
    ld r4, c6
    ld ext3, (r4)
    ld r4, ca
    ld ext3, (r4)
    ld r4, c8
    ld ext3, (r4)
    ld r4, cb
    ld ext3, (r4)
    ld r4, c2
    ld a, (r4)
    ld r4, c4
    add a, (r4)
    addi 40
    ld ext3, a
    ld r4, b0
    ld ext3, (r4+)
    ld ext3, (r4+)
    ld ext3, (r4+)
    ld ext3, (r4)
    ld r4, c3
    ld ext3, (r4)
    ld r4, c4
    ld ext3, (r4)
    ld r4, c5
    ld a, (r4)
    addi 02
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld x, 0008
pixel_geometry_stats_copy:
    ld a, ext2
    ld ext3, a
    ld a, x
    subi 01
    ld x, a
    bra z=0, @pixel_geometry_stats_copy
    ld ext3, 0000
    ld r4, d0
    ld ext3, (r4)
    ld r4, a3
    ld a, (r4)
    addi 20
    ld ext6, a
    ld ext6, 0818
    ld ext3, -
    ld r0, 80
    ld x, 0010
pixel_chunks_copy:
    ld a, (r0+)
    ld ext3, a
    ld a, x
    subi 01
    ld x, a
    bra z=0, @pixel_chunks_copy
    ld r4, a3
    ld a, (r4)
    addi 40
    ld ext6, a
    ld ext6, 0818
    ld ext3, -
    ld r4, c5
    ld a, (r4)
    addi 20
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld r4, c4
    ld x, (r4)
    call always, 0088
    ld r4, c0
    ld a, (r4)
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    ld r4, c2
    ld x, (r4)
    call always, 0088
    ret
pixel_image_pointer:
    ld r4, a3
    ld a, (r4)
    ld r4, c2
    add a, (r4)
    ld r4, c4
    add a, (r4)
    addi 40
    ret
pixel_row_address:
    ld r4, dc
    ld a, (r4)
    addi a, a000
    ld a, (a)
    ld x, a
    ld r4, c6
    ld a, (r4)
    addi a, a100
    ld a, (a)
    add a, x
    ret
pixel_row_initialize:
    ld r4, c8
    ld a, (r4)
    ld B[dc], a
    ld r4, cb
    ld a, (r4)
    ld B[dd], a
    ret
pixel_row_next:
    ld r4, dc
    ld a, (r4)
    addi 01
    ld (r4), a
    ld r4, dd
    ld a, (r4)
    subi 01
    ld (r4), a
    ret
pixel_clear_aux:
    call always, @pixel_row_initialize
pixel_clear_row:
    call always, @pixel_row_address
    ld r4, cd
    add a, (r4)
    ld ext6, a
    ld ext6, 4018
    ld ext4, -
    ld r4, ca
    ld x, (r4)
pixel_clear_word:
    ld ext4, 0000
    ld a, x
    subi 01
    ld x, a
    bra z=0, @pixel_clear_word
    call always, @pixel_row_next
    bra z=0, @pixel_clear_row
    ret
pixel_blit:
    call always, @pixel_image_pointer
    ld ext6, a
    ld ext6, 0818
    ld -, ext2
    call always, @pixel_row_initialize
pixel_blit_row:
    call always, @pixel_row_address
    ld r4, a4
    add a, (r4)
    ld ext6, a
    ld ext6, 4418
    ld ext4, -
    ld r4, ca
    ld x, (r4)
pixel_blit_word:
    ld a, ext2
    ld ext4, a
    ld a, x
    subi 01
    ld x, a
    bra z=0, @pixel_blit_word
    call always, @pixel_row_next
    bra z=0, @pixel_blit_row
    ret
pixel_capture_aux:
    ld st, 0060
    call always, @pixel_image_pointer
    ld ext6, a
    ld ext6, 0818
    ld ext3, -
    call always, @pixel_row_initialize
pixel_capture_row:
    call always, @pixel_row_address
    ld B[de], a
    ld r4, a4
    add a, (r4)
    ld ext6, a
    ld ext6, 4418
    ld ext4, -
    ld r4, de
    ld a, (r4)
    ld r4, cd
    add a, (r4)
    ld B[de], a
    ld r4, ca
    ld a, (r4)
    ld B[df], a
    ld r4, c6
    ld a, (r4)
    ld B[ef], a
pixel_capture_word:
    ld r4, de
    ld a, (r4)
    ld ext6, a
    ld ext6, 0018
    ld -, ext2
    ld a, ext2
    ld ext3, a
    ld ext4, a
    ld r4, ef
    ld a, (r4)
    andi 01
    bra z=0, @pixel_capture_odd
    ld a, 0001
    bra always, @pixel_capture_advance
pixel_capture_odd:
    ld a, 001f
pixel_capture_advance:
    ld r4, de
    add a, (r4)
    ld (r4), a
    ld r4, ef
    ld a, (r4)
    addi 01
    ld (r4), a
    ld r4, df
    ld a, (r4)
    subi 01
    ld (r4), a
    bra z=0, @pixel_capture_word
    call always, @pixel_row_next
    bra z=0, @pixel_capture_row
    ret
pixel_helpers_end:
    ret
'''

def source(raster_symbols, crash_fire=False):
    lookup=LOOKUP.replace('org 0000','org f600').replace('pixel_lookup_work','pixel_lookup_rom')
    for label in ['pixel_header_read','pixel_view_compare','pixel_key_compare','pixel_lookup_no']:
        lookup=lookup.replace(label,label+'_rom')
    start=lookup.index('pixel_key_compare_rom:');end=lookup.index('    ld r4, d2',start)
    lookup=lookup[:start]+f"    call always, {raster_symbols['pixel_raster_compare']:04x}\n    bra z=0, @pixel_lookup_no_rom\n"+lookup[end:]
    lookup+='pixel_lookup_rom_end:\n    ret\n'
    candidate=COPY.split('pixel_image_pointer:',1)[0].replace('org 0240','org f680').replace('pixel_store_key','pixel_store_candidate')
    for label in ['pixel_geometry_stats_copy','pixel_chunks_copy']:
        candidate=candidate.replace(label,label+'_candidate')
    candidate=candidate.replace('call always, 0088',f"call always, {raster_symbols['pixel_raster_copy3']:04x}")
    candidate+='pixel_candidate_end:\n    ret\n'
    blit=COPY.split('pixel_image_pointer:',1)[1].split('pixel_capture_aux:',1)[0]
    blit='org af00\npixel_image_pointer_cached:'+blit
    for label in ['pixel_row_address','pixel_row_initialize','pixel_row_next','pixel_blit_row','pixel_blit_word','pixel_blit']:
        blit=__import__('re').sub(r'\b'+label+r'\b',label+'_cached',blit)
    blit=blit.replace('@pixel_image_pointer','@pixel_image_pointer_cached')
    start=blit.index('pixel_blit_word_cached:');end=blit.index('    call always, @pixel_row_next_cached',start)
    blit=blit[:start]+f"    call always, {raster_symbols['pixel_raster_copy4']:04x}\n"+blit[end:]
    # Clear-aux is not used by the resident hit path; omit its duplicate.
    start=blit.index('pixel_clear_aux:');end=blit.index('pixel_blit_cached:',start)
    blit=blit[:start]+blit[end:]
    blit+='pixel_cached_blit_end:\n    ret\n'
    # H40 fire appends a final pass after visibility filtering and sorting.
    sort_helpers = SORT_HELPERS
    if crash_fire:
        end = '    ld ext6, f94c\n    ld ext6, 0018\n    ld ext4, -\n    ld ext4, 5643\n    ret'
        sort_helpers = change(sort_helpers, end,
            '    ld ext6, f94c\n    ld ext6, 0818\n    ld ext4, -\n    ld ext4, 5643\n'
            '    ld r4, 81\n    ld ext4, (r4)\n    ret')
    bounds=BOUNDS
    if 'pmin_span_normal' in raster_symbols:
        bounds=change(bounds,'    ld a, 0001\n    ret\npixel_bounds_no:', '    bra always, f2a0\npixel_bounds_no:')
    return (LOOKUP+STREAMS+bounds+COPY+MAIN+sort_helpers+lookup+candidate+blit).replace('RASTER_JOB',f'{raster_symbols["job"]:04x}').replace('RASTER_DONE',f'{raster_symbols["done"]:04x}')
