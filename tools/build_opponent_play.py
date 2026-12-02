#!/usr/bin/env python3
"""Build the playable game, original AI, cockpit, roadside signs and vehicle LODs.

Source overlays and converted assets regenerate from saved project inputs.
Historical renderer controls retain their own catalog and output directory.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from build_lock import exclusive_lock
from project_paths import ROOT, GENERATED, BUILD
from build_resources import apply
import menu_catalog as catalog
from oracle import generated

CAT = GENERATED/'opponent-play/catalog'
DRIVE = ROOT/'work/opponent-play/drive'
OUT = BUILD/'opponent-play/game'

def catalog_lock():
    return exclusive_lock(ROOT/'work/opponent-play/catalog.lock')

def run(args, log=None, **kwargs):
    if log:
        with log.open('w') as f:
            return subprocess.run(list(map(str,args)),cwd=ROOT,stdout=f,stderr=f,check=True,**kwargs)
    return subprocess.run(list(map(str,args)),cwd=ROOT,check=True,**kwargs)


def scene_overlay(text):
    text=text.replace('static Mesh posed_meshes[2];','''static Mesh opponent_mesh;
static Vec3 opponent_vertices[TRACK_HIGH_VERTEX_COUNT];
static WheelPoseCache opponent_cache;
extern void simulation_opponent_pose(SimulationPose *pose);
static Mesh posed_meshes[2];''')
    # SimulationPose is normally included below the asset includes, before this point.
    at=text.index('static u16 car_mesh(')
    helper='''/* Independent immutable source arena: player ends before DF00; NSX ends
   below E000, where the geometry output arena begins. */
static void pose_opponent(const WheelPose *pose) {
    WheelRig rig=*menu_rigs[0];rig.dram=0xDF00;
    u16 fresh=!opponent_mesh.vertex_count;
    if(fresh) {
        opponent_mesh=*track_meshes[menu_car_meshes[0]];
        for(u16 i=0;i<opponent_mesh.vertex_count;i++)opponent_vertices[i]=opponent_mesh.vertices[i];
        opponent_mesh.vertices=opponent_vertices;opponent_mesh.vertex_dram=rig.dram;
    }
    u16 changed=wheel_pose_update(opponent_vertices,&rig,pose,&opponent_cache);
#ifdef SVP_GEOMETRY
    if(fresh || changed) {
        volatile u16 *out=(volatile u16*)(0x300000UL+(u32)rig.dram*2);
        for(u16 i=0;i<opponent_mesh.vertex_count;i++) {
            *out++=opponent_vertices[i].x;*out++=opponent_vertices[i].y;*out++=opponent_vertices[i].z;
        }
    }
#else
    (void)changed;
#endif
}
'''
    optimized=helper.replace('    WheelRig rig=*menu_rigs[0];rig.dram=0xDF00;',
        '    const WheelRig *rig=menu_rigs[0];const u16 dram=0xDF00;')
    optimized=optimized.replace('rig.dram','dram').replace('&rig,pose','rig,pose')
    begin=optimized.index('    if(fresh || changed) {')
    end=optimized.index('\n#else\n    (void)changed;',begin)
    optimized=optimized[:begin]+'''    if(fresh) {
        volatile u16 *out=(volatile u16*)(0x300000UL+(u32)dram*2);
        for(u16 i=0;i<opponent_mesh.vertex_count;i++) {
            *out++=opponent_vertices[i].x;*out++=opponent_vertices[i].y;*out++=opponent_vertices[i].z;
        }
    } else if(changed) {
        for(u16 w=0;w<CAR_WHEELS;w++)if(changed&(1<<w))
            for(u16 j=0;j<WHEEL_CONTROLS;j++) {
                u16 index=rig->index[w*WHEEL_CONTROLS+j];
                volatile u16 *out=(volatile u16*)(0x300000UL+(u32)(dram+index*3)*2);
                *out++=opponent_vertices[index].x;*out++=opponent_vertices[index].y;*out=opponent_vertices[index].z;
            }
    }'''+optimized[end:]
    helper='#ifndef SCENE_CPU_REFERENCE\n'+optimized+'#else\n'+helper+'#endif\n'
    text=text[:at]+helper+text[at:]
    text='#ifndef SVP_GEOMETRY\n#include <stdlib.h>\n#endif\n'+text
    text=text.replace('    if (!o->mesh)\n        return;', '    if (!o->mesh)\n        return;\n#ifndef SVP_GEOMETRY\n    if(o->mesh==&opponent_mesh && getenv("OPPONENT_HIDE"))return;\n#endif',1)
    text=text.replace('return mesh == track_meshes[TRACK_CAR_HIGH]', 'return mesh == &opponent_mesh || mesh == track_meshes[TRACK_CAR_HIGH]',1)
    text=text.replace('scene_camera_snapshot && car_mesh(o->mesh)', 'scene_camera_snapshot && car_mesh(o->mesh) && o->mesh != &opponent_mesh',1)
    text=text.replace('!(id == TRACK_CAR_CHASE && o->mesh == posed_meshes + 1)))', '!(id == TRACK_CAR_CHASE && o->mesh == posed_meshes + 1) &&\n         !(id == menu_car_meshes[0] && o->mesh == &opponent_mesh)))',1)
    text=text.replace('if (id == TRACK_CAR_HIGH || id == TRACK_CAR_CHASE)\n        radius', 'if (id == TRACK_CAR_HIGH || id == TRACK_CAR_CHASE || o->mesh == &opponent_mesh)\n        radius',1)
    start=text.index('    current_wheel_pose = pose->wheels;')
    snapshot='''    SimulationPose opponent_live;
    TrackPose opponent;
    simulation_opponent_pose(&opponent_live);
    opponent.position=(Vec3){opponent_live.x,opponent_live.y,opponent_live.z};
    opponent.angles=(Vec3){opponent_live.yaw,opponent_live.pitch,opponent_live.roll};
    opponent.surface=opponent_live.surface;opponent.crash=opponent_live.crash;
    opponent.fraction_x=opponent_live.fraction_x;opponent.fraction_z=opponent_live.fraction_z;
    opponent.wheels=opponent_live.wheels;
    Vec3 opponent_wheels[4];
    for(u16 w=0;w<4;w++)opponent_wheels[w]=(Vec3){opponent_live.wheel_coords[w*3],opponent_live.wheel_coords[w*3+1],opponent_live.wheel_coords[w*3+2]};
    pose_opponent(&opponent.wheels);
'''
    text=text[:start]+snapshot+text[start:]
    # Reuse the original tile ownership and road bias algorithm for the second
    # actor. Local sorting supports road + overlay + both cars (four entries).
    begin=text.index('    geometry_rotation(rotation, -pose->angles.x',text.index('    select_tiles(sector);'))
    conditional=text.rfind('/* SCENE_CPU_BEGIN */',text.index('    select_tiles(sector);'),begin)
    if conditional>=0:begin=conditional
    end=text.index('    TRACE("heading',begin)
    ownership=text[begin:end]
    ownership=re.sub(r'\bpose\b', '(&opponent)', ownership)
    for old,new in [('wheel_coords','opponent_wheels'),('car_c','opponent_c'),('car_r','opponent_r'),('best','opponent_best'),('bias','opponent_bias')]:
        ownership=re.sub(r'\b'+old+r'\b',new,ownership)
    text=text[:end]+'''    s16 opponent_c=-1,opponent_r=-1,opponent_best=-1,opponent_bias=0;
'''+ownership+text[end:]
    text=text.replace('if (bias)\n                        bias = -1024;', 'if (bias)\n                        bias = -1024;\n                    if(opponent_bias)opponent_bias=-1024;')
    needle='        local_draw();'
    assert text.count(needle)==1
    text=text.replace(needle,'''        if(opponent_c>=0 && (opponent_c==c || ((multi&2) && opponent_c==c+1)) &&
           (opponent_r==r || ((multi&1) && opponent_r==r-1)) && opponent.crash!=2) {
            Instance other={&opponent_mesh,opponent.position,(u16)-opponent.angles.x,256,
                            (s16)-opponent.angles.y,(s16)-opponent.angles.z,(u16)(menu_car_meshes[0]<<8)};
            local_add(&other,depth_mask?opponent_bias:0);
        }
'''+needle,1)
    text=text.replace('void menu_scene_reset(void) {', 'void menu_scene_reset(void) { opponent_mesh.vertex_count=0;opponent_cache.valid=0;',1)
    return text


def prepare(smooth=True, selectable=True, cockpit=True, details=True, vehicle_fast=True, cpu_fast=True, masked_visibility=True, aligned_background=True, clouds=True, cloud_fast=True, cloud_quality='fast',cloud_motion=True,render_fast=True,renderer_experiment='full',cpu_work_mode='all',vector_contact_mode='all',query_scene_mode='all',physics_fallback_mode='all',horizon=False,debris=False,compact_h40_storage=False):
    # Retained pre-cockpit controls use the old raster/viewport ABI. Keep those
    # catalogs intact; exact vehicle reuse requires the runtime viewport path.
    vehicle_fast=vehicle_fast and cockpit and details
    cpu_fast=cpu_fast and vehicle_fast and selectable and smooth
    masked_visibility=masked_visibility and cpu_fast
    aligned_background=aligned_background and masked_visibility
    clouds=clouds and aligned_background
    if not(render_fast and clouds and cloud_fast and cloud_motion):renderer_experiment='reference'
    from prepare_game_inputs import prepare as inputs
    inputs()
    if not(ROOT/'generated/menu/catalog/menu_scene_assets.h').exists():
        run(['python3','tools/build_menu.py','--no-catalog'])
    CAT.mkdir(parents=True,exist_ok=True);DRIVE.mkdir(parents=True,exist_ok=True)
    tracks,cars=catalog.inventory()
    # Regenerate wrappers from current sources before copying the solo catalog.
    if cockpit:
        from cockpit_runtime_overlay import source as cockpit_source
        game_source=cockpit_source('src/game.c')
        if clouds and cloud_fast and cloud_motion:
            from cloud_render import game as cloud_game
            game_source=cloud_game(game_source)
        catalog.overlays(game_source=game_source,genesis_source=cockpit_source('src/genesis.c'))
    else:catalog.overlays()
    catalog.scene(tracks,cars,details=details,vehicle_fast=vehicle_fast and details,masked_visibility=masked_visibility,clouds=clouds,cloud_fast=cloud_fast,cloud_quality=cloud_quality,cloud_motion=cloud_motion,renderer_experiment=renderer_experiment,debris=debris)
    import menu_background
    menu_background.main()
    for p in (ROOT/'generated/menu/catalog').iterdir():
        if p.is_file():shutil.copyfile(p,CAT/p.name)
        elif p.is_dir() and p.name.startswith('background-'):
            shutil.copytree(p,CAT/p.name,dirs_exist_ok=True)
    if not masked_visibility:(CAT/'material-visibility.json').unlink(missing_ok=True)
    if not clouds:(CAT/'clouds.json').unlink(missing_ok=True)
    if details and vehicle_fast:
        import vehicle_render
        folder=CAT/'vehicle';folder.mkdir(exist_ok=True)
        (folder/'svp_geometry.c').write_text(vehicle_render.backend((ROOT/'src/svp_geometry.c').read_text()))
    else:
        (CAT/'vehicle-render.json').unlink(missing_ok=True)
    assets=json.loads((CAT/'models.json').read_text())
    counts=[len(assets['models']['menu_model_%03d'%n]['vertices'])for n in assets['cars']]
    if details:
        meta=assets['scene_details'];assert max(meta['high_vertices']+counts)*3<=0xF480-0xF200
        assert max(meta['high_vertices'][0],counts[0])*3<=0xF800-0xF480
    else:assert max(counts)*3<=0xDF00-0xDD80 and counts[0]*3<=0xE000-0xDF00
    for p in catalog.DRIVE.iterdir():
        if p.is_file()and p.suffix.upper()not in ['.RPL','.BIN','.BNI','.LOG','.TIM','.OWO','.BAT']:
            dest=DRIVE/p.name
            if not dest.exists():shutil.copyfile(p,dest)
    base=(catalog.DRIVE/'T0C09.RPL').read_bytes()
    for t,track in enumerate(tracks):
        for c,car in enumerate(cars):
            name=f'T{t}C{c:02d}';rpl=bytearray(generated(base,[1]*20+[9]*20+[5]*20+[2]*20,car=car['id'],opponent=1))
            rpl[13:22]=track['name'].encode().ljust(9,b'\0');rpl[26:1828]=bytes(track['data'])
            path=DRIVE/(name+'.RPL');path.write_bytes(rpl)
            folder=CAT/name;folder.mkdir(exist_ok=True)
            signature=catalog.sha(bytes(rpl)+(ROOT/'tools/simulation_snapshot_gdb.py').read_bytes()+(ROOT/'generated/simulation/schema.json').read_bytes())
            stamp=folder/'signature'
            if stamp.exists()and stamp.read_text()==signature:continue
            env=dict(os.environ,STUNTS_ROOT=str(ROOT),STUNTS_SNAPSHOT=str(folder/'initial.json'),SDL_VIDEODRIVER='restunts-invalid-driver',SDL_AUDIODRIVER='restunts-invalid-driver')
            run(['gdb','-nx','--batch','-ex','set startup-with-shell off','-ex','set debuginfod enabled off','-ex','break update_gamestate','-ex','run','-ex','source tools/simulation_snapshot_gdb.py','--args',ROOT/'.cache/tooling/restunts-debug/repldump','--data-dir',DRIVE,path,'1'],folder/'snapshot.log',env=env,timeout=60)
            stamp.write_text(signature)
    catalog.OUT=CAT
    catalog.initialization(tracks,cars)
    if compact_h40_storage:
        from h40_stock_routes import prepare_initialization
        prepare_initialization(CAT, tracks)
    profiles=None
    if selectable:
        import opponent_profiles
        profiles=opponent_profiles.initialization(CAT, compact_routes=compact_h40_storage)
    # Copying the standard scene assets retains the complete existing catalog.
    scene=scene_overlay((CAT/'menu_scene.c').read_text())
    if details:
        import scene_details
        scene=scene_details.scene(scene)
        if vehicle_fast:
            import vehicle_render
            scene=vehicle_render.scene(scene)
    if cockpit:
        from cockpit_runtime import prepare as cockpit_assets
        cockpit_assets(CAT, compact_transition=compact_h40_storage)
        from cockpit_runtime_overlay import background as cockpit_background
        cockpit_background(CAT)
        scene=scene.replace('    simulation_pose(&live);','''    simulation_pose(&live);
#ifdef PLAY_COCKPIT
    cockpit_steer(live.wheels.steering);
#ifdef SVP_GEOMETRY
    CockpitInstruments instruments;
    simulation_cockpit_state(&instruments);
    cockpit_instruments(&instruments);
#endif
#endif''',1)
        scene='#ifdef PLAY_COCKPIT\n#include "cockpit.h"\n#endif\n'+scene
    else:
        (CAT/'cockpit-runtime.json').unlink(missing_ok=True)
    if cpu_fast:
        import cpu_render
        scene=cpu_render.scene(scene)
        path=CAT/'cockpit_geometry.c'
        path.write_text(cpu_render.geometry(path.read_text()))
        cpu_render.prepare(CAT)
    else:
        (CAT/'cpu-render.json').unlink(missing_ok=True)
    if aligned_background:
        import background_alignment
        background_alignment.prepare(CAT)
    else:
        (CAT/'background-alignment.json').unlink(missing_ok=True)
        (CAT/'aligned_reference_background.h').unlink(missing_ok=True)
    if clouds:
        import cloud_render
        scene=cloud_render.scene(scene)
        path=CAT/'vehicle/svp_geometry.c'
        path.write_text(cloud_render.backend(path.read_text()))
    (CAT/'menu_scene.c').write_text(scene)
    simulation=(CAT/'menu_simulation.c').read_text()
    body=simulation[simulation.index('void simulation_pose('):]
    body=body.replace('simulation_pose(', 'simulation_opponent_pose(',1).replace('state.playerstate','state.opponentstate').replace('simd_player','simd_opponent')
    simulation=simulation+'\n'+body
    if cockpit:
        simulation+='''
#ifdef PLAY_COCKPIT
#include "cockpit.h"
void simulation_cockpit_state(CockpitInstruments *s) {
    /* This entry point renders live driving. The simulation also uses a DOS
       playback initializer for deterministic input, independent of the UI. */
    s->timer_seconds_plus_one=state.game_inputmode && framespersec
        ? 1+(u16)(elapsed_time1+state.game_frame)/framespersec : 0;
    s->speed=state.playerstate.car_rev_speed;
    s->rpm=state.playerstate.car_currpm;
    s->gear=state.playerstate.car_current_gear;
    s->knob_x=state.playerstate.car_knob_x;
    s->knob_y=state.playerstate.car_knob_y;
    s->show_gearbox=state.playerstate.car_changing_gear || state.playerstate.car_gear_change_delay;
}
#endif
'''

    if smooth:
        import opponent_motion_overlay as motion
        simulation=motion.simulation(simulation)
    if details:simulation=scene_details.simulation(simulation)
    (CAT/'menu_simulation.c').write_text(simulation)
    reference=(CAT/'menu_scene_reference.c').read_text()
    reference=reference.replace('static SimulationPose reference_pose;','''static SimulationPose reference_pose, reference_opponent;
void simulation_opponent_pose(SimulationPose *p) {*p=reference_opponent;}
''',1)
    a=reference.index('    const unsigned char *car = state + 338;');b=reference.index('    return 0;',a)
    other=reference[a:b].replace('const unsigned char *car = state + 338;', 'car = state + 546;').replace('reference_pose','reference_opponent').replace('track_wheel_coords','opponent_physics_wheels')
    reference=reference[:b]+other+reference[b:]
    if smooth:
        reference=motion.reference(reference)
    if details:reference=scene_details.reference(reference)
    (CAT/'menu_scene_reference.c').write_text(reference)
    wheels=json.loads((CAT/'T0C09/initial.json').read_text())['values']['simd_opponent']['wheel_coords']
    with(CAT/'menu_reference_track.h').open('a')as f:
        f.write('\nstatic const Vec3 opponent_physics_wheels[4]='+json.dumps([[w[k]for k in ['x','y','z']]for w in wheels]).replace('[','{').replace(']','}')+';\n')
    # Make the selected play configuration visible without changing navigation.
    menu=(ROOT/'src/menu.c').read_text().replace('text(0,16,"LEFT/RIGHT: TRACK OR CAR",0);','text(0,16,"VS BERNIE / NSX  AI:10HZ",1);')
    if selectable:menu=opponent_profiles.menu((ROOT/'src/menu.c').read_text(),profiles)
    (CAT/'opponent_menu.c').write_text(menu)
    if render_fast and clouds and cloud_fast and cloud_motion:
        from render_recovery import prepare as accelerate
        accelerate(CAT)
    else:
        (CAT/'render-recovery.json').unlink(missing_ok=True)
    if renderer_experiment!='reference':
        from renderer_evolution import prepare as evolve
        evolve(CAT)
    else:
        (CAT/'renderer-evolution.json').unlink(missing_ok=True)
        (CAT/'renderer_reference_geometry.c').unlink(missing_ok=True)
    from cpu_work import prepare as prepare_cpu_work
    prepare_cpu_work(CAT,cpu_work_mode if cpu_fast and renderer_experiment=='full' else 'reference')
    from vector_contact import prepare as prepare_vector_contact
    prepare_vector_contact(CAT,vector_contact_mode if cpu_fast and renderer_experiment=='full' and cpu_work_mode=='all' else 'reference')
    from query_scene import prepare as prepare_query_scene
    prepare_query_scene(CAT,query_scene_mode if cpu_fast and renderer_experiment=='full' and cpu_work_mode=='all' and vector_contact_mode=='all' else 'reference')
    from physics_fallback import prepare as prepare_physics_fallback
    prepare_physics_fallback(CAT,physics_fallback_mode if cockpit and cpu_fast and renderer_experiment=='full' and cpu_work_mode=='all' and vector_contact_mode=='all' and query_scene_mode=='all' else 'reference')

    if horizon:
        if not(cockpit and aligned_background and renderer_experiment=='full'):
            raise RuntimeError('Native horizons require the selected full cockpit renderer')
        from horizon_runtime import prepare as prepare_horizon
        prepare_horizon(CAT)
    else:
        (CAT/'horizon-runtime.json').unlink(missing_ok=True)


def _main():
    apply()
    parser=argparse.ArgumentParser()
    parser.add_argument('--prepare-only',action='store_true')
    parser.add_argument('--h40-replay-layout',action='store_true')
    parser.add_argument('--expanded-background-reference',action='store_true',help='Qualification control: preceding expanded panorama format')
    parser.add_argument('--cpu-work',choices=['reference','rotation','scene','physics','compile','previous','all'],default='all')
    parser.add_argument('--output',type=Path,default=OUT)
    parser.add_argument('--collision-search-reference',action='store_true')
    parser.add_argument('--scene-cpu-reference',action='store_true')
    parser.add_argument('--no-completion-service',action='store_true')
    parser.add_argument('--no-scene-cpu-lto',action='store_true')
    parser.add_argument('--no-opponent-smoothing',action='store_true')
    parser.add_argument('--fixed-opponent-reference',action='store_true')
    parser.add_argument('--collision-recovery-reference',action='store_true')
    parser.add_argument('--no-cockpit-reference',action='store_true',help='Qualification control: preceding playable display')
    parser.add_argument('--scene-detail-reference',action='store_true',help='Qualification control: preceding compact vehicles and absent roadside signs')
    parser.add_argument('--vehicle-render-reference',action='store_true',help='Qualification control: preceding full-detail vehicle renderer')
    parser.add_argument('--cpu-render-reference',action='store_true',help='Qualification control: preceding CPU scene and fallback rendering')
    parser.add_argument('--material-visibility-reference',action='store_true',help='Qualification control: preceding zero-mask polygon conversion')
    parser.add_argument('--background-alignment-reference',action='store_true',help='Qualification control: preceding panorama heading anchor')
    parser.add_argument('--cloud-quality',choices=['original','balanced','fast'],default='fast',help='Cloud silhouette quality; original retains all source draw vertices')
    parser.add_argument('--cloud-performance-reference',action='store_true',help='Qualification control: original cloud meshes and CPU placement')
    parser.add_argument('--cloud-motion-reference',action='store_true',help='Qualification control: preceding cloud travel without panorama scaling')
    parser.add_argument('--renderer-experiment',choices=['reference','packing','quads','world-quads','near-quads','visibility','visibility-full','near','full'],default='full')
    parser.add_argument('--vector-contact',choices=['reference','axes','wheels','math','all'],default='all',help='Exact matrix-vector and shared collision math selection')
    parser.add_argument('--query-scene',choices=['reference','queries','scene','camera','all'],default='all',help='Exact track-query and scene preparation selection')
    parser.add_argument('--physics-fallback',choices=['reference','physics','fallback','all'],default='all',help='Exact shared polar math and CPU wheel fallback selection')
    parser.add_argument('--render-recovery-reference',action='store_true',help='Qualification control: preceding descriptor/report handling and SVP matrix evaluator')
    parser.add_argument('--cloud-reference',action='store_true',help='Qualification control: preceding cloud-free playable renderer')
    parser.add_argument("--background-row-reference", action="store_true",
                        help="Qualification control: retain the original fourteen-row background patches")
    parser.add_argument("--initial-pointer-reference", action="store_true",
                        help="Qualification control: original full initialization pointer matrix")
    parser.add_argument("--perimeter-fence-reference", action="store_true", help="Qualification control: preceding scene without perimeter fences")
    args=parser.parse_args()
    os.environ["PERIMETER_FENCE_REFERENCE"] = "1" if args.perimeter_fence_reference else "0"
    output=args.output.resolve()
    smooth=not(args.no_opponent_smoothing or args.scene_cpu_reference)
    selectable=not(args.fixed_opponent_reference or args.scene_cpu_reference or args.no_opponent_smoothing)
    prepare(smooth=smooth,selectable=selectable,cockpit=not args.no_cockpit_reference,details=not args.scene_detail_reference,vehicle_fast=not args.vehicle_render_reference,cpu_fast=not(args.cpu_render_reference or args.scene_cpu_reference),masked_visibility=not args.material_visibility_reference,aligned_background=not args.background_alignment_reference,clouds=not args.cloud_reference,cloud_fast=not args.cloud_performance_reference,cloud_quality=args.cloud_quality,cloud_motion=not args.cloud_motion_reference,render_fast=not args.render_recovery_reference,renderer_experiment=args.renderer_experiment,cpu_work_mode=args.cpu_work,vector_contact_mode=args.vector_contact,query_scene_mode=args.query_scene,physics_fallback_mode=args.physics_fallback,horizon=not(args.expanded_background_reference or args.no_cockpit_reference or args.background_alignment_reference or args.renderer_experiment!='full' or args.scene_cpu_reference or args.no_opponent_smoothing or args.fixed_opponent_reference or args.cloud_reference or args.cloud_motion_reference or args.cloud_performance_reference or args.render_recovery_reference or args.vehicle_render_reference or args.cpu_render_reference or args.material_visibility_reference or args.scene_detail_reference))
    if args.prepare_only:return
    run(['python3','tools/build_scene.py','--scene','track'])
    # build_live already supplies Z80 sound, detailed roads, original upload
    # gating and actor-local 10 Hz. Only the menu object needs substituting.
    import build_live
    # Pass a copied source via its compiler runner; no root source is edited.
    old_run=build_live.subprocess.run
    def compile_menu(command,**kwargs):
        return old_run([str(CAT/'opponent_menu.c')if str(x)==str(ROOT/'src/menu.c')else x for x in command],**kwargs)
    build_live.subprocess.run=compile_menu
    import sys
    sys.argv=['build_live.py','--play','--rate','20','--road-detail','near','--road-stipple','--menu-catalog',str(CAT),'--output',str(output)]
    if args.h40_replay_layout:sys.argv.append('--h40-replay-layout')
    if args.collision_search_reference:sys.argv.append('--collision-search-reference')
    if args.scene_cpu_reference:sys.argv.append('--scene-cpu-reference')
    if args.no_completion_service:sys.argv.append('--no-completion-service')
    if args.no_scene_cpu_lto:sys.argv.append('--no-scene-cpu-lto')
    if args.collision_recovery_reference:sys.argv.append('--collision-recovery-reference')
    if args.background_row_reference:sys.argv.append("--background-row-reference")
    if args.initial_pointer_reference:sys.argv.append("--initial-pointer-reference")
    if args.perimeter_fence_reference:sys.argv.append("--perimeter-fence-reference")
    try:build_live.main()
    finally:build_live.subprocess.run=old_run
    report=json.loads((output/'build-play.json').read_text());report.update(play_opponent='menu selection'if selectable else'Squealin Bernie',opponent_car='ANSX',opponent_visible=True,preview=True,
        opponent_motion='half-step-position'if smooth else'stepped',
        opponent_selection=selectable,opponent_count=6 if selectable else 1,
        opponent_names=[p['name']for p in json.loads((GENERATED/'opponent-profiles/profiles.json').read_text())]if selectable else['Squealin Bernie'])
    if not args.scene_detail_reference:report['scene_details']=json.loads((CAT/'scene-details.json').read_text())
    report['vehicle_render_optimized']=not(args.vehicle_render_reference or args.scene_detail_reference or args.no_cockpit_reference)
    report['cpu_render_optimized']=(CAT/'cpu-render.json').is_file()
    if (CAT/'material-visibility.json').is_file():report['material_visibility']=json.loads((CAT/'material-visibility.json').read_text())
    if (CAT/'background-alignment.json').is_file():report['background_alignment']=json.loads((CAT/'background-alignment.json').read_text())
    if (CAT/'clouds.json').is_file():report['clouds']=json.loads((CAT/'clouds.json').read_text())
    (output/'build-play.json').write_text(json.dumps(report,indent=2)+'\n')


def main():
    with catalog_lock():_main()

if __name__=='__main__':main()
