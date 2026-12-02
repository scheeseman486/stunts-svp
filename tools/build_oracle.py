#!/usr/bin/env python3
"""Build pinned recovered-original and native C replay dumpers locally."""
from pathlib import Path
import os
import subprocess
from check_build_layout import check as check_layout
from build_resources import apply as limit_build

ROOT = Path(__file__).resolve().parents[1]

def run(args, **kwargs):
    subprocess.run([str(x) for x in args], cwd=ROOT, check=True, **kwargs)

def main():
    limit_build()
    check_layout()
    (ROOT / 'build').mkdir(parents=True, exist_ok=True)
    source = ROOT / 'third_party/restunts-bb11'
    run(['bash', source / 'tools/scripts/install-open-watcom.sh'])
    run(['make', '-C', source / 'src/restunts', '-j1', 'repldump-original'])
    run(['cmake', '-S', source, '-B', ROOT / '.cache/tooling/restunts-native', '-G', 'Ninja',
         '-DRESTUNTS_SYSTEM_SDL=ON', '-DRESTUNTS_BUILD_LAUNCHER=OFF',
         '-DRESTUNTS_BUILD_TESTS=OFF', '-DCMAKE_BUILD_TYPE=Release'])
    run(['cmake', '--build', ROOT / '.cache/tooling/restunts-native', '--target', 'repldump', '-j1'],
        env=dict(os.environ, CCACHE_DIR=str(ROOT / '.cache/ccache')))
    run(['gcc', '-I' + str(source / 'src/restunts/c'), ROOT / 'tools/oracle_layout.c',
         '-o', ROOT / 'build/oracle-layout'])
    objects=sorted((ROOT/'.cache/tooling/restunts-native/CMakeFiles/repldump.dir').rglob('*.o'))
    libraries=subprocess.check_output(['pkg-config','--libs','sdl3'],text=True).split()
    run(['gcc','-O2','-I'+str(source/'src/restunts/c'),ROOT/'tools/oracle_residue.c',
         *objects,'-Wl,--wrap=gamestate_serialize,--wrap=resolve_car_collision_speeds',*libraries,'-lm',
         '-o',ROOT/'.cache/tooling/restunts-native/repldump-residue'])

if __name__ == '__main__':
    main()
