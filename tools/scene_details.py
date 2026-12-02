"""Original roadside objects and distance-selected complete vehicle meshes.

Only the playable catalog opts in. Historical renderer controls keep their
original catalogs and source bodies. No physics, camera or VDP code changes.
"""
import json
from pathlib import Path
from project_paths import ROOT

PLAYER_SOURCE=0xF200
OPPONENT_SOURCE=0xF480
NEAR_DISTANCE=512

def assets(out,tracks,cars,registry,models,ensure,types,compact,full,rigs):
    meshes=[ensure(types[212+i]['high'])for i in range(2)]
    signs=[]
    for t in range(len(tracks)):
        data=json.loads((out/f'T{t}C00/initial.json').read_text())['resources']
        get=lambda key:data[key]['values']
        tile=get('roadside_sign_indices_by_tile')[:900]
        ids=sorted({i for i in tile if i!=255});assert ids==list(range(len(ids))) and len(ids)<=48
        entries=[]
        for i in ids:
            p=get('roadside_sign_positions')[i];shape=get('roadside_sign_shape_indices')[i]
            assert shape in [0,1]
            entries.append(dict(position=[p[k]for k in ['x','y','z']],yaw=get('roadside_sign_headings')[i],shape=shape,index=i))
        # The native track builder supplies the rendering data. These are not
        # inferred from a fixed list of corners or particular track geometry.
        signs.append(dict(tiles=tile,entries=entries))
    high_counts=[len(models[registry[i]]['vertices'])for i in full]
    low_counts=[len(models[registry[i]]['vertices'])for i in compact]
    assert PLAYER_SOURCE>=0xE000+768*6 and PLAYER_SOURCE+max(high_counts+low_counts)*3<=OPPONENT_SOURCE
    assert OPPONENT_SOURCE+max(high_counts[0],low_counts[0])*3<=0xF800
    meta=dict(car_ids=[c['id']for c in cars],full=full,compact=compact,sign_meshes=meshes,signs=signs,
        high_vertices=high_counts,compact_vertices=low_counts,player_source=PLAYER_SOURCE,opponent_source=OPPONENT_SOURCE,near_distance=NEAR_DISTANCE,
        references=['frame/frame_objects.c','track/track_setup.c','headless/headless_trackdata.c'])
    (out/'scene-details.json').write_text(json.dumps(meta,indent=2)+'\n')
    return meta

def declarations(meta,models,registry,rigs):
    vec=lambda v:json.dumps(v,separators=(',',':')).replace('[','{').replace(']','}')
    lines=['#define PLAY_SCENE_DETAILS 1',
        'static const u16 menu_car_full_meshes[] ASSET='+vec(meta['full'])+';',
        'static const u16 menu_sign_meshes[] ASSET='+vec(meta['sign_meshes'])+';',
        'typedef struct {Vec3 position;u16 yaw;u8 shape,index;} RoadsideSign;']
    for t,s in enumerate(meta['signs']):
        lines += [f'static const u8 menu_sign_tiles_{t}[] ASSET='+vec(s['tiles'])+';',
            f'static const RoadsideSign menu_signs_{t}[] ASSET={{'+','.join('{'+vec(e['position'])+','+','.join(map(str,[e['yaw'],e['shape'],e['index']]))+'}'for e in s['entries'])+'};']
    lines += ['static const u8 *const menu_sign_tiles[] ASSET={'+','.join(f'menu_sign_tiles_{t}'for t in range(len(meta['signs'])))+'};',
        'static const RoadsideSign *const menu_signs[] ASSET={'+','.join(f'menu_signs_{t}'for t in range(len(meta['signs'])))+'};',
        'static const u8 menu_sign_counts[] ASSET='+vec([len(s['entries'])for s in meta['signs']])+';']
    for c,r in enumerate(rigs):
        high=models[registry[meta['full'][c]]]
        indices=high.get('vehicle_projection',{}).get('wheel_controls',list(range(8,32)))
        mapping={i:indices[i-8]for i in range(8,32)}
        for face in high['faces']:
            if face.get('count')==12:mapping.update(zip(high['source_primitives'][face['source_primitive']]['indices'],face['vertices']))
        lines += [f'static const WheelRig menu_high_rig_{c} ASSET={{'+vec(r['centers'])+','+vec(r['base'])+','+vec([mapping[i]for i in range(8,32)])+',original_wheel_sine,'+str(PLAYER_SOURCE)+'};']
    lines += ['static const WheelRig *const menu_high_rigs[] ASSET={'+','.join(f'&menu_high_rig_{c}'for c in range(len(rigs)))+'};',
        '#undef TRACK_CAR_HIGH','#undef TRACK_CAR_LOW','#undef TRACK_CAR_CHASE','#undef track_high_rig','#undef track_chase_rig','#undef TRACK_HIGH_VERTEX_COUNT',
        '#define TRACK_CAR_HIGH (menu_car_full_meshes[menu_car_index])','#define TRACK_CAR_CHASE (menu_car_meshes[menu_car_index])',
        '#define TRACK_CAR_LOW TRACK_CAR_CHASE','#define track_high_rig (*menu_high_rigs[menu_car_index])',
        '#define track_chase_rig (*menu_rigs[menu_car_index])',f'#define TRACK_HIGH_VERTEX_COUNT {max(meta["high_vertices"])}']
    return lines

