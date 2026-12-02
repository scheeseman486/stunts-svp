"""Playable renderer experiments: source polygons, vertex roles and close views.

Historical catalogs opt out. Each selected mechanism has an independent build
control so timing and visual differences can be attributed to a single change.
"""
import copy
import json
import re
import struct
import subprocess
from project_paths import ROOT
from vehicle_render import change


SOURCE_QUADS_DEFAULT = True
# Classification did not repay its CPU/ROM cost in sustained driving. Keep
# the qualified experiment available without charging the playable default.
VISIBILITY_DEFAULT = False


def options(mode):
    return dict(packing=mode in ('packing','quads','world-quads','near-quads','visibility','visibility-full','full'),
                quads=mode in ('quads','world-quads','near-quads','visibility-full') or (mode=='full' and SOURCE_QUADS_DEFAULT),
                visibility=mode in ('visibility','visibility-full') or (mode=='full' and VISIBILITY_DEFAULT),
                near=mode in ('near','near-quads','visibility-full','full'),
                fast_quads=mode in ('full','visibility-full'))


def pack_world(model):
    """Retain exact vertex identities/depths; omit unused vertices and XY work."""
    old=copy.deepcopy(model)
    draw={v for f in model['faces'] for v in f['vertices']}
    depth={f['depth_vertex'] for f in model['faces']}-draw
    assert draw
    order=sorted(draw)+sorted(depth)
    remap={v:i for i,v in enumerate(order)}
    model['vertices']=[old['vertices'][i] for i in order]
    for face in model['faces']:
        face['vertices']=[remap[i] for i in face['vertices']]
        face['depth_vertex']=remap[face['depth_vertex']]
    model['scene_projection']=dict(projected_vertices=len(draw),depth_only_vertices=len(depth),
        original_vertices=len(old['vertices']),packed_to_original=order,
        omitted_vertices=len(old['vertices'])-len(order))
    assert model['radius']==old['radius']
    for before,after in zip(old['faces'],model['faces']):
        assert {k:v for k,v in before.items() if k not in ('vertices','depth_vertex')} == {k:v for k,v in after.items() if k not in ('vertices','depth_vertex')}
        assert [order[i] for i in after['vertices']]==before['vertices']
        assert order[after['depth_vertex']]==before['depth_vertex']
    assert model['source_primitives']==old['source_primitives']
    return model['scene_projection']


def source_quads(model):
    """Restore only rigid, planar, strictly convex homogeneous source quads."""
    if 'cloud_projection' in model:return 0
    def sub(a,b):return [x-y for x,y in zip(a,b)]
    def cross(a,b):return [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]
    order=model.get('vehicle_projection',{}).get('packed_to_original',range(len(model['vertices'])))
    remap={old:new for new,old in enumerate(order)}
    controls=set(model.get('vehicle_projection',{}).get('wheel_controls',[]))
    groups={}
    for i,f in enumerate(model['faces']):groups.setdefault(f['source_primitive'],[]).append(i)
    replaced={};removed=set()
    for source,p in enumerate(model['source_primitives']):
        ids=groups.get(source,[])
        if p['kind']!=4 or len(ids)!=2 or any(v not in remap for v in p['indices']):continue
        fs=[model['faces'][i] for i in ids]
        if any(len(f['vertices'])!=3 for f in fs):continue
        if any(any(f.get(k)!=fs[0].get(k) for k in ('color','material','flags','depth_vertex','queue_tag')) for f in fs[1:]):continue
        indices=[remap[v] for v in p['indices']]
        if set(indices)!={i for f in fs for i in f['vertices']}:continue
        if controls.intersection(indices):continue
        points=[model['vertices'][i] for i in indices]
        normal=cross(sub(points[1],points[0]),sub(points[2],points[0]))
        if not any(normal) or sum(a*b for a,b in zip(normal,sub(points[3],points[0]))):continue
        drop=max(range(3),key=lambda i:abs(normal[i]));x,y=[i for i in range(3) if i!=drop]
        turns=[]
        for i in range(4):
            a,b,c=[points[(i+k)%4] for k in range(3)]
            turns.append((b[x]-a[x])*(c[y]-b[y])-(b[y]-a[y])*(c[x]-b[x]))
        if not all(turns) or len({t>0 for t in turns})!=1:continue
        # The existing packet ABI stores the fourth index in one byte.
        # Cyclic rotation retains winding; never truncate a large index.
        if min(indices)>255:continue
        while indices[-1]>255:indices=indices[1:]+indices[:1]
        face=copy.deepcopy(fs[0]);face['vertices']=indices
        replaced[ids[0]]=face;removed.add(ids[1])
    if removed:
        counts=[f.get('count',len(f['vertices'])) for f in model['faces']]
        model['source_quad_budget']=dict(faces=len(counts),fallback=sum(n!=3 for n in counts),
            words=sum(228 if n==12 else 6 if n<3 else 38 if n==4 else 19 for n in counts))
    model['faces']=[replaced.get(i,f) for i,f in enumerate(model['faces']) if i not in removed]
    return len(removed)


