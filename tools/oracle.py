#!/usr/bin/env python3
"""Compare every serialized tick from original 8086 assembly with native C.

All game execution uses private drives. Original assets and upstream fixtures
are read-only inputs. A failed comparison records its first differing byte.
"""
from pathlib import Path
from collections import Counter
import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'third_party/restunts-bb11'
STATE_BYTES = 1120
CARS = ('ANSX', 'AUDI', 'COUN', 'FGTO', 'JAGU', 'LANC', 'LM02', 'P962', 'PC04', 'PMIN', 'VETT')

def sha(data):
    return hashlib.sha256(data).hexdigest()

def replay_info(data):
    rate, count = struct.unpack_from('<HH', data, 22)
    if rate not in (10, 20) or len(data) != 1828 + count:
        raise ValueError('Expected a complete Stunts 1.1 replay')
    return {'car': data[:4].decode('ascii'), 'opponent': data[6], 'transmission': data[5],
            'rate': rate, 'ticks': count, 'track': data[13:22].split(b'\0')[0].decode('ascii', 'replace')}

def generated(base, controls, *, car=None, manual=False, opponent=0, water=False):
    data = bytearray(base[:1828])
    if car:
        data[:4] = car.encode()
    data[5] = 0 if manual else 1
    data[6] = opponent
    if opponent:
        data[7:11] = b'ANSX'
        data[11:13] = b'\0\1'
    if water:
        # Leave start/route geometry valid, but make the rest of the terrain water.
        data[26 + 901:26 + 1801] = bytes([1]) * 900
    struct.pack_into('<HH', data, 22, 20, len(controls))
    return bytes(data) + bytes(controls)

def fixtures():
    with zipfile.ZipFile(ROOT / 'DOS/STUNTS11.zip') as archive:
        base = archive.read('DEFAULT.RPL')
    cases = [('DEFAULT', base, 'Supplied DEFAULT.RPL, unchanged')]
    cases += [('PEDALS', generated(base, [1]*180 + [2]*80 + [9]*80 + [5]*80 + [0]*80),
               'Accelerate, brake, left, right and coast on the supplied replay track'),
              ('MANUAL', generated(base, [1]*80 + [17] + [1]*70 + [17] + [1]*70 + [33] + [2]*80,
                                   car='PC04', manual=True), 'Explicit manual up/down shifts'),
              ('OPPONENT', generated(base, [1]*900, opponent=1), 'Squealin Bernie in ANSX; player PMIN'),
              ('CONTACT', generated(base, [9]*12+[1]*288, car='LM02', opponent=1),
               'LM02 steers left for 12 ticks then accelerates; observed car-to-car response with Bernie/ANSX'),
              ('WATER', generated(base, [1]*600, water=True), 'Water-terrain counterfactual on the supplied track')]
    with zipfile.ZipFile(SOURCE / 'tools/scripts/rpls_golden/replays.zip') as archive:
        for name in ('0000.rpl', '0722.rpl', '1904.rpl'):
            cases.append(('R'+name[:4], archive.read(name), 'Pinned upstream golden replay '+name))
        # A shortest complete original-car replay per car keeps the baseline compact.
        best = {}
        for name in archive.namelist():
            data = archive.read(name)
            try:
                info = replay_info(data)
            except (ValueError, struct.error, UnicodeDecodeError):
                continue
            if info['car'] not in CARS or info['ticks'] < 100 or info['rate'] != 20:
                continue
            if info['car'] not in best or len(data) < len(best[info['car']][1]):
                best[info['car']] = (name, data)
        for car in CARS:
            name, data = best[car]
            cases.append(('C'+car, data, 'Shortest >=100-tick original-car corpus replay: '+name))
    return cases

def dump_states(data, ticks):
    if len(data) != 2 + ticks * STATE_BYTES or struct.unpack_from('<H', data)[0] != ticks:
        raise ValueError('Missing/truncated/mis-sized state dump')
    return [data[2+i*STATE_BYTES:2+(i+1)*STATE_BYTES] for i in range(ticks)]

def first_difference(original, ported):
    if len(original)!=len(ported):
        return {'length_original':len(original),'length_native':len(ported)}
    mismatch=next((i for i,(a,b) in enumerate(zip(original,ported)) if a!=b),None)
    if mismatch is None:return None
    return {'tick':(mismatch-2)//STATE_BYTES+1,'offset':(mismatch-2)%STATE_BYTES,
            'original':original[mismatch],'native':ported[mismatch]}

