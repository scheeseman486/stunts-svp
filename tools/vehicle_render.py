"""Playable-only vehicle rendering optimizations; historical controls are intact."""
import copy,json,re,struct,subprocess
from project_paths import ROOT

def change(text,old,new):
    assert text.count(old)==1,(old,text.count(old))
    return text.replace(old,new,1)

def scene(text):
    start=text.index('static u16 car_mesh(const Mesh *mesh) {')
    end=text.index('\n}',start)+2
    text=text[:start]+'''/* Every submitted car goes through posed_car(), or opponent_mesh. ROM
   templates supply assets/budgets but are never submitted car instances. */
static u16 car_mesh(const Mesh *mesh) {
    return mesh==&opponent_mesh || mesh==posed_meshes || mesh==posed_meshes+1;
}'''+text[end:]
    return change(text,'if (id == TRACK_CAR_HIGH || id == TRACK_CAR_CHASE || o->mesh == &opponent_mesh)',
                  'if (car_mesh(o->mesh))')

def controls(model):
    result={i:i for i in range(8,32)}
    for face in model['faces']:
        if face.get('count')==12:
            result.update(zip(model['source_primitives'][face['source_primitive']]['indices'],face['vertices']))
    return [result[i]for i in range(8,32)]

def pack(model,control_indices):
    """Separate referenced draw/control vertices from immutable depth anchors.

    Keep each vertex's identity, not just its coordinates: equal positions can
    have different animation lifetimes. Face order, triangulation, primitive
    tags, depth values and materials remain identical.
    """
    result=copy.deepcopy(model)
    draw={i for face in model['faces']for i in face['vertices']}|set(control_indices)
    anchors={face['depth_vertex']for face in model['faces']}-draw
    order=sorted(draw)+sorted(anchors)
    remap={old:new for new,old in enumerate(order)}
    result['vertices']=[model['vertices'][i].copy()for i in order]
    for face in result['faces']:
        face['vertices']=[remap[i]for i in face['vertices']]
        face['depth_vertex']=remap[face['depth_vertex']]
    result['vehicle_projection']=dict(projected_vertices=len(draw),depth_only_vertices=len(anchors),
        original_vertices=len(model['vertices']),packed_to_original=order,
        wheel_controls=[remap[i]for i in control_indices])
    equivalent(model,result,control_indices)
    return result

def equivalent(original,packed,original_controls=None):
    """Independent structural identity of every source face and referenced vertex."""
    if 'source_quad_budget' in packed:
        # Qualify packed vertex/control identity first, then independently
        # prove each rigid body quad replaces its original triangle pair.
        reference=pack(original,controls(original) if original_controls is None else original_controls)
        from renderer_evolution_test import equivalent as surfaces
        surfaces(reference,packed)
        return
    meta=packed['vehicle_projection'];order=meta['packed_to_original'];n=meta['projected_vertices']
    assert len(order)==len(set(order))==len(packed['vertices'])
    assert n>0 and meta['depth_only_vertices']==len(order)-n
    assert packed['vertices']==[original['vertices'][i]for i in order]
    assert len(original['faces'])==len(packed['faces'])
    for old,new in zip(original['faces'],packed['faces']):
        assert {k:v for k,v in old.items()if k not in ['vertices','depth_vertex']}=={k:v for k,v in new.items()if k not in ['vertices','depth_vertex']}
        assert [order[i]for i in new['vertices']]==old['vertices']
        assert order[new['depth_vertex']]==old['depth_vertex']
        assert all(i<n for i in new['vertices'])
    assert packed['source_primitives']==original['source_primitives']
    if original_controls is not None:
        assert [order[i]for i in meta['wheel_controls']]==original_controls
    assert all(i<n for i in meta['wheel_controls'])

