#!/usr/bin/env python3
"""Read tick-zero state at function entry without adding guest instructions."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
from dos_session import DEFAULT_DEBUGGER, DebugSession

ROOT=Path(__file__).resolve().parents[1]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--debugger',type=Path,
                        default=DEFAULT_DEBUGGER,
                        help="DOSBox-X debugger executable (default: DOSBOX_X_DEBUG or dosbox-x-debug on PATH)")
    args=parser.parse_args()
    directory=ROOT/'work/oracle/initial';directory.mkdir(exist_ok=True)
    drive=directory/'drive'
    if drive.exists():shutil.rmtree(drive)
    shutil.copytree(ROOT/'work/oracle/run-1/drive',drive,
                    ignore=shutil.ignore_patterns('*.BIN','*.BNI','*.LOG','STATUS.TXT'))
    source=ROOT/'third_party/restunts-bb11/src/restunts/repldump/repldumo.map'
    maptext=source.read_text()
    def address(symbol):
        match=re.search(r'^([0-9a-f]+):([0-9a-f]+)\s+'+symbol+r'$',maptext,re.M|re.I)
        if not match:raise ValueError('Missing original symbol '+symbol)
        return int(match[1],16),int(match[2],16)
    originals=[]
    captures=[]
    for number in range(2):
        run=directory/f'dos-{number+1}';run.mkdir(exist_ok=True)
        with DebugSession(args.debugger,run,drive,cycles=50000) as debugger:
            debugger.command('RUN');debugger.wait_stopped(timeout=60)
            entry=debugger.registers()
            load=entry['ES']+16
            seg,offset=address('update_gamestate')
            debugger.command(f'BP {load+seg:04X}:{offset:04X}')
            debugger.command('RUN');debugger.wait_stopped(timeout=60)
            registers=debugger.registers()
            assert (registers['CS'],registers['EIP'])==(load+seg,offset)
            seg,offset=address('state')
            data=b''
            # This debugger's text response is bounded, so keep requests small.
            for start in range(0,1120,64):
                size=min(64,1120-start)
                output=debugger.command(f'MEMREAD {load+seg:04X}:{offset+start:04X} {size:X}')
                block=bytes.fromhex(re.search(r'HEX=([0-9A-F]+)',output)[1])
                assert len(block)==size
                data+=block
            (run/'initial.bin').write_bytes(data)
            originals.append(data)
            captures.append({'entry':entry,'load_segment':load,'break_registers':registers,
                             'state_address':[load+seg,offset]})
        assert not debugger.forced_shutdown
    native=directory/'native-initial.bin'
    env=dict(os.environ,SDL_VIDEODRIVER='restunts-invalid-driver',SDL_AUDIODRIVER='restunts-invalid-driver')
    with (directory/'gdb.log').open('w') as log:
        subprocess.run(['gdb','--batch','-ex','break update_gamestate','-ex','run','-ex',
                        f'dump binary memory {native} (char*)&state (char*)&state+1120',
                        '--args',str(ROOT/'.cache/tooling/restunts-native/repldump'),'--data-dir',str(drive),
                        str(drive/'DEFAULT.RPL'),'1'],cwd=ROOT,env=env,check=True,
                       stdout=log,stderr=subprocess.STDOUT,timeout=60)
    data=native.read_bytes()
    assert originals[0]==originals[1]==data
    layout=json.loads(subprocess.check_output([str(ROOT/'build/oracle-layout')],text=True))
    assert struct.unpack_from('<H',data,layout['game_frame'])[0]==0
    report={'passed':True,'scenario':'Supplied DEFAULT.RPL, stopped at first update_gamestate entry',
            'state_bytes':1120,'state_sha256':hashlib.sha256(data).hexdigest(),
            'frame':0,'fresh_original_captures':2,'matches_native':True,'captures':captures,
            'debugger_sha256':hashlib.sha256(debugger.binary.read_bytes()).hexdigest(),
            'link_map_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
            'method':'DOSBox-X breakpoint and bounded memory reads; native gdb breakpoint; no inserted guest calls'}
    (ROOT/'docs/research/oracle-initial-state.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='captures'},indent=2))

if __name__=='__main__':main()
