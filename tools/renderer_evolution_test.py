#!/usr/bin/env python3
"""Independent asset conservation and shared-SSP-ROM checks against the baseline.

The frozen catalog is qualification evidence, never a build prerequisite.
Compare identities, source groups, cyclic boundaries and triangle areas instead
of calling the converter's packing or quad-selection implementation.
"""
import argparse,copy,hashlib,json,struct
from pathlib import Path
from project_paths import ROOT,BUILD,GENERATED,ARTIFACTS,source_tree_sha256

BASE=ARTIFACTS/'baselines/renderer-evolution'


def attrs(face):return {k:v for k,v in face.items() if k!='vertices'}
def cross(a,b):return [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]
def subtract(a,b):return [x-y for x,y in zip(a,b)]


def equivalent(old,new):
    for field in ('radius','resource','container','source_primitives'):
        if field in old:assert new[field]==old[field],field
    vehicle='vehicle_projection' in old
    if vehicle:
        assert new['vertices']==old['vertices'] and new['vehicle_projection']==old['vehicle_projection']
        if new==old:return 0,0,0
        role=dict(packed_to_original=list(range(len(old['vertices']))),
            projected_vertices=old['vehicle_projection']['projected_vertices'],
            depth_only_vertices=old['vehicle_projection']['depth_only_vertices'],omitted_vertices=0)
    else:role=new['scene_projection']
    order=role['packed_to_original']
    assert len(order)==len(set(order))==len(new['vertices'])
    assert new['vertices']==[old['vertices'][i] for i in order]
    draw={i for face in new['faces'] for i in face['vertices']}
    if vehicle:draw.update(old['vehicle_projection']['wheel_controls'])
    depth={face['depth_vertex'] for face in new['faces']}-draw
    assert draw==set(range(role['projected_vertices']))
    assert depth==set(range(role['projected_vertices'],len(order)))
    required={i for face in old['faces'] for i in [*face['vertices'],face['depth_vertex']]}
    if vehicle:required.update(old['vehicle_projection']['wheel_controls'])
    assert set(order)==required
    assert role['omitted_vertices']==len(old['vertices'])-len(order)
    cursor=quads=0
    for packed in new['faces']:
        face=copy.deepcopy(packed)
        face['vertices']=[order[i] for i in face['vertices']]
        face['depth_vertex']=order[face['depth_vertex']]
        previous=old['faces'][cursor]
        if face==previous:
            cursor+=1;continue
        # Only a source quad may replace two adjacent triangles. Metadata,
        # insertion identity and signed depth anchors must remain identical.
        pair=old['faces'][cursor:cursor+2]
        assert len(pair)==2 and len(face['vertices'])==4
        assert all(len(f['vertices'])==3 and attrs(f)==attrs(face) for f in pair)
        assert set(face['vertices'])=={i for f in pair for i in f['vertices']}
        source=old['source_primitives'][face['source_primitive']]
        assert source['kind']==4
        boundary=source['indices']
        if vehicle:
            remap={v:i for i,v in enumerate(old['vehicle_projection']['packed_to_original'])}
            boundary=[remap[v]for v in boundary]
            assert not set(face['vertices']).intersection(old['vehicle_projection']['wheel_controls'])
        assert any(face['vertices']==boundary[k:]+boundary[:k] for k in range(4))
        vertices=[old['vertices'][i] for i in face['vertices']]
        normal=cross(subtract(vertices[1],vertices[0]),subtract(vertices[2],vertices[0]))
        assert any(normal) and sum(a*b for a,b in zip(normal,subtract(vertices[3],vertices[0])))==0
        axis=max(range(3),key=lambda i:abs(normal[i]))
        area=lambda indices:sum(cross(old['vertices'][indices[i]],old['vertices'][indices[(i+1)%len(indices)]])[axis] for i in range(len(indices)))
        assert area(face['vertices'])==sum(area(f['vertices']) for f in pair)
        turns=[cross(subtract(vertices[(i+1)%4],vertices[i]),subtract(vertices[(i+2)%4],vertices[(i+1)%4]))[axis] for i in range(4)]
        assert all(turns) and len({v>0 for v in turns})==1
        cursor+=2;quads+=1
    assert cursor==len(old['faces'])
    return quads,0 if vehicle else role['depth_only_vertices'],role['omitted_vertices']


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--catalog',type=Path,default=GENERATED/'opponent-play/catalog')
    p.add_argument('--game',type=Path,default=BUILD/'opponent-play/game')
    p.add_argument('--evidence',type=Path,default=ARTIFACTS/'evidence/renderer-evolution');a=p.parse_args()
    old=json.loads((BASE/'source/catalog/models.json').read_text())['models']
    new=json.loads((a.catalog/'models.json').read_text())['models']
    meta=json.loads((a.catalog/'renderer-evolution.json').read_text())
    totals=[0,0,0]
    for i,(name,model) in enumerate(old.items()):
        values=equivalent(model,new[name]);totals=[a+b for a,b in zip(totals,values)]
        assert meta['face_costs'][i]==len(model['faces']),'Original LOD admission policy changed'
    # These are substantial faults, not alternate valid edge pixels.
    names=[n for n,m in old.items() if 'vehicle_projection' not in m and len(m['faces'])>4]
    negatives=[]
    for field in ('depth_vertex','color','queue_tag'):
        name=names[0];broken=copy.deepcopy(new[name]);broken['faces'][0][field]^=1
        try:equivalent(old[name],broken)
        except AssertionError:negatives.append(field)
        else:raise AssertionError('Changed '+field+' escaped conservation check')
    before=(BASE/'stunts-svp-play.bin').read_bytes();rom=(a.game/'stunts-svp-play.bin').read_bytes()
    assert len(rom)==len(before)==2*1024*1024
    islands=[]
    for start,end in ((0xab00,0xb000),(0xb700,0xba00)):
        assert rom[start*2:end*2]==before[start*2:end*2]
        islands.append(dict(start_word=hex(start),end_word=hex(end),sha256=hashlib.sha256(rom[start*2:end*2]).hexdigest()))
    assert struct.unpack_from('>H',rom,0xa802*2)[0]==0xb700,'Fast line dispatch was lost'
    assert rom[0x10000+64*2:0x14000]==before[0x10000+64*2:0x14000]
    report=dict(passed=True,models=len(old),source_quads=totals[0],depth_only_vertices=totals[1],unused_vertices_removed=totals[2],
        negative_controls_rejected=negatives,neighboring_code=islands,fast_line_dispatch_preserved=True,
        ordinary_reciprocals_unchanged=True,source_tree_sha256=source_tree_sha256(),
        rom_sha256=hashlib.sha256(rom).hexdigest(),catalog_sha256=hashlib.sha256((a.catalog/'models.json').read_bytes()).hexdigest())
    dest=a.evidence/'asset-conservation.json';dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))


if __name__=='__main__':main()