def assets(directory,cars,registry,models,compact,full,rigs):
    cases=[]
    for i,car in enumerate(cars):
        for level,ids,indices in [('full',full,controls(models[registry[full[i]]])),('compact',compact,rigs[i]['index'])]:
            name=registry[ids[i]];models[name]=pack(models[name],indices)
            meta=models[name]['vehicle_projection']
            # Fixed car assets must fit both retained keys and source arenas.
            # A wheel can expand to several commands; this conservative bound
            # also keeps the cache's sixteen 16-command chunk descriptors safe.
            assert 3*len(models[name]['vertices'])+18 <= 768-32
            assert len(models[name]['vertices'])*3 <= 0x280
            assert sum(8 if f.get('count')==12 else 1 for f in models[name]['faces']) <= 256
            if level=='compact':rigs[i]['index']=meta['wheel_controls']
            cases.append(dict(car=car['id'],level=level,mesh=ids[i],**meta))
    report=dict(format='stunts-vehicle-depth-v1',cases=cases)
    (directory/'vehicle-render.json').write_text(json.dumps(report,indent=2)+'\n')
    return report

def declarations(name,model,original):
    if 'vehicle_projection'not in model:return original
    meta=model['vehicle_projection']
    text='\n'.join(original)
    text=change(text,f'static const u16 {name}_svp_faces[] ASSET={{',
                f'static const u16 {name}_svp_faces[] ASSET={{\n{meta["projected_vertices"]}, /* immutable depth-only tail follows projected vertices */')
    text=change(text,f',{name}_svp_faces,0}};',f',{name}_svp_faces+1,0}};')
    return text.splitlines()

def backend(text):
    text=change(text,'            d[2] = m->vertex_count;', '''            d[2] = m->vertex_count;
            /* Vehicle descriptor prefix describes a verified immutable depth
               tail. Keep d[2] full-sized for allocation and freeze guards. */
            u16 projected=m->vertex_dram ? m->svp_faces[-1] : 0;
            if(projected>m->vertex_count || (m->vertex_dram && !projected)) {
                svp_error=1;return first;
            }
            d[41]=projected;''')
    from vehicle_pixels import backend as pixels
    return pixels(text)

HELPERS='''org f700
vehicle_transform_setup:
    call always, a700
    cmpi 00
    bra z=0, a580
    # The first ten descriptor words still reside at B[80..89]. Source count
    # B[82] stays full-sized in DRAM; only this private transform count changes.
    ld r4, f1
    ld a, (r4)
    addi 29
    ld ext6, a
    ld ext6, 0018
    ld -, ext3
    ld a, ext3
    cmpi 00
    bra z=1, @vehicle_full_transform
    ld B[90], a
    ld x, a
    ld r4, 82
    ld a, (r4)
    sub a, x
    ld B[91], a
    ld ext6, f803
    ld ext6, 0018
    ld ext3, -
    ld ext3, x
    bra always, @vehicle_anchor_config
vehicle_full_transform:
    ld a, 0000
    ld B[91], a
vehicle_anchor_config:
    ld ext6, f811
    ld ext6, 0018
    ld ext3, -
    ld r4, 91
    ld ext3, (r4)
    ld a, 0000
    ld B[fe], a
    bra always, GEOMETRY_ENTRY
org f780
vehicle_depth_tail:
    # Geometry has returned with EXT1/EXT2 still pointing immediately after
    # the projected source/output prefixes. EXT3 is independent of both.
    ld ext6, f811
    ld ext6, 0018
    ld -, ext3
    ld a, ext3
    ld B[92], a
    cmpi 00
    bra z=1, FACES_ENTRY
    ld a, f900
    call always, f980
    bra always, 0000
org f900
DEPTH_PROGRAM
org f940
vehicle_restore_transform:
    ld a, d000
    call always, f980
    bra always, FACES_ENTRY
org f980
vehicle_copy_prefix:
    # Only words 0000..003f are temporarily replaced. Restore those exact
    # words before face processing; intersection/divider code is untouched.
    ld r0, 00
    ld (r0), a
    ld ext6, 8000
    ld ext6, 081c
    ld ext4, -
COPY_PROGRAM
    ret
'''