def observe(states, layout):
    player = layout['playerstate']
    u16 = lambda s, n: struct.unpack_from('<H', s, layout[n])[0]
    s16 = lambda s, n: struct.unpack_from('<h', s, player + layout[n])[0]
    result = {'gears': set(), 'surface_types': set(), 'end_events': set(),
              'braking_ticks': 0, 'accelerating_ticks': 0, 'steering_ticks': 0,
              'airborne_ticks': 0, 'collision_latch_ticks': 0, 'max_jump_count': 0,
              'max_speed_raw': 0, 'pitch_range': [32767, -32768]}
    for tick, state in enumerate(states, 1):
        assert u16(state, 'game_frame') == tick
        result['gears'].add(state[player + layout['car_current_gear']])
        result['end_events'].add(state[layout['game_end_event']])
        result['surface_types'].update(state[player + layout['car_surfaceWhl']:player + layout['car_surfaceWhl']+4])
        for key, field in [('braking_ticks', 'car_is_braking'), ('accelerating_ticks', 'car_is_accelerating'),
                           ('collision_latch_ticks', 'car_collision_latch')]:
            result[key] += bool(state[player + layout[field]])
        result['steering_ticks'] += s16(state, 'car_steeringAngle') != 0
        result['airborne_ticks'] += state[player + layout['car_sumSurfAllWheels']] == 0
        result['max_jump_count'] = max(result['max_jump_count'], u16(state, 'game_jumpCount'))
        speed = struct.unpack_from('<H', state, player + layout['car_actual_speed'])[0]
        result['max_speed_raw'] = max(result['max_speed_raw'], speed)
        pitch = struct.unpack_from('<h', state, player + layout['car_rotate'])[0]
        result['pitch_range'] = [min(result['pitch_range'][0], pitch), max(result['pitch_range'][1], pitch)]
    return {k: sorted(v) if isinstance(v, set) else v for k, v in result.items()}

def track_coverage(states, replay, layout):
    text=(SOURCE/'src/restunts/c/headless/headless_trackdata.c').read_text()
    table=text.split('struct TRACKOBJECT trkObjectList[215] = {',1)[1].split('};',1)[0]
    models=[int(row.split(',')[-2].strip(),0) for row in re.findall(r'\{([^{}]+)\}',table)]
    assert len(models)==215
    track,terrain=replay[26:926],replay[927:1827]
    visited=Counter();terrains=Counter()
    for state in states:
        x,y,z=struct.unpack_from('<iii',state,layout['playerstate'])
        column,row=x>>16,z>>16
        if not (0<=column<30 and 0<=row<30):continue
        tile=track[row*30+column]
        terrains[terrain[(29-row)*30+column]]+=1
        if tile==253 and row<29 and column>0:tile=track[(row+1)*30+column-1]
        elif tile==254 and row<29:tile=track[(row+1)*30+column]
        elif tile==255 and column>0:tile=track[row*30+column-1]
        if tile<len(models):visited[models[tile]]+=1
    return {'raw_track_models_at_car_center':dict(sorted(visited.items())),
            'terrain_at_car_center':dict(sorted(terrains.items())),
            'scope':'Track-center occupancy, with continuation tiles resolved; not proof of exact contact/loop traversal or hill substitution'}

