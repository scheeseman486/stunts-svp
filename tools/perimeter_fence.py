"""Original Stunts perimeter meshes, bounded source changes and qualification."""
import hashlib
import json
import os
import re
import struct
import math
from pathlib import Path
from project_paths import ROOT, ARTIFACTS

BASELINE=ARTIFACTS/'baselines/perimeter-fence'
MANIFEST='c04a9f1392451ba454a83f79e33f64bfbc6b9f85187d4067718d728e06dfdf93'
SOURCE_NAME='src/engine/track_scene.c'


def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def generate(registry, models, ensure, prefix):
    if os.environ.get('PERIMETER_FENCE_REFERENCE') == '1':return None
    from prepare_track import SOURCE,objects
    track=objects((SOURCE/'headless/headless_trackdata.c').read_text(),'struct TRACKOBJECT trkObjectList[215] = {',215)[214]
    corner=objects((SOURCE/'data/full_data.c').read_text(),'struct TRACKOBJECT terrain_scene_objects[19] = {',19)[0]
    base=len(registry)
    ids=[[ensure(t['high']),ensure(t['low'])]for t in (track,corner)]
    assert all(0<=i<len(registry)<256 for row in ids for i in row)
    return dict(base_model_count=base,model_count=len(registry),mesh_ids=ids,
                names=[[registry[i]for i in row]for row in ids],prefix=prefix,
                models={registry[i]:models[registry[i]]for row in ids for i in row},
                resources=[['fenc','zfen'],['cfen','zcfe']],
                recovered_source_sha256={str(p.relative_to(ROOT)):sha(p)for p in [SOURCE/'frame/frame_terrain.c',SOURCE/'data/full_data.c',SOURCE/'headless/headless_trackdata.c',ROOT/'third_party/restunts/src/restunts/asm/seg003.asm']})


def declarations(info):
    if info is None:return []
    return ['#define TRACK_FENCE_METADATA 1',
            'static const u16 track_fence_meshes[2][2] ASSET='+json.dumps(info['mesh_ids']).replace('[','{').replace(']','}')+';']


def reference_source(text):
    return re.sub(r'/\* PERIMETER_FENCE_BEGIN \*/\n.*?\n#endif /\* PERIMETER_FENCE \*/\n/\* PERIMETER_FENCE_END \*/\n?', '', text, flags=re.S)


def source_proof():
    assert sha(BASELINE/'manifest.json')==MANIFEST
    current=(ROOT/SOURCE_NAME).read_text()
    assert current.count('/* PERIMETER_FENCE_BEGIN */')==4
    assert reference_source(current)==(BASELINE/SOURCE_NAME).read_text(),'Unbounded perimeter source change'
    return dict(passed=True,reference_sha256=sha(BASELINE/SOURCE_NAME),current_sha256=sha(ROOT/SOURCE_NAME),added_blocks=4)


def validate_linked(path, enabled, catalog=None):
    from scene_asset_identity import elf
    data,sections,_,symbols=elf(path)
    tables=[s for s in symbols if s['name']=='track_fence_meshes' and s['size']]
    assert len(tables)==int(enabled),'Stale perimeter assets: regenerate the catalog'
    info=None
    if enabled:
        assert tables[0]['size']==8
        info=json.loads((Path(catalog)/('models.json' if catalog else 'track.json')).read_text()).get('perimeter_fence') if catalog else json.loads((ROOT/'generated/track/track.json').read_text()).get('perimeter_fence')
        assert info is not None,'Missing perimeter catalog metadata'
        table=tables[0];section=sections[table['section']]
        offset=section[4]+table['value']-section[3]
        assert list(struct.unpack_from('>4H',data,offset))==sum(info['mesh_ids'],[])
    return dict(enabled=enabled,assets=info)


