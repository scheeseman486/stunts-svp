#!/usr/bin/env python3
"""Recover all six original AI profiles and their typed initialization deltas."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from project_paths import ROOT,GENERATED
from build_resources import apply
from inspect_assets import resources
from oracle import generated
OUT=GENERATED/'opponent-profiles'
DRIVE=ROOT/'work/opponent-play/drive'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def inventory():
    dest=OUT/'resources';dest.mkdir(parents=True,exist_ok=True);profiles=[]
    for i in range(1,7):
        source=DRIVE/f'OPP{i}.PRE';p=dest/f'OPP{i}.RES'
        subprocess.run([str(ROOT/'third_party/stunpack/src/stunpack'),'-q',str(source),str(p)],check=True)
        data=dict(resources(p.read_bytes()))
        description=data['edes'].split(b'\0')[0].decode('ascii')
        name=' '.join(description.split(']]',1)[0].split(']'))
        profiles.append(dict(id=i,name=name,initials=data['enam'].split(b'\0')[0].decode(),speeds=list(data['sped']),route_costs=list(data['path']),description=description,source_sha256=sha(source)))
    (OUT/'profiles.json').write_text(json.dumps(profiles,indent=2)+'\n');return profiles

def snapshot(opponent,track,car):
    if opponent==1:return ROOT/f'generated/opponent-play/catalog/T{track}C{car:02d}/initial.json'
    name=f'O{opponent}T{track}C{car:02d}';folder=OUT/'catalog'/name;folder.mkdir(parents=True,exist_ok=True)
    base=(DRIVE/f'T{track}C{car:02d}.RPL').read_bytes();rpl=bytearray(base);rpl[6]=opponent
    path=DRIVE/(name+'.RPL');path.write_bytes(rpl)
    dependencies=['tools/simulation_snapshot_gdb.py','generated/simulation/schema.json','.cache/tooling/restunts-debug/repldump']
    signature=hashlib.sha256(bytes(rpl)+b''.join((ROOT/n).read_bytes()for n in dependencies)+(DRIVE/f'OPP{opponent}.PRE').read_bytes()).hexdigest()
    stamp=folder/'signature';dest=folder/'initial.json'
    if dest.exists()and stamp.exists()and stamp.read_text()==signature:return dest
    env=dict(os.environ,STUNTS_ROOT=str(ROOT),STUNTS_SNAPSHOT=str(dest),SDL_VIDEODRIVER='restunts-invalid-driver',SDL_AUDIODRIVER='restunts-invalid-driver')
    command=['gdb','-nx','--batch','-ex','set startup-with-shell off','-ex','set debuginfod enabled off','-ex','break update_gamestate','-ex','run','-ex','source tools/simulation_snapshot_gdb.py','--args',ROOT/'.cache/tooling/restunts-debug/repldump','--data-dir',DRIVE,path,'1']
    with(folder/'snapshot.log').open('w')as log:subprocess.run(list(map(str,command)),cwd=ROOT,env=env,stdout=log,stderr=log,check=True,timeout=60)
    stamp.write_text(signature);return dest

def normalized(snap):
    schema=json.loads((ROOT/'generated/simulation/schema.json').read_text())
    def pointer(value):
        if not value:return None
        for name,r in snap['resources'].items():
            offset=value-r['address'];item=r['host_item_bytes']
            if 0<=offset<len(r['values'])*item and offset%item==0:return[name,offset//item]
        raise ValueError(value)
    def value(v,s):
        if s['kind']=='pointer':return pointer(v)
        if s['kind']=='array':return[value(x,s['item'])for x in v]
        if s['kind']=='struct':return{k:value(v[k],child)for k,child in s['fields'].items()}
        return v
    return dict(values={n:value(0 if n in ('gameresptr','cvxptr','replay_input_buffer')else snap['values'][n],s['schema'])for n,s in schema.items()},resources={n:value(r['values'],dict(kind='array',item=r['item']))for n,r in snap['resources'].items()if n!='replay_input_buffer'})

def main():
    apply();p=argparse.ArgumentParser();p.add_argument('--sample',action='store_true');a=p.parse_args()
    profiles=inventory()
    for t in ([0]if a.sample else range(7)):
        for c in ([9]if a.sample else range(11)):
            base=normalized(json.loads(snapshot(1,t,c).read_text()))
            for profile in profiles[1:]:
                path=snapshot(profile['id'],t,c);other=normalized(json.loads(path.read_text()))
                diff={section:[n for n,v in base[section].items()if other[section][n]!=v]for section in base}
                print(t,c,profile['id'],diff,flush=True)


def initialization(cat, compact_routes=False):
    """Apply only differences proven by all original native initializations."""
    profiles=inventory();rows=[];routes={};records=[];sources={};paths=[]
    for t in range(7):
        row=[];path_row=[]
        for profile in profiles:
            op=profile['id'];reference=None
            for c in range(11):
                bp=snapshot(1,t,c);p=snapshot(op,t,c)
                b=normalized(json.loads(bp.read_text()));other=normalized(json.loads(p.read_text()))
                assert other['values']['gameconfig']['game_opponenttype']==op
                assert other['values']['oppnentSped']==profile['speeds']
                # Restore the full permitted delta, then compare every other
                # typed global and every live resource with the original base.
                restored=json.loads(json.dumps(other))
                restored['values']['gameconfig']['game_opponenttype']=1
                restored['values']['oppnentSped']=b['values']['oppnentSped']
                restored['values']['state']['game_opponent_target_speed']=b['values']['state']['game_opponent_target_speed']
                for n in ['opponent_route_track_indices','replay_header_buffer']:
                    restored['resources'][n]=b['resources'][n]
                assert restored==b,(op,t,c,'unqualified initialization difference')
                assert other['values']['opponent_route_track_indices']==['opponent_route_track_indices',0]
                # The unused replay-header resource has no live typed alias;
                # gameconfig itself is restored/updated as its own typed value.
                assert not any('replay_header_buffer'in str(v)for v in other['values'].values())
                candidate=(other['values']['state']['game_opponent_target_speed'],other['resources']['opponent_route_track_indices'])
                if reference is None:reference=candidate
                else:assert candidate==reference,('Profile depends on player car',op,t,c)
                sources[str(p.relative_to(ROOT))]=sha(p)
                records.append(dict(track=t,car=c,opponent=op,original_snapshot_sha256=sha(p)))
            speed,route=reference
            path_row.append(route)
            base_route=normalized(json.loads(snapshot(1,t,0).read_text()))['resources']['opponent_route_track_indices']
            index=None
            if route!=base_route:
                key=tuple(route)
                if key not in routes:routes[key]=len(routes)
                index=routes[key]
            row.append((speed,index))
        rows.append(row)
        paths.append(path_row)
    lines=['/* Generated original AI deltas; no simulation or rendering changes. */',
           'extern u16 menu_opponent_index;',
           'static const legacy_u8 opponent_speeds[6][16]='+json.dumps([p['speeds']for p in profiles]).replace('[','{').replace(']','}')+';']
    if compact_routes:
        from h40_stock_route_data import emit_opponent_guides
        emit_opponent_guides(cat, paths, len(rows))
        targets = [[speed for speed, _ in row] for row in rows]
        lines.append('static const legacy_s8 opponent_initial[7][6]='+json.dumps(targets).replace('[','{').replace(']','}')+';')
    else:
        for route,i in routes.items():lines.append('static const legacy_s8 opponent_route_'+str(i)+'[900]={'+','.join(map(str,route))+'};')
        lines+=['typedef struct { legacy_s8 target; const legacy_s8 *route; } OpponentInitial;',
                'static const OpponentInitial opponent_initial[7][6]={']
        for row in rows:lines.append('{'+','.join('{'+str(speed)+','+('0'if i is None else'opponent_route_'+str(i))+'}'for speed,i in row)+'},')
        lines.append('};')
    lines += ['static void opponent_initial_apply(void) {',
              'u16 i=menu_opponent_index<6?menu_opponent_index:0;',
              'gameconfig.game_opponenttype=i+1;',
              '_memcpy(&oppnentSped,(void*)opponent_speeds[i],sizeof(oppnentSped));']
    if compact_routes:
        lines.append('state.game_opponent_target_speed=opponent_initial[menu_track_index][i];')
    else:
        lines += ['const OpponentInitial *p=&opponent_initial[menu_track_index][i];',
                  'state.game_opponent_target_speed=p->target;',
                  'if(p->route)opponent_route_track_indices=(legacy_s8*)p->route;']
    lines.append('}')
    initial=cat/'menu_initial.h';text=initial.read_text();assert text.endswith('}\n')
    text=text[:-2]+'opponent_initial_apply();\n}\n'+'\n'.join(lines)+'\n'
    text=text.replace('void simulation_initialize(void)', 'static void opponent_initial_apply(void);\nvoid simulation_initialize(void)',1)
    initial.write_text(text)
    report=dict(passed=True,profiles=profiles,initializations=len(records),route_arrays=len(routes),records=records,
        snapshot_sha256=sources,source_sha256={'tools/opponent_profiles.py':sha(ROOT/'tools/opponent_profiles.py')},
        scope='All 7 tracks x 11 player cars x 6 original opponents. After restoring exactly identity, speed table, initial target speed and route, every typed global and live resource matches the Bernie initialization. Profile deltas are independent of player-car choice; the opponent remains NSX. No AI algorithm or timestep change.')
    report_path = cat/'opponent-profile-initialization-validation.json' if compact_routes else ROOT/'docs/implementation/opponent-profile-initialization-validation.json'
    report_path.write_text(json.dumps(report,indent=2)+'\n')
    return profiles


def menu(text,profiles):
    text = '#define MENU_HAS_OPPONENT 1\n' + text
    names=json.dumps([p['name']for p in profiles]).replace('[','{').replace(']','}')
    text=text.replace('static void address(', 'u16 menu_opponent_index;\nstatic const char *const opponent_names[6]='+names+';\nstatic void address(',1)
    begin=text.index('    text(0,16,');end=text.index('    MARK(61);',begin)
    text=text[:begin]+'''    text(0,16,"                                ",0);
    text(0,16,"VS:",menu_column == 2 ? 2 : 0);
    text(4,16,opponent_names[menu_opponent_index],1);
    text(0,17,"L/R:TRACK/CAR  B:OPPONENT",0);
    text(0,18,"UP/DN:SELECT  A/START:DRIVE",1);
    text(0,19,"C:EDITOR  START:RACE MENU",0);
    text(0,20,"RIVAL:NSX  UP/DOWN:GEARS",0);
'''+text[end:]
    selection='menu_track_selection'if 'menu_tracks.inc'in text else'menu_track_index'
    track_count='menu_track_count()'if selection=='menu_track_selection'else'MENU_TRACK_COUNT'
    needle='        u16 *selection = menu_column ? &menu_car_index : &'+selection+';'
    assert text.count(needle)==1
    text=text.replace(needle,'''        if (pressed & PAD_B) { menu_column = 2; changed = 1; }
        u16 *selection = menu_column == 2 ? &menu_opponent_index :
                         menu_column ? &menu_car_index : &SELECTION;'''.replace('SELECTION',selection))
    text=text.replace('u16 count = menu_column ? MENU_CAR_COUNT : '+track_count+';',
                      'u16 count = menu_column == 2 ? 6 : menu_column ? MENU_CAR_COUNT : '+track_count+';')
    # Publish menu-only selection metadata; racing metadata keeps its existing
    # meaning. No extra per-frame observer writes or runtime lookups.
    text=text.replace('    MARK(61);','    META[2] = menu_opponent_index+1;\n    MARK(61);')
    text=text.replace('static void menu_extra_update(void) {}','''static void menu_extra_update(void) {
    text(0,16,"                                ",0);
    text(0,16,"VS:",menu_column==2?2:0);
    text(4,16,opponent_names[menu_opponent_index],1);META[2]=menu_opponent_index+1;
}''')
    text=text.replace('    MARK(60);','    META[2] = menu_opponent_index+1;\n    MARK(60);')
    text=text.replace('            MARK(62);','            META[2] = menu_opponent_index+1;\n            MARK(62);')
    return text

if __name__=='__main__':main()