DEPTH_IRAM='''org 0000
vehicle_depth_vertex:
    ld r0, 00
    ld a, ext1
    ld (r0+), a
    ld a, ext1
    ld (r0+), a
    ld a, ext1
    ld (r0), a
    ld r4, 1b
    ld r5, 20
    ld r0, 00
    mld (r4+), (r0+)
    mpya (r4+), (r0+)
    mpya (r4+), (r0+)
    add a, p
    mod always, shl
    add a, (r5)
    ld ext2, 0000
    ld ext2, 0000
    ld ext2, a
    ld ext2, 0000
    ld ext2, 0000
    ld ext2, 0000
    ld ext7, 0000
    ld r4, 92
    ld a, (r4)
    subi 01
    ld (r4), a
    bra z=0, @vehicle_depth_vertex
    bra always, f940
'''

def raster(text):
    from vehicle_pixels import raster as pixels
    return pixels(text)


def install(rom,directory,raster_symbols,*,crash_fire=False):
    """Install bounded vehicle helpers without changing historical shaders.

    The geometry prefix is restored after the depth-only pass. Tiny stream
    routines occupy verified padding at the ends of the two resident kernels;
    the general cache worker is selected only for admission and capture.
    """
    from overlay_loader import dispatcher_source
    directory.mkdir(parents=True,exist_ok=True)
    def assemble(name,source):
        p=directory/(name+'.svp');b=directory/(name+'.bin');p.write_text(source)
        r=subprocess.run([str(ROOT/'.cache/tooling/ssp16asm/release/ssp16asm'),str(p),str(b)],cwd=ROOT,check=True,capture_output=True,text=True)
        assert 'Application error'not in r.stdout,r.stdout
        labels={k:int(v,16)for k,v in re.findall(r'(?m)^(\w+) -> ([0-9A-Fa-f]+)$',r.stdout)}
        return b.read_bytes(),labels
    original=dispatcher_source();before,labels=assemble('dispatcher-reference',original)
    split=original.index('copy_transform:')
    modified=original[:split]+change(original[split:],'    bra always, @geometry','    bra always, f700')
    modified=change(modified,'    bra z=1, @batch_faces','    bra z=1, f780')
    modified=change(modified,'    bra z=0, @batch_complete','    bra z=0, a580')
    modified=modified.replace('    bra always, 0420','    bra always, fbc0',1)
    after,_=assemble('dispatcher-vehicle',modified)
    patches=[]
    assert len(before)==len(after)
    for offset in range(0,len(before),2):
        if before[offset:offset+2]!=after[offset:offset+2]:
            assert rom[offset:offset+2]==before[offset:offset+2],('Dispatcher changed before installation',offset)
            rom[offset:offset+2]=after[offset:offset+2];patches.append(offset//2)
    assert len(patches)==4,patches
    depth,depth_symbols=assemble('vehicle-depth-iram',DEPTH_IRAM)
    assert len(depth)<=128,(len(depth),depth_symbols)
    data=''.join(f'    dw {w[0]:04x}\n'for w in struct.iter_unpack('>H',depth.ljust(128,b'\0')))
    helper=HELPERS.replace('DEPTH_PROGRAM',data).replace('COPY_PROGRAM','    ld a, ((r0))\n    ld ext4, a\n'*64)
    code,symbols=assemble('vehicle-depth',helper.replace('GEOMETRY_ENTRY',f'{labels["geometry"]:04x}').replace('FACES_ENTRY',f'{labels["batch_faces"]:04x}'))
    assert symbols['vehicle_anchor_config']<0xf780 and len(code)<=0x1f800
    assert not any(rom[0x1ee00:len(code)]),'Vehicle helper overlaps existing program ROM'
    rom[0x1ee00:len(code)]=code[0x1ee00:]
    from geometry_pipeline import direct_ram
    from vehicle_pixels import sorter,source as pixel_source
    from vehicle_geometry_cache import source as geometry_cache_source
    pixels,pixel_labels=assemble('vehicle-pixels',direct_ram(pixel_source(raster_symbols,crash_fire)+geometry_cache_source(labels['batch_complete']))[0])
    assert pixel_labels['pixel_ranges']<0xa480 and pixel_labels['pixel_begin_return']<0xa540
    assert pixel_labels['pixel_schedule_return']<0xa580 and pixel_labels['pixel_lookup_no']<0x70
    assert pixel_labels['pixel_wheel_axis']<0x240 and pixel_labels['pixel_helpers_end']<0x380
    assert pixel_labels['pixel_raster_resume']+8<0xa6c0
    assert pixel_labels['vehicle_geometry_begin_end']<0xa780
    assert pixel_labels['vehicle_geometry_select_end']<0xa800
    assert pixel_labels['vehicle_geometry_complete_end']<0xa600
    assert pixel_labels['vehicle_geometry_lookup_end']<0xaf80 and pixel_labels['vehicle_geometry_records_end']<0xb000
    assert pixel_labels['vehicle_geometry_lookup_end']<0xaf00
    assert pixel_labels['pixel_cached_blit_end']<0xaf80
    assert pixel_labels['pixel_lookup_rom_end']<0xf680 and pixel_labels['pixel_candidate_end']<0xf700
    assert raster_symbols['pixel_raster_streams_end']<0x400
    assert pixel_labels['pixel_sort_return']<0xfb40 and pixel_labels['pixel_cache_boot']+32<0xfc00
    for start,end in [(0xa420,0xa800),(0xae80,0xb000),(0xf600,0xf700),(0xfa40,0xfc00)]:
        assert not any(rom[start*2:end*2]),('Pixel helper overlaps program ROM',start)
        rom[start*2:end*2]=pixels[start*2:end*2].ljust((end-start)*2,b'\0')
    assert not any(rom[0x15600:0x15d00]),'Pixel work overlay overlaps program ROM'
    rom[0x15600:0x15d00]=pixels[:0x700]
    sort_source,removed=direct_ram(sorter((ROOT/'src/svp/sort.svp').read_text()))
    sorter,sort_symbols=assemble('vehicle-sort',sort_source)
    assert len(sorter)<=2048
    assert struct.unpack_from('>2H',sorter,sort_symbols['depth_lookup']*2)==(0x1430,0x0230)
    rom[0x1b000:0x1b800]=sorter.ljust(2048,b'\0')
    from overlay_loader import LENGTH_TABLE_WORD
    from vehicle_geometry_cache import STREAMS
    streams,stream_labels=assemble('vehicle-geometry-streams',STREAMS)
    assert stream_labels['vehicle_geometry_copy']==0x3f9 and len(streams)==2048
    assert not any(rom[0x1a7dc:0x1a800])
    rom[0x1a7dc:0x1a800]=streams[0x7dc:]
    struct.pack_into('>H',rom,LENGTH_TABLE_WORD*2+2,1024)
    struct.pack_into('>H',rom,LENGTH_TABLE_WORD*2+6,len(sorter)//2)
    assert struct.unpack_from('>H',rom,LENGTH_TABLE_WORD*2+12)[0]==0
    assert struct.unpack_from('>H',rom,LENGTH_TABLE_WORD*2+2)[0]>=0x380
    assert struct.unpack_from('>H',rom,LENGTH_TABLE_WORD*2+4)[0]>=0x380
    struct.pack_into('>H',rom,LENGTH_TABLE_WORD*2+12,0x380)
    return dict(dispatcher_operand_words=patches,helper_start=0xf700,helper_end_exclusive=len(code)//2,
        depth_iram_words=len(depth)//2,temporary_iram_range=[0,64],resident_kernels_restored=True,
        sort_removed_pointer_loads=removed,sort_words=len(sorter)//2,
        geometry_stream_range=[0x3ee,0x400],raster_stream_range=[0x3e1,raster_symbols['pixel_raster_streams_end']],
        actor_cache_words=2304,actor_cache_bases=[0xe000,0xe900],
        actor_key_words=768,actor_key_bases=[0xfa00,0xfd00],
        temporary_image_range=[0xc000,0xd800],cache_admission='second identical packet stream',
        hit_policy='exact mesh, posed vertices and transform for geometry; exact packets and viewport for pixels')