def asset_delta(current, old, new, before, after):
    """Validate only the four original fence meshes and appended registry data."""
    meta=json.loads((Path(current)/'build-play.json').read_text())['perimeter_fence']
    assert meta['enabled'];info=meta['assets'];source_proof()
    base,count=info['base_model_count'],info['model_count'];prefix=info['prefix']
    assert old.keys()<=new.keys()
    extras={'track_fence_meshes'}
    for i in range(base,count):
        name=f'{prefix}{i:03d}'
        extras.update([name+'_vertices',name+'_faces',name+'_svp_faces','mesh_'+name])
    assert new.keys()-old.keys()==extras,('Unexpected perimeter asset additions',new.keys()-old.keys(),extras)
    growth={'track_meshes':4,'track_radii':2,'track_lod_cost':6}
    for name in old:
        if name in ('menu_patches_DESERT','background_patches') and old[name][1]!=new[name][1]:
            # Earlier reference cartridges retain the separately qualified
            # fourteen-row representation; the ordinary identity path checks it.
            continue
        assert new[name][1]==old[name][1]+(count-base)*growth.get(name,0),('Unexpected asset size change',name)
    def payload(n):
        a,size=new[n];return after[a:a+size]
    def original(n):
        a,size=old[n];return before[a:a+size]
    assert list(struct.unpack('>4H',payload('track_fence_meshes')))==sum(info['mesh_ids'],[])
    from convert_models import pattern_word
    low=dict(info['mesh_ids'])
    lod_restore={}
    for kind,row in enumerate(info['names']):
        for detail,name in enumerate(row):
            m=info['models'][name];assert m['resource']==info['resources'][kind][detail] and m['container']=='GAME1'
            vertices=b''.join(struct.pack('>hhh',*v)for v in m['vertices'])
            assert payload(name+'_vertices')==vertices,('Fence vertices changed',name)
            faces=bytearray();descriptors=bytearray()
            words=fallback=0
            for f in m['faces']:
                n=f.get('count',len(f['vertices']));assert n in (2,3)
                indices=f['vertices']+[0]*(6-len(f['vertices']))
                faces+=struct.pack('>6H4B3H',*indices,n,f['flags'],f['color'],f['material'],f['depth_vertex'],f['queue_tag'],f.get('wheel_colors',0))
                indices=f['vertices'][:3]+[0]*(3-len(f['vertices'][:3]))
                descriptors+=struct.pack('>8H',n,f['flags'],pattern_word(f['color'],f['flags']),*[v*6 for v in indices],f['depth_vertex']*6,f['queue_tag'])
                words+=6 if n<3 else 19;fallback+=n!=3
            assert payload(name+'_faces')==faces and payload(name+'_svp_faces')==descriptors,('Fence face data changed',name)
            mesh=struct.pack('>IIHHIH',new[name+'_vertices'][0],new[name+'_faces'][0],len(m['vertices']),len(m['faces']),new[name+'_svp_faces'][0],0)
            assert payload('mesh_'+name)==mesh,('Fence mesh pointers changed',name)
            i=info['mesh_ids'][kind][detail]
            assert struct.unpack_from('>I',payload('track_meshes'),i*4)[0]==new['mesh_'+name][0]
            radius=math.ceil(math.sqrt(max(sum(v*v for v in p)for p in m['vertices'])))
            assert struct.unpack_from('>H',payload('track_radii'),i*2)[0]==radius
            assert struct.unpack_from('>3H',payload('track_lod_cost'),i*6)==(low.get(i,i),words,fallback)
            if i<base and original('track_lod_cost')[i*6:i*6+2]!=payload('track_lod_cost')[i*6:i*6+2]:
                assert struct.unpack_from('>H',original('track_lod_cost'),i*6)[0]==i
                lod_restore[i*6]=original('track_lod_cost')[i*6:i*6+2]
    return dict(extras=extras,lod_restore=lod_restore,base=base,count=count)


def proof():
    p=ROOT/'docs/implementation/perimeter-fence-validation.json';r=json.loads(p.read_text())
    assert r['passed'] and r['numeric']['cases']==7200
    assert len(r['negative_controls'])==2 and all(c['errors']>0 for c in r['negative_controls'])
    assert len(r['scenes']['cases'])==4 and r['scenes']['passed']
    for n,d in r['source_sha256'].items():assert sha(ROOT/n)==d,n
    return dict(passed=True,report_sha256=sha(p),source_proof=source_proof())
