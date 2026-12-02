#!/usr/bin/env python3
"""Prepare reusable ROM inputs independently of all compiled build outputs."""
import os
from pathlib import Path
import subprocess
from project_paths import ROOT, SIMULATION, PRESETS, NATIVE_DEBUG, SSP_ASSEMBLER, assert_disposable_build

def run(script):
    subprocess.run(['python3', 'tools/' + script + '.py'], cwd=ROOT, check=True)

def prepare():
    assert_disposable_build()
    from prepare_audio import prepare as prepare_audio
    prepare_audio()
    if not SSP_ASSEMBLER.is_file():
        raise RuntimeError('SSP assembler missing; run make setup to install project-local tools in .cache/tooling/')
    initial = [SIMULATION / n for n in ('schema.json', 'initial.json', 'initial.h')]
    repldump = Path(os.environ.get('STUNTS_TYPED_REPLDUMP', NATIVE_DEBUG / 'repldump'))
    if not all(p.is_file() for p in initial) or not repldump.is_file():
        run('setup_simulation')
    if not (ROOT / 'work/oracle/initial/native-initial.bin').is_file(): run('oracle_initial')
    if not (ROOT / 'work/assets/STANSX.3SH').is_file(): run('inspect_assets')
    if not all((PRESETS / 'D20' / n).is_file() for n in ('initial.h', 'initial.json')):
        run('prepare_game_presets')
    assert_disposable_build()

if __name__ == '__main__':
    prepare()
