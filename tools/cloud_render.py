"""Original polygon clouds through the existing batched SVP scene renderer."""
import json
import math
import re
from project_paths import ROOT


def panorama_lateral(angle,sine):
    """DOS travel at panorama scale; continue its edge slope into the wider view."""
    angle=(angle+512)%1024-512
    a=abs(angle)
    sample=lambda n:15000*sine[n]>>14
    full=sample(a)if a<=135 else sample(135)+(a-135)*(sample(135)-sample(134))
    return (full*230*13//(32*168*4))*(-1 if angle<0 else 1)


def assets(directory,registry,models,ensure,optimized=False,quality='fast',panorama_motion=True):
    text=(ROOT/'third_party/restunts-bb11/src/restunts/c/data/full_data.c').read_text()
    offsets=list(map(int,re.findall(r'-?\d+',text.split('cloud_heading_offsets[8] = {',1)[1].split('}',1)[0])))
    shapes=list(map(int,re.findall(r'game3dshapes\[(\d+)\]',text.split('struct SHAPE3D *cloud_shapes[8] = {',1)[1].split('};',1)[0])))
    assert len(offsets)==len(shapes)==8
    ids=[ensure(s)for s in shapes]
    for i in set(ids):
        model=models[registry[i]]
        # Preserve angular size inside the existing <8192-depth fast domain.
        # Bounds, draw vertices and original depth anchors scale together.
        assert all(v[2]==0 for v in model['vertices']), 'Cloud simplification requires planar source Z=0'
        model['vertices']=[[c>>2 for c in v]for v in model['vertices']]
        model['radius']=math.ceil(math.sqrt(max(sum(c*c for c in v)for v in model['vertices'])))
        original_draw_count=len({v for f in model['faces']for v in f['vertices']})
        if optimized and quality!='original':
            from cloud_decimate import decimate
            decimate(model,quality)
        if optimized:
            # Clouds are unsorted, two-sided shapes with no child primitives.
            # Bounds and per-polygon depth centroids never reach the rasterizer.
            # Preserve the original radius; only referenced draw vertices travel
            # through SSP transform/projection and per-instance scratch storage.
            used=sorted({v for f in model['faces']for v in f['vertices']})
            remap={v:i for i,v in enumerate(used)}
            model['cloud_projection']=dict(original_vertices=len(model['vertices']),original_faces=model.get('cloud_decimation',{}).get('original_faces',len(model['faces'])),packed_to_original=used,
                                            omitted_vertices=len(model['vertices'])-len(used),original_draw_vertices=original_draw_count,
                                            omitted_bounds_and_depth=len(model['vertices'])-original_draw_count,removed_draw_vertices=original_draw_count-len(used))
            model['vertices']=[model['vertices'][v]for v in used]
            for f in model['faces']:
                assert f['flags']&1 and not f['queue_tag']&0x8000
                f['vertices']=[remap[v]for v in f['vertices']]
                f['depth_vertex']=f['vertices'][0]

    # The normalized original replay oracle starts with run_game_random=232.
    # Retain that race phase without reading/advancing the simulation RNG.
    meta=dict(offsets=offsets,shapes=shapes,meshes=ids,phase=232,
              height=2790,distance=15000,render_scale=[1,4],render_distance=3750,min_angle=135,max_angle=889,
              prefix_slots=8 if optimized and panorama_motion else 4,source='frame/frame_camera.c:frame_draw_clouds',
              unique_meshes=sorted(set(ids)),
              models=[dict(mesh=i,resource=models[registry[i]]['resource'],
                           vertices=len(models[registry[i]]['vertices']),faces=len(models[registry[i]]['faces']),
                           original_faces=models[registry[i]].get('cloud_projection',{}).get('original_faces',len(models[registry[i]]['faces'])))for i in sorted(set(ids))])
    if optimized:
        meta.update(optimized=True,quality=quality)
        if panorama_motion:
            # Preserve the executed DOS focal X=230 at panorama scale, extending
            # the original edge slope to cover the port's wider scenery view.
            meta['panorama_motion']=dict(dos_focal_x=230,panorama_scale=[13,32],
                target_focal=168,period=416,placement='dos-sine-tangent-extension',
                dos_angle_limit=135,lateral_scale=[1495,2688],mesh_size_preserved=True,
                admission='actual cloud mesh cost from residual world budget')
            meta['draw_extents']=[max(abs(v[axis])for i in set(ids)for v in models[registry[i]]['vertices'])for axis in [0,1]]
    assert meta['unique_meshes']==list(range(min(ids),min(ids)+3))
    (directory/'clouds.json').write_text(json.dumps(meta,indent=2)+'\n')
    return meta


def declarations(meta):
    vec=lambda values:'{'+','.join(map(str,values))+'}'
    result=['#define PLAY_CLOUDS 1',
            'static const u16 cloud_meshes[8] ASSET='+vec(meta['meshes'])+';',
            'static const u16 cloud_offsets[8] ASSET='+vec(meta['offsets'])+';',
            '#define CLOUD_PHASE '+str(meta['phase']),
            '#define CLOUD_PREFIX_SLOTS '+str(meta['prefix_slots'])]
    if meta.get('panorama_motion'):
        result+=['#define CLOUD_PANORAMA_MOTION 1']
        # Mesh extents are supplied below by assets(), after quality selection.
        result+=['#define CLOUD_MAX_X '+str(meta['draw_extents'][0]),
                 '#define CLOUD_MAX_Y '+str(meta['draw_extents'][1])]
    if meta.get('optimized'):
        sine=[round(math.sin(i*math.tau/1024)*16384)for i in range(1024)]
        assert len(sine)==1024
        heads=[0];placements=[]
        for yaw in range(1024):
            cy,sy=sine[(yaw+256)&1023],sine[yaw]
            for offset,mesh in zip(meta['offsets'],meta['meshes']):
                angle=(offset-yaw+meta['phase'])&1023
                if meta.get('panorama_motion'):
                    lateral=panorama_lateral(angle,sine)
                else:
                    if 135<=angle<=889:continue
                    lateral=3750*sine[angle]>>14
                x=(lateral*cy>>14)+(3750*sy>>14)
                z=(3750*cy>>14)-(lateral*sy>>14)
                placements.append([x,z,mesh])
            heads.append(len(placements))
        result+=['#define CLOUD_RUNTIME_FAST 1',
                 '#define CLOUD_FIRST_MESH '+str(min(meta['unique_meshes'])),
                 'static const u16 cloud_original_faces[3] ASSET='+vec([m['original_faces']for m in meta['models']])+';']
        if meta.get('panorama_motion'):
            # Every panorama heading retains all eight source placements.
            # Their mesh order is invariant; only X/Z vary with heading.
            assert heads == list(range(0,8193,8))
            assert all(p[2] == meta['meshes'][i%8] for i,p in enumerate(placements))
            result+=['#define CLOUD_PLACEMENT_ROWS 1',
                 'typedef struct {s16 x,z;} CloudPlacement;',
                 'static const CloudPlacement cloud_placements[1024][8] ASSET={'
                 + ','.join('{'+','.join(vec(p[:2])for p in placements[i:i+8])+'}'for i in range(0,8192,8))+'};']
        else:
            result+=[
                 'typedef struct {s16 x,z;u16 mesh;} CloudPlacement;',
                 'static const u16 cloud_heads[1025] ASSET='+vec(heads)+';',
                 'static const CloudPlacement cloud_placements[%d] ASSET='%len(placements)+'{'+','.join(vec(p)for p in placements)+'};']
        if meta.get('panorama_motion'):
            lateral=[]
            for angle in range(1024):
                lateral.append(panorama_lateral(angle,sine))
            result+=['static const s16 cloud_lateral[1024] ASSET='+vec(lateral)+';']
    return result


HELPERS=r'''
/* Cloud prefix slots avoid shifting/copying the prepared world instances.
   Budgets and LOD decisions always belong to the world first. */
static u16 cloud_count;
#ifndef SVP_GEOMETRY
static u16 cloud_source[CLOUD_PREFIX_SLOTS];
#endif
static u16 cloud_admit(void) {
    cloud_count=0;
#ifndef SVP_GEOMETRY
    if(getenv("CLOUDS_HIDE"))return 0;
#endif
    if(scene_overflow || object_count==MAX_INSTANCES)return 0;
    s16 cy=scene_sine[(camera.yaw+256)&1023],sy=scene_sine[camera.yaw&1023];
    s16 cp=scene_sine[(camera.pitch+256)&1023],sp=scene_sine[camera.pitch&1023];
    s16 pitch=camera.pitch&1023;
    if(!(camera.roll&1023) && pitch<128 && camera.position.y>=-10000 && camera.position.y<=10000) {
        /* All original cloud vertices are at least 2695-camera.y high.
           A conservative two-pixel margin rejects the usual chase sky before
           submitting any extra DSP descriptors; pitch/roll edge views stay on
           the normal SVP clipping path. */
        s16 y=product(2695-camera.position.y,cp)+product(15000,sp);
        s16 z=product(15000,cp)-product(2695-camera.position.y,sp);
        if(z>64 && (s32)y*168>(s32)z*82)return 0;
    }
    LodBudget remaining=cloud_remaining;
#ifdef CLOUD_PANORAMA_MOTION
    s16 cloud_left=-32768,cloud_right=32767;
    if(camera.position.y>=-10000 && camera.position.y<=10000) {
        /* Solve one dominant screen-axis frustum interval for the whole
           billboard strip. Solve once per camera; each placement then
           needs only two comparisons. Bounds include the complete selected
           meshes and fixed-point error, for every pitch and roll. */
        s16 cr=scene_sine[(camera.roll+256)&1023],sr=scene_sine[camera.roll&1023];
        s16 acr=cr<0?-cr:cr,asr=sr<0?-sr:sr;
        s16 a=acr>=asr?cr:-sr,b=acr>=asr?sr:cr;
        s16 half=acr>=asr?128:80;
        s16 height=(s16)(2790-camera.position.y)>>2;
        s16 far_z=product(3750,cp)-product(height,sp)+product(CLOUD_MAX_Y,sp<0?-sp:sp)+8;
        if(far_z<=64)return 0;
        s16 by=product(b,cp);if(by<0)by=-by;
        s16 extent=product(a<0?-a:a,CLOUD_MAX_X)+product(by,CLOUD_MAX_Y)+16;
        s16 center=product(product(height,cp)+product(3750,sp),b);
        if(a<0){a=-a;center=-center;}
        s16 limit=(s32)far_z*half/168+extent;
        cloud_left=(s32)(-limit-center)*16384/a-4;
        cloud_right=(s32)(limit-center)*16384/a+4;
    }
#endif
#if defined(CLOUD_RUNTIME_FAST) && defined(SVP_GEOMETRY)
    u16 heading=camera.yaw&1023;
#ifdef CLOUD_PLACEMENT_ROWS
    const CloudPlacement *end=cloud_placements[heading]+8;
    u16 source=0;
    for(const CloudPlacement *p=cloud_placements[heading];p<end && object_count+cloud_count<MAX_INSTANCES;p++,source++) {
        u16 id=cloud_meshes[source];
#else
    const CloudPlacement *end=cloud_placements+cloud_heads[heading+1];
    u16 source=0;
    for(const CloudPlacement *p=cloud_placements+cloud_heads[heading];p<end && object_count+cloud_count<MAX_INSTANCES;p++,source++) {
        u16 id=p->mesh;
#endif
#else
    for(u16 i=0;i<8 && cloud_count<CLOUD_PREFIX_SLOTS && object_count+cloud_count<MAX_INSTANCES;i++) {
        u16 angle=(cloud_offsets[i]-camera.yaw+CLOUD_PHASE)&1023;
#ifndef CLOUD_PANORAMA_MOTION
        if(angle>=135 && angle<=889)continue;
#endif
        u16 id=cloud_meshes[i];
#endif
        s16 lateral;
#ifdef CLOUD_PANORAMA_MOTION
#ifdef SVP_GEOMETRY
        u16 angle=(cloud_offsets[source]-camera.yaw+CLOUD_PHASE)&1023;
        lateral=cloud_lateral[angle];
#else
        s16 signed_angle=((angle+512)&1023)-512;
        u16 magnitude=signed_angle<0?-signed_angle:signed_angle;
        s32 full=product(15000,scene_sine[magnitude>135?135:magnitude]);
        if(magnitude>135)full+=(s32)(magnitude-135)*(product(15000,scene_sine[135])-product(15000,scene_sine[134]));
        lateral=full*(230*13L)/(32*168*4);
        if(signed_angle<0)lateral=-lateral;
#endif
        if(lateral<cloud_left || lateral>cloud_right)continue;
#endif
        LodBudget b=mesh_budget(id,track_meshes[id]);
#if defined(CLOUD_RUNTIME_FAST) && !defined(CLOUD_PANORAMA_MOTION)
        b.faces=cloud_original_faces[id-CLOUD_FIRST_MESH];b.words=b.faces*19;
#endif
        b.fallback=b.faces; /* Reserve even a wholly clipped CPU fallback. */
        if(!reserve_budget(&remaining,b))continue;
        /* DOS pins view depth to 15000 after rotating the lateral offset.
           Panorama anchors scale the DOS sine's projected travel, extending
           its edge slope for this wider view. Mesh size and pitch/roll remain.
           Undo yaw into quarter-scale camera-relative world coordinates.
           The DSP performs
           the normal billboard matrix, pitch/roll, projection and clipping.
           Signed wrapping is the same coordinate convention as world meshes. */
#if defined(CLOUD_RUNTIME_FAST) && defined(SVP_GEOMETRY)
        s16 x=p->x,z=p->z;
#else
#ifndef CLOUD_PANORAMA_MOTION
        lateral=product(3750,scene_sine[angle]);
#endif
        s16 x=product(lateral,cy)+product(3750,sy);
        s16 z=product(3750,cy)-product(lateral,sy);
#endif
#ifndef SVP_GEOMETRY
        cloud_source[cloud_count]=i;
#endif
        Instance *o=cloud_scene_instances+cloud_count++;
        *o=(Instance){track_meshes[id],
            {(s16)(camera.position.x+x),
             (s16)(camera.position.y+((s16)(2790-camera.position.y)>>2)),
             (s16)(camera.position.z+z)},
            camera.yaw,256,0,0,(u16)((id<<8)|0x41)};
    }
    /* Source cloud order is retained, followed by every world shape. The
       sorter already uses shape-bounded insertion, so clouds cannot hide a
       later road/car or alter any world's parent/child insertion cursor. */
    return cloud_count;
}
static void cloud_prefix(void) {
    /* Right-align at the reserved prefix's end; at most eight bounded copies. */
    for(s16 i=(s16)cloud_count-1;i>=0;i--)
        cloud_scene_instances[CLOUD_PREFIX_SLOTS-cloud_count+i]=cloud_scene_instances[i];
}
'''


def scene(text):
    old='static Instance objects[MAX_INSTANCES];'
    assert text.count(old)==1
    text=text.replace(old,'''/* Keep the observer's objects symbol on the complete immutable arena. */
static Instance cloud_scene_instances[MAX_INSTANCES+CLOUD_PREFIX_SLOTS] __asm__("objects");
#define objects (cloud_scene_instances+CLOUD_PREFIX_SLOTS)''')
    # Reuse the world admission pass's exact residual budget. Clouds never
    # repeat that O(instance-count) ROM metadata walk on the 68000.
    old='typedef struct { u16 faces, words, fallback; } LodBudget;'
    assert text.count(old)==1
    text=text.replace(old,old+'\nstatic LodBudget cloud_remaining;')
    old='    if (faces <= MAX_POLYGONS && words <= 0x9000 - 0x6006 && fallback <= 128)\n        return;'
    assert text.count(old)==1
    text=text.replace(old,'    if (faces <= MAX_POLYGONS && words <= 0x9000 - 0x6006 && fallback <= 128) {\n        cloud_remaining=(LodBudget){MAX_POLYGONS-faces,0x9000-0x6006-words,128-fallback};\n        return;\n    }')
    old='    object_count = kept;\n}\nstatic void shorten_view'
    assert text.count(old)==1
    text=text.replace(old,'    object_count = kept;\n    cloud_remaining=remaining;\n}\nstatic void shorten_view')
    needle='void scene_finish(RasterSink sink, void *ctx, RenderStats *stats) {'
    assert text.count(needle)==1
    text=text.replace(needle,HELPERS+'\n'+needle)
    needle='    admit_scene();'
    assert text.count(needle)==1
    text=text.replace(needle,needle+'\n    cloud_admit();\n    cloud_prefix();')
    needle='        scene_attempts++;'
    assert text.count(needle)==1
    text=text.replace(needle,needle+'\n        if(scene_lod)cloud_count=0;')
    for sink in ['sink','collect_scene']:
        old='geometry_render(objects, object_count, &camera, '+sink+','
        assert text.count(old)==1
        text=text.replace(old,'geometry_render(objects-cloud_count, object_count+cloud_count, &camera, '+sink+',')
    return text


def backend(text):
    needle='static u16 active_vertices = 0xe000;'
    assert text.count(needle)==1
    text=text.replace(needle,needle+'\nstatic u16 cloud_cache_ready;')
    needle='    svp_error = 0;'
    assert text.count(needle)==1
    text=text.replace(needle,needle+'''
    if(!cloud_cache_ready) {
        /* Persistent cloud packet slots follow the tile packer's final link.
           Invalidate on CPU reset; geometry keys handle menu/camera changes. */
        volatile u16 *a=(volatile u16*)0x30b900,*b=(volatile u16*)0x30bc80;
        a[0]=b[0]=a[29]=b[29]=a[30]=b[30]=0;
        cloud_cache_ready=1;
    }''')
    needle='            d[41]=projected;'
    assert text.count(needle)==1
    return text.replace(needle,needle+'''
            d[42]=(o->flags&0x40) && end<2 ? 0x5c80+end*0x1c0 : 0;''')


def game(text):
    """Keep a camera curtain bounded by pausing simulation until its first image."""
    old='''            draw(seq);
            continue;
        }
#endif'''
    assert text.count(old)==1
    return text.replace(old,'''            /* The first new layout is still hidden by the loading curtain.
               Do not let an expensive physics step interrupt its geometry or
               delay its first upload. Resume the same timestep clock only
               after both existing producers have published the complete image. */
#ifndef NO_GEOMETRY_OVERLAP
            void (*resume_geometry_service)(void)=svp_geometry_service;
            svp_geometry_service=0;
#endif
            draw(seq);
            raster_drain();video_drain();
#ifndef NO_GEOMETRY_OVERLAP
            svp_geometry_service=resume_geometry_service;
#endif
            epoch=refresh_count()-elapsed;
            continue;
        }
#endif''')
