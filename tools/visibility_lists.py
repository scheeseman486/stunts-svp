"""Conservative immutable face/vertex lists, selected before SVP submission.

Uses the original early-rejection idea with geometric certificates appropriate
to the port's wider view. A list never depends on a particular track or car.
The camera cone is in object space, independent of camera pitch and roll.
"""
import copy
from vehicle_render import change


def hidden(face,vertices,cone,distance):
    if len(face['vertices']) not in (3,4) or face['flags']&1:return False
    p,q,r=[vertices[i] for i in face['vertices'][:3]]
    u=[b-a for a,b in zip(p,q)];v=[b-a for a,b in zip(p,r)]
    normal=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]]
    if not any(normal):return False
    # Eight horizontal octants: main axis has magnitude D, other axis 0..D,
    # and |camera.y| <= D/2. All arithmetic is exact integer asset work.
    main=2 if cone&4 else 0;other=2-main
    sx=-1 if cone&1 else 1;sz=-1 if cone&2 else 1
    signs={0:sx,2:sz}
    coefficient=2*signs[main]*normal[main]+max(0,2*signs[other]*normal[other])+abs(normal[1])
    offset=sum(a*b for a,b in zip(normal,p))
    # Do not remove grazing faces: integer projection can turn a very thin
    # backface into a visible sliver, enabling its authored child primitives.
    # Keep a broad angular dead zone in addition to the coordinate margin.
    if 2*coefficient>=-sum(map(abs,normal)):return False
    # A 16-unit margin avoids edge-on/rounding-sensitive culls. A negative
    # coefficient makes the bound only stronger beyond the minimum distance.
    return coefficient<0 and coefficient*distance-2*offset < -32*sum(map(abs,normal))


def generate(registry,models,pack):
    rows=[];variants=[]
    for index,name in enumerate(registry):
        model=models[name]
        if 'vehicle_projection' in model or 'cloud_projection' in model or not model['source_primitives']:
            rows.append(None);continue
        if len(model['faces'])<16:
            rows.append(None);continue
        distance=2*model['radius']+64
        if distance>8191:
            rows.append(None);continue
        groups={}
        for i,f in enumerate(model['faces']):groups.setdefault(f['source_primitive'],[]).append(i)
        signature_cache={tuple(range(len(model['faces']))):name};entries=[]
        for cone in range(8):
            keep=[];parent_hidden=False
            for source,p in enumerate(model['source_primitives']):
                faces=groups.get(source,[])
                rejected=bool(faces) and all(hidden(model['faces'][i],model['vertices'],cone,distance) for i in faces)
                if not(p['flags']&2):parent_hidden=rejected
                if not rejected and not(p['flags']&2 and parent_hidden):keep.extend(faces)
            keep.sort()
            # Unknown source records always retain the ordinary model.
            if sum(map(len,groups.values()))!=sum(len(groups.get(i,[])) for i in range(len(model['source_primitives']))):
                entries.append(name);continue
            if len(model['faces'])-len(keep)<max(8,len(model['faces'])//8):
                entries.append(name);continue
            signature=tuple(keep)
            if signature not in signature_cache:
                variant=copy.deepcopy(model);variant['faces']=[copy.deepcopy(model['faces'][i]) for i in keep]
                variant_name=f'visibility_{index:03d}_{len(variants):03d}'
                if not keep:signature_cache[signature]=None
                else:
                    role=pack(variant)
                    if len(model['vertices'])-len(variant['vertices'])<8:
                        signature_cache[signature]=name;entries.append(name);continue
                    variant['visibility_parent']=name
                    models[variant_name]=variant
                    variants.append(dict(name=variant_name,parent=name,cone=cone,min_distance=distance,
                        kept_faces=keep,original_faces=len(model['faces']),**role))
                    signature_cache[signature]=variant_name
            entries.append(signature_cache[signature])
        rows.append(dict(distance=distance,entries=entries) if any(n!=name for n in entries) else None)
    return dict(rows=rows,variants=variants,policy='8 conservative object-space cones; near/steep/posed views retain ordinary meshes')


def declarations(meta):
    lines=[]
    for index,row in enumerate(meta['rows']):
        if row:
            pointers=','.join('&mesh_'+n if n else '0' for n in row['entries'])
            lines.append(f'static const Mesh *const visibility_list_{index}[8] ASSET={{'+pointers+'};')
    lines+=['static const Mesh *const *const visibility_lists[] ASSET={'+','.join(f'visibility_list_{i}' if r else '0' for i,r in enumerate(meta['rows']))+'};',
            'static const u16 visibility_distances[] ASSET={'+','.join(str(r['distance']) if r else '0' for r in meta['rows'])+'};']
    return lines


RUNTIME='''/* Immutable lists reject certified backfaces before their vertices reach
   the DSP. Only ordinary unscaled flat instances qualify; the camera itself
   may pitch/roll freely. Near and steep object-relative positions use the
   complete mesh. Stable compaction preserves world and primitive order. */
static void visibility_apply(void) {
    /* Small scenes are CPU-bound; list selection must earn its overhead. */
    if(scene_requested_faces<512)return;
    u16 kept=0;
    for(u16 i=0;i<object_count;i++) {
        Instance *o=objects+i;u16 id=o->flags>>8;
        const Mesh *const *list=visibility_lists[id];
        if(list && o->mesh==track_meshes[id] && !o->pitch && !o->roll && o->scale_q8==256) {
            s16 dx=camera.position.x-o->position.x,dz=camera.position.z-o->position.z;
            s16 x,z;
            if(!(o->yaw&255)) {
                switch((o->yaw>>8)&3) {
                case 0:x=dx;z=dz;break;
                case 1:x=-dz;z=dx;break;
                case 2:x=-dx;z=-dz;break;
                default:x=dz;z=-dx;break;
                }
            } else {
                s16 cy=scene_sine[(o->yaw+256)&1023],sy=scene_sine[o->yaw&1023];
                x=product(dx,cy)-product(dz,sy);z=product(dx,sy)+product(dz,cy);
            }
            s32 ax=x<0?-(s32)x:x,az=z<0?-(s32)z:z;
            s32 d=ax>az?ax:az,dy=(s32)camera.position.y-o->position.y;
            if(d>=visibility_distances[id] && d<=8191 && dy*2<=d && -dy*2<=d) {
                u16 cone=(x<0?1:0)|(z<0?2:0)|(az>ax?4:0);
                o->mesh=list[cone];
                if(!o->mesh)continue;
            }
        }
        if(kept!=i){object_tile[kept]=object_tile[i];objects[kept]=*o;}
        kept++;
    }
    object_count=kept;
}
'''


def scene(text):
    text=change(text,'void scene_finish(',RUNTIME+'\nvoid scene_finish(')
    return change(text,'#ifdef SVP_GEOMETRY\n        geometry_render(',
                  '        visibility_apply();\n#ifdef SVP_GEOMETRY\n        geometry_render(')