def change(text,old,new):
    assert text.count(old)==1,(old,text.count(old))
    return text.replace(old,new,1)

def scene(text):
    text=change(text,'static WheelPoseCache pose_cache[2];','static WheelPoseCache pose_cache[2];\nstatic u16 player_loaded_id=65535;')
    text=change(text,'u16 fresh = mesh->vertex_count == 0, changed;','u16 fresh = mesh->vertex_count == 0 || player_loaded_id != id, changed;')
    text=change(text,'        mesh->vertex_dram = rig->dram;','        mesh->vertex_dram = rig->dram;\n        pose_cache[slot].valid=0;player_loaded_id=id;')
    # Both RAM caches share this actor's source arena. Switching LOD always
    # refreshes the source and pose cache, including when returning to an old ID.
    start=text.rfind('#ifndef SCENE_CPU_REFERENCE',0,text.index('static void pose_opponent('))
    assert start>=0
    end=text.index('static u16 car_mesh(',start)
    text=text[:start]+'''static u16 opponent_loaded_id=65535;
static void pose_opponent(const WheelPose *pose,u16 id) {
    const WheelRig *rig=id==menu_car_full_meshes[0]?menu_high_rigs[0]:menu_rigs[0];
    const u16 dram=0xF480;
    u16 fresh=!opponent_mesh.vertex_count || opponent_loaded_id!=id;
    if(fresh) {
        opponent_mesh=*track_meshes[id];
        for(u16 i=0;i<opponent_mesh.vertex_count;i++)opponent_vertices[i]=opponent_mesh.vertices[i];
        opponent_mesh.vertices=opponent_vertices;opponent_mesh.vertex_dram=dram;
        opponent_cache.valid=0;opponent_loaded_id=id;
    }
    u16 changed=wheel_pose_update(opponent_vertices,rig,pose,&opponent_cache);
#ifdef SVP_GEOMETRY
    if(fresh) {
        volatile u16 *out=(volatile u16*)(0x300000UL+(u32)dram*2);
        for(u16 i=0;i<opponent_mesh.vertex_count;i++) {*out++=opponent_vertices[i].x;*out++=opponent_vertices[i].y;*out++=opponent_vertices[i].z;}
    } else if(changed) {
        for(u16 w=0;w<CAR_WHEELS;w++)if(changed&(1<<w))for(u16 j=0;j<WHEEL_CONTROLS;j++) {
            u16 i=rig->index[w*WHEEL_CONTROLS+j];volatile u16 *out=(volatile u16*)(0x300000UL+(u32)(dram+i*3)*2);
            *out++=opponent_vertices[i].x;*out++=opponent_vertices[i].y;*out=opponent_vertices[i].z;
        }
    }
#else
    (void)changed;
#endif
}
'''+text[end:]
    text=change(text,'static Camera camera;','''static Camera camera;
static u16 vehicle_near(const Vec3 *p) {
#ifndef SVP_GEOMETRY
    if(getenv("VEHICLE_FORCE_LOW"))return 0;
#endif
    s32 x=(s32)p->x-camera.position.x,y=(s32)p->y-camera.position.y,z=(s32)p->z-camera.position.z;
    if(x < -512 || x > 512 || y < -512 || y > 512 || z < -512 || z > 512)return 0;
    return (s32)(s16)x*(s16)x+(s32)(s16)y*(s16)y+(s32)(s16)z*(s16)z<=262144L;
}''')
    text=change(text,'    pose_opponent(&opponent.wheels);','')
    text=change(text,'    select_tiles(sector);','    pose_opponent(&opponent.wheels,vehicle_near(&opponent.position)?menu_car_full_meshes[0]:menu_car_meshes[0]);\n    select_tiles(sector);')
    text=change(text,'!(id == menu_car_meshes[0] && o->mesh == &opponent_mesh)',
        '!((id == menu_car_meshes[0] || id == menu_car_full_meshes[0]) && o->mesh == &opponent_mesh)')
    text=change(text,'(u16)(menu_car_meshes[0]<<8)','(u16)(opponent_loaded_id<<8)')
    text=change(text,'model(&car, detail ? TRACK_CAR_HIGH : TRACK_CAR_CHASE,',
        'model(&car, vehicle_near(&pose->position) ? TRACK_CAR_HIGH : TRACK_CAR_CHASE,')
    text=change(text,'        if (car_c >= 0 && (car_c == c', '#ifdef PLAY_CAMERA\n        if (!scene_camera_snapshot)\n#endif\n        if (car_c >= 0 && (car_c == c')
    text=change(text,'static Instance local_objects[4];','static Instance local_objects[5];')
    text=change(text,'static s16 local_depth[4];','static s16 local_depth[5];')
    text=change(text,'if (local_count == 4)','if (local_count == 5)')
    # Sign insertion follows the road and its overlay, before both actors, as
    # frame_add_roadside_sign does. The ordinary stable local painter handles it.
    at=text.index('/* PERIMETER_FENCE_BEGIN */\n#if defined(TRACK_FENCE_METADATA)',text.index('static void local_add('))
    text=text[:at]+'''extern u16 simulation_sign_destroyed(u16 index);
static void roadside_sign(const Tile *tile) {
#ifndef SVP_GEOMETRY
    if(getenv("SIGNS_HIDE"))return;
#endif
    if(!tile->element || tile->element>=215)return;
#ifdef PLAY_EDITOR
    if(editor_custom_active) {
        Vec3 p;u16 yaw,shape,index;
        if(editor_track_sign(tile->column,tile->row,&p.x,&yaw,&shape,&index)&&!simulation_sign_destroyed(index)) {
            Instance sign;model(&sign,menu_sign_meshes[shape],&p,yaw,0);local_add(&sign,0);
        }
        return;
    }
#endif
    u16 index=menu_sign_tiles[menu_track_index][tile->row*30+tile->column];
    if(index>=menu_sign_counts[menu_track_index] || simulation_sign_destroyed(index))return;
    const RoadsideSign *s=menu_signs[menu_track_index]+index;
    Instance sign;model(&sign,menu_sign_meshes[s->shape],&s->position,s->yaw,0);local_add(&sign,0);
}
'''+text[at:]
    text=change(text,'#ifndef SCENE_CAR_ONLY\n#ifdef PLAY_CAMERA',
        '        roadside_sign(tile);\n#ifndef SCENE_CAR_ONLY\n#ifdef PLAY_CAMERA')
    return text

def simulation(text):
    return text+'\nu16 simulation_sign_destroyed(u16 index){return index>=48 || state.game_object_destroyed[index]!=0;}\n'

def reference(text):
    text=change(text,'static SimulationPose reference_pose, reference_opponent;',
        'static SimulationPose reference_pose, reference_opponent;\nstatic u8 destroyed_signs[48];\nu16 simulation_sign_destroyed(u16 i){return i>=48 || destroyed_signs[i]!=0;}')
    schema=json.loads((ROOT/'generated/simulation/schema.json').read_text())['state']['schema']
    def size(s):
        if s['kind']=='integer':return s['bytes']
        if s['kind']=='array':return s['length']*size(s['item'])
        return sum(size(v)for v in s['fields'].values())
    offset=0
    for key,value in schema['fields'].items():
        if key=='game_object_destroyed':break
        offset+=size(value)
    else:raise AssertionError('Missing sign destruction flags')
    return change(text,'    const unsigned char *car = state + 338;',f'    memcpy(destroyed_signs,state+{offset},48);\n    const unsigned char *car = state + 338;')