def run_dos(directory, config, label):
    config.write_text(f'''[sdl]\noutput=surface\n[dosbox]\nmachine=svga_s3\nmemsize=16\nquit warning=false\n[cpu]\ncore=normal\ncycles=fixed 50000\n[mixer]\nnosound=true\n[autoexec]\nmount c "{directory}"\nc:\nRUN.BAT\n''')
    env = dict(os.environ, SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy',
               XDG_CONFIG_HOME=str(directory.parent/'config'), XDG_DATA_HOME=str(directory.parent/'data'))
    env.pop('DISPLAY', None)
    env.pop('WAYLAND_DISPLAY', None)
    with (directory.parent / (label+'.log')).open('w') as log:
        subprocess.run(['dosbox-x', '-defaultconf', '-conf', str(config), '-defaultdir', str(directory.parent),
                        '-fastlaunch', '-nomenu', '-nopromptfolder'], cwd=directory, env=env,
                       stdout=log, stderr=subprocess.STDOUT, check=True, timeout=180)
    if (directory/'STATUS.TXT').read_text().strip() != 'PASS':
        raise RuntimeError('DOS original dumper failed; inspect private drive logs')

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--runs', type=int, default=2)
    args = parser.parse_args()
    if args.runs < 2:
        parser.error('At least two fresh DOS runs establish repeatability')
    native = ROOT/'.cache/tooling/restunts-native/repldump'
    layout = json.loads(subprocess.check_output([str(ROOT/'build/oracle-layout')], text=True))
    assert layout['state_bytes'] == STATE_BYTES
    cases = fixtures()
    archive = ROOT/'DOS/STUNTS11.zip'
    archive_hash = sha(archive.read_bytes())
    records = []
    for run in range(args.runs):
        run_dir = ROOT/f'work/oracle/run-{run+1}'
        if run_dir.exists():
            shutil.rmtree(run_dir)
        drive = run_dir/'drive'
        drive.mkdir(parents=True)
        with zipfile.ZipFile(archive) as z:
            for name in z.namelist():
                if not name.endswith('/'):
                    (drive/Path(name).name.upper()).write_bytes(z.read(name))
        shutil.copyfile(SOURCE/'stunts/repldumo.exe', drive/'REPLDUMO.EXE')
        batch = ['@echo off']
        for name, data, description in cases:
            (drive/(name+'.RPL')).write_bytes(data)
            batch += [f'REPLDUMO {name}.RPL 1 > {name}.LOG', 'if errorlevel 1 goto failed']
        batch += ['echo PASS > STATUS.TXT', 'goto done', ':failed', 'echo FAIL > STATUS.TXT', ':done', 'exit']
        (drive/'RUN.BAT').write_bytes(('\r\n'.join(batch)+'\r\n').encode())
        run_dos(drive, run_dir/'dosbox.conf', 'dosbox')
        for index, (name, data, description) in enumerate(cases):
            info = replay_info(data)
            env = dict(os.environ, SDL_VIDEODRIVER='restunts-invalid-driver', SDL_AUDIODRIVER='restunts-invalid-driver')
            with (run_dir/(name+'-native.log')).open('w') as log:
                subprocess.run([str(native), '--data-dir', str(drive), str(drive/(name+'.RPL')), '1'],
                               cwd=drive, env=env, check=True, stdout=log, stderr=subprocess.STDOUT, timeout=30)
            original = (drive/(name+'.BIN')).read_bytes()
            ported = (drive/(name+'.BNI')).read_bytes()
            residue=run_dir/(name+'-residue.bin')
            with (run_dir/(name+'-residue.log')).open('w') as log:
                subprocess.run([str(native.with_name('repldump-residue')), '--data-dir',str(drive),
                                str(drive/(name+'.RPL')),'1'],cwd=drive,
                               env=dict(env,STUNTS_ORACLE_RESIDUE=str(residue)),check=True,
                               stdout=log,stderr=subprocess.STDOUT,timeout=30)
            assert (drive/(name+'.BNI')).read_bytes()==ported, 'Residue observer changed serialized state'
            extra=residue.read_bytes()
            assert len(extra)==info['ticks']*34
            assert all(struct.unpack_from('<H',extra,i*34)[0]==i+1 for i in range(info['ticks']))
            states = dump_states(original, info['ticks'])
            dump_states(ported, info['ticks'])
            record = {'name': name, 'description': description, **info, 'replay_sha256': sha(data),
                      'original_sha256': sha(original), 'native_sha256': sha(ported),
                      'native_residue_sha256': sha(extra), 'residue_record_bytes':34,
                      'native_car_contact_response_calls':struct.unpack_from('<H',extra,len(extra)-2)[0],
                      'exact': original == ported,
                      'first_difference':first_difference(original,ported),
                      'observed': observe(states, layout), 'track_coverage':track_coverage(states,data,layout)}
            if run == 0:
                records.append(record)
                (run_dir/(name+'-tick-hashes.json')).write_text(json.dumps([sha(s) for s in states])+'\n')
            else:
                assert record == records[index], 'Fresh run differed'
        print(f'Completed fresh original/native run {run+1}: {len(cases)} scenarios', flush=True)
    assert sha(archive.read_bytes()) == archive_hash
    report = {'passed': all(r['exact'] for r in records), 'fresh_runs': args.runs,
              'archive_sha256': archive_hash,
              'original_executable_sha256': sha((SOURCE/'stunts/repldumo.exe').read_bytes()),
              'native_executable_sha256': sha(native.read_bytes()),
              'residue_executable_sha256':sha(native.with_name('repldump-residue').read_bytes()),
              'dosbox_executable_sha256':sha(Path(shutil.which('dosbox-x')).read_bytes()),
              'watcom_pin':(SOURCE/'tools/scripts/open-watcom.conf').read_text().strip(),
              'layout': layout, 'unique_ticks': sum(r['ticks'] for r in records),
              'state_bytes_compared_per_run': sum(r['ticks'] for r in records)*STATE_BYTES,
              'scenarios': records,
              'scope': 'Recovered original 8086 assembly under DOSBox-X vs portable C; headless replay state, not full interactive rendering or UI/replay-reset behavior'}
    (ROOT/'docs/research/oracle-results.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ('scenarios','layout')}, indent=2))
    if not report['passed']:
        raise SystemExit('Native/original first differences recorded in oracle-results.json')

if __name__ == '__main__':
    main()