def assets(directory,registry,models,mode):
    selected=options(mode)
    cases=[]
    quads=[]
    if selected['quads']:
        for name in registry:
            if mode!='quads' and not selected['fast_quads'] and 'vehicle_projection' in models[name]:continue
            n=source_quads(models[name])
            if n:quads.append(dict(mesh=name,resource=models[name]['resource'],removed_triangle_faces=n))
    if selected['packing']:
        for name in registry:
            model=models[name]
            if 'vehicle_projection' in model:continue
            cases.append(dict(mesh=name,resource=model['resource'],**pack_world(model)))
    report=dict(format='stunts-renderer-evolution-v1',mode=mode,selected=selected,world_vertex_roles=cases,source_quads=quads)
    report['face_costs']=[models[name].get('source_quad_budget',{}).get('faces',len(models[name]['faces'])) for name in registry]
    if selected['visibility']:
        from visibility_lists import generate
        report['visibility']=generate(registry,models,pack_world)
    (directory/'renderer-evolution.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


def declarations(name,model,lines):
    if 'vehicle_projection' in model:return lines
    n=model.get('scene_projection',{}).get('projected_vertices',0)
    text='\n'.join(lines)
    text=change(text,f'static const u16 {name}_svp_faces[] ASSET={{',
        f'static const u16 {name}_svp_faces[] ASSET={{\n{n}, /* drawable prefix; immutable depth tail follows */')
    text=change(text,f',{name}_svp_faces,0}};',f',{name}_svp_faces+1,0}};')
    if 'visibility_parent' in model:
        # The main asset bank is intentionally bounded. New immutable lists
        # use free read-only cartridge-tail space, never expand the 2 MiB ROM.
        text=text.replace(' ASSET',' __attribute__((section(".rodata.visibility")))')
    return text.splitlines()


def prepare(directory):
    meta=json.loads((directory/'renderer-evolution.json').read_text())
    if meta['selected']['packing']:
        path=directory/'vehicle/svp_geometry.c'
        text=path.read_text()
        text=change(text,'u16 projected=m->vertex_dram ? m->svp_faces[-1] : 0;',
                    'u16 projected=m->svp_faces[-1];')
        path.write_text(text)
    if meta['selected']['near']:
        from near_view import prepare as close_views
        close_views(directory)
    else:
        (directory/'renderer_reference_geometry.c').unlink(missing_ok=True)
    if meta['selected']['visibility']:
        from visibility_lists import scene
        path=directory/'menu_scene.c';path.write_text(scene(path.read_text()))
    if meta['selected']['quads']:
        path=directory/'menu_scene.c'
        path.write_text(change(path.read_text(),'LodBudget b = {mesh->face_count, 0, 0};',
            'LodBudget b = {evolution_face_costs[id], 0, 0};'))
    if meta['selected'].get('fast_quads'):
        from quad_fast import scene as accelerate_scene
        path=directory/'menu_scene.c';path.write_text(accelerate_scene(path.read_text()))


def install(rom,directory,catalog):
    meta=json.loads((catalog/'renderer-evolution.json').read_text())
    directory.mkdir(parents=True,exist_ok=True)
    report={}
    # These independently installed routines share the assembler address
    # space. A zero-filled hole in an overlay is never owned by that overlay.
    neighbors={(0xab00,0xb000):bytes(rom[0xab00*2:0xb000*2]),
               (0xb700,0xba00):bytes(rom[0xb700*2:0xba00*2])}
    def assemble(name,text):
        path=directory/(name+'.svp');path.write_text(text);binary=directory/(name+'.bin')
        result=subprocess.run([ROOT/'.cache/tooling/ssp16asm/release/ssp16asm',path,binary],cwd=ROOT,text=True,capture_output=True,check=True)
        assert 'Application error' not in result.stdout,result.stdout
        labels={n:int(v,16) for n,v in re.findall(r'(?m)^(\w+) -> ([0-9A-Fa-f]+)$',result.stdout)}
        return binary.read_bytes(),labels
    if meta['selected']['near']:
        from near_view import install as close_views
        report['near']=close_views(rom,directory,assemble,meta['selected'].get('fast_quads',False))
    if meta['selected']['quads'] or meta['selected']['near']:
        from svp_kernels import sources
        from quad_geometry import source as quad
        from geometry_pipeline import direct_ram
        _,labels=assemble('geometry-labels',sources()['geometry'])
        near=(ROOT/'src/svp/geometry_near.svp').read_text()
        if meta['selected']['near']:
            from near_view import clipping
            near=clipping(near)
        text=quad(near,labels)
        # cpu_render installs the projected-line dispatch in the quad entry's
        # non-quad branch. Reassembly must retain it, as well as its code.
        assert struct.unpack_from('>H',rom,0xa802*2)[0]==0xb700
        text=change(text,'    bra z=0, '+f'{labels["fallback"]:04x}',
                    '    bra z=0, b700')
        if meta['selected']['quads']:text=change(text,'    ld a, (r4)\nquad_fetch:',
                    '    ld a, (r4)\n    ld x, a\n    mod always, shl\n    add a, x\n    mod always, shl\nquad_fetch:')
        if meta['selected'].get('fast_quads'):
            from quad_fast import source as accelerate_quads
            text=accelerate_quads(text)
        blob,symbols=assemble('source-quads',direct_ram(text)[0])
        if meta['selected'].get('fast_quads'):
            assert symbols['quad_fast_area']==0xa980 and symbols['quad_fast_area_end']<0xaa00
            assert symbols['quad_fast_hot_end']<=0xa900 and symbols['quad_area_dispatch']==0xa900
            report['exact_quad_area']='two diagonal products; opposite signs handled before doubled-product subtraction'
            report.update(quad_gather_unrolled=True,quad_copy_unrolled=True,
                          four_vertex_near_area_fast=True,rigid_vehicle_body_quads=True,
                          animated_controls_unchanged=True,local_sort_capacity=5,camera_pair_selected=False)
        # AB00..AE80 is the pixel-work overlay's ROM image; AE80..B000
        # contains independent vehicle cache helpers. Neither may be padded
        # over when replacing the smaller quad routine and its cold clipper.
        assert len(blob)<=0xab00*2
        rom[0xa800*2:0xab00*2]=blob[0xa800*2:].ljust(0x600,b'\0')
        assert struct.unpack_from('>H',rom,0xa802*2)[0]==0xb700
        report['visible_line_dispatch_preserved']=True
        if meta['selected']['quads']:report['quad_fourth_index']='8-bit vertex index; expanded to six-word stride on SSP'
    for (start,end),original in neighbors.items():
        assert rom[start*2:end*2]==original,hex(start)+' neighboring SVP code changed'
    report['neighboring_svp_code_preserved']=True
    return report
