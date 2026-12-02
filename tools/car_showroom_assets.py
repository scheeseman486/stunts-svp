"""Original DOS car0 meshes, sharing the production material/primitive format."""
import copy,hashlib,json,struct,subprocess,zipfile
from pathlib import Path
from project_paths import ROOT
from build_resources import command
from portrait_codec import decode, encode, pack, words as decode_words
from inspect_assets import resources
import convert_models as converter
from vehicle_render import pack as pack_vertices
from renderer_evolution import source_quads
from renderer_evolution_test import equivalent as equivalent_surfaces

ADDRESS=0x1b0000

def prepare(out,cars,paint_catalog=None,*,pack_faces=False):
    converter.BUILD=out
    mapping,_,_=converter.material_tables()
    blob=bytearray();meshes=[];extents=[];records=[]
    def put(data):
        address=ADDRESS+len(blob);blob.extend(data)
        if len(blob)&1:blob.append(0)
        return address
    with zipfile.ZipFile(ROOT/'DOS/STUNTS11.zip')as archive:
        for car in cars:
            ident=car['id'];packed=out/('ST'+ident+'.P3S');decoded=out/('ST'+ident+'.3SH')
            packed.write_bytes(archive.read(packed.name))
            subprocess.run(command([ROOT/'third_party/stunpack/src/stunpack','-q',packed,decoded]),check=True,capture_output=True)
            original=dict(resources(decoded.read_bytes()))['car0'];model=pack_vertices(converter.convert(original,0,mapping),[])
            if paint_catalog:model=paint_catalog.model(model)
            triangles=copy.deepcopy(model);quads=source_quads(model)
            checked,_,_=equivalent_surfaces(triangles,model);assert checked==quads
            vertices=model['vertices'];faces=model['faces'];vp=put(b''.join(struct.pack('>hhh',*v)for v in vertices));words=[]
            for face in faces:
                count=face.get('count',len(face['vertices']));assert count in [2,3,4,12]
                if paint_catalog:
                    words.extend(paint_catalog.native(face,True));continue
                if count==12:
                    values=[12,face['flags'],converter.pattern_word(face['color'],face['flags']),face['vertices'][0]*6,face['vertices'][3]*6,converter.pattern_word(face['wheel_colors']&255,4),converter.pattern_word(face['wheel_colors']>>8,4),face['queue_tag']]
                else:
                    indices=face['vertices'][:3]+[0]*(3-len(face['vertices'][:3]));flags=face['flags']
                    if count==4:
                        assert face['vertices'][3]<=255
                        flags|=face['vertices'][3]<<8
                    values=[count,flags,converter.pattern_word(face['color'],face['flags']),*[i*6 for i in indices],face['depth_vertex']*6,face['queue_tag']]
                assert len(values)==8;words.extend(values)
            projected=model['vehicle_projection']['projected_vertices']
            if pack_faces:
                columns=[words[i::8] for i in range(8)]
                encoded_faces=encode(pack([value for column in columns for value in column]))
                restored=decode_words(decode(encoded_faces,len(words)))
                assert [restored[column*len(faces)+row]
                        for row in range(len(faces)) for column in range(8)]==words
                assert len(words)<=0x1000
                fp=put(pack([projected])+encoded_faces)+2
            else:
                fp=put(pack([projected,*words]))+2
            mesh=put(struct.pack('>IIHHIH',vp,0,len(vertices),len(faces),fp,0));meshes.append(mesh);extent=max(abs(v[a])for v in vertices for a in [0,2]);extents.append(extent)
            records.append(dict(id=ident,resource='car0',source_sha256=hashlib.sha256(original).hexdigest(),source_vertices=model['source_vertex_count'],source_primitives=model['source_primitive_count'],vertices=len(vertices),projected_vertices=projected,depth_only_vertices=len(vertices)-projected,faces=len(faces),triangle_reference_faces=len(triangles['faces']),source_quads=quads,surface_equivalence_checked=True,source_quad_vertices=[f['vertices']for f in faces if len(f['vertices'])==4 and f.get('count')!=12],cpu_fallback_lines=0,mesh=mesh,vertices_address=vp,faces_address=fp))
    assert ADDRESS+len(blob)<=0x200000
    (out/'showroom.bin').write_bytes(blob)
    report=dict(address=ADDRESS,bytes=len(blob),models=records,packed_faces=pack_faces,format='Native SVP eight-word faces; original coordinate scale, production palette. CPU face arrays omitted; fallbacks read native descriptors.')
    (out/'showroom.json').write_text(json.dumps(report,indent=2)+'\n')
    return meshes,extents,report
