"""Exact live track-descriptor addressing and scene preparation reductions."""
import json
from project_paths import ROOT
from vehicle_render import change

DESCRIPTOR='''static __inline__ __attribute__((always_inline)) struct TRACKOBJECT *qs_object(legacy_u8 tile) {
#ifdef __m68k__
    _Static_assert(sizeof(struct TRACKOBJECT)==20,"68000 track descriptor size");
    /* tile is zero-extended first; the word operations cannot overflow 16
       bits (255*20=5100), so the upper word remains zero. */
    legacy_u32 index=tile,offset=index;
    __asm__("lsl.w #2,%0\\n add.w %1,%0\\n lsl.w #2,%0"
        : "+&d"(offset):"d"(index):"cc");
    return (struct TRACKOBJECT*)((legacy_u8*)trkObjectList+offset);
#else
    return &trkObjectList[tile];
#endif
}
'''

def physics(name,text,settings):
    if name!='track/trackobj.c' or not settings.get('descriptor_stride'):return text
    text=change(text,'static struct TRACKOBJECT *cpu_object_center(',DESCRIPTOR+'static struct TRACKOBJECT *cpu_object_center(')
    text=change(text,'struct TRACKOBJECT *object=&trkObjectList[tile];','struct TRACKOBJECT *object=qs_object(tile);')
    return change(text,'track_object=&trkObjectList[track_tile];','track_object=qs_object(track_tile);')

def scene(text,settings):
    if settings.get('hidden_player'):
        old='    wheel_ownership(pose, wheel_coords, sector, &car_c, &car_r, &bias);'
        new='''/* The first-person player body is suppressed at submit. Ownership
       and its bias have no remaining consumer; retain every world/opponent
       slot and the original painter sort. Diagnostic car-only keeps its walk. */
#if defined(PLAY_CAMERA) && !defined(SCENE_CAR_ONLY)
    if(!scene_camera_snapshot)
#endif
'''+old
        text=change(text,old,new)
    if settings.get('scene_o3'):
        text='#ifdef __m68k__\n#pragma GCC optimize("O3")\n#endif\n'+text
    return text

def prepare(directory,mode):
    marker=directory/'query-scene.json'
    if mode=='reference':marker.unlink(missing_ok=True);return
    settings=dict(format='stunts-query-scene-v1',mode=mode,
        descriptor_stride=mode in ('queries','all'),
        scene_o3=mode in ('scene','all'),hidden_player=mode in ('camera','all'))
    path=directory/'menu_scene.c';path.write_text(scene(path.read_text(),settings))
    marker.write_text(json.dumps(settings,indent=2)+'\n')
