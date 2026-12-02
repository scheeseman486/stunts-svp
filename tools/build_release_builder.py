#!/usr/bin/env python3
"""Build the standalone ROM builder from the release sources on Linux."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

from build_resources import apply
from h40_accepted_music import write as write_music
from h40_intro_studio_assets import compile_trace
from package_rom_builder import copy
from prepare_music import convert, original
from project_paths import NATIVE_DEBUG, RELEASE_INPUTS, ROOT, SIMULATION, TOOLING
from rom_builder import DRIVE, prepare
from rom_builder_art import RESULTS
from rom_builder_inputs import sha256
from setup_simulation import build_native, run
from typed_replay import install_snapshot_source


def prepare_release(source, *, prime_menu=False):
    production = json.loads((ROOT / 'patches/production.json').read_text())
    references = json.loads((ROOT / 'release-inputs/qualification.json').read_text())
    env = dict(os.environ, SOURCE_DATE_EPOCH=str(production['source_date_epoch']), TZ='UTC',
               SDL_VIDEODRIVER='restunts-invalid-driver', SDL_AUDIODRIVER='restunts-invalid-driver')
    run([sys.executable, 'tools/setup.py', '--builder-only'])
    build_native('repldump', 'nuked_opl2')
    repldump = NATIVE_DEBUG / 'repldump'
    prepare(source, repldump)
    oracle = ROOT / 'work/oracle'
    for path in (ROOT / 'DOS/STUNTS11').iterdir():
        shutil.copyfile(path, oracle / 'run-1/drive' / path.name)
    snapshot = oracle / 'initial/native-initial.bin'
    snapshot.parent.mkdir()
    run(['gdb', '-nx', '--batch', '-ex', 'set startup-with-shell off',
         '-ex', 'set debuginfod enabled off', '-ex', 'break update_gamestate', '-ex', 'run',
         '-ex', f'dump binary memory {snapshot} (char*)&state (char*)&state+1120',
         '--args', repldump, '--data-dir', DRIVE, DRIVE / 'DEFAULT.RPL', '1'], env=env)
    if sha256(snapshot.read_bytes()) != references['initial_state_sha256']:
        raise ValueError('Native initial state differs from the original DOS state')
    for name in ('docs/implementation', 'docs/research'):
        (ROOT / name).mkdir(parents=True)
    run([sys.executable, 'tools/setup_simulation.py'], env=env)
    run([sys.executable, 'tools/prepare_game_presets.py',
         '--original-sha256', references['d20_trace_sha256']], env=env)

    original()
    music = convert()
    addresses = music['addresses']
    streams = {(song['id'], region): (ROOT / 'generated/music-test' /
               f"{song['id']}-{region}.stream").read_bytes()
               for song in music['songs'] for region in ('ntsc', 'pal')}
    accepted = ROOT / 'artifacts/delivery/h40-accepted-music'
    write_music(accepted, bytes(register for _, register in addresses).ljust(256, b'\0'),
                bytes(bank * 2 for bank, _ in addresses).ljust(256, b'\0'), streams)
    if json.loads((accepted / 'manifest.json').read_text()) != references['music_sha256']:
        raise ValueError('Converted music differs from the accepted music data')

    from results_workshop import dialogue
    dialogue()
    if not (ROOT / RESULTS / 'dialogue.json').is_file():
        raise ValueError('Could not reconstruct results dialogue from DOS')
    if prime_menu:
        run([sys.executable, 'tools/build_h40_menu_base.py', '--output', 'build/menu/h40-base'], env=env)


def prepare_builder(platform):
    run([sys.executable, 'tools/setup.py', '--builder-only'])
    (ROOT / 'build/simulation').mkdir(parents=True)
    SIMULATION.mkdir(parents=True)
    run([sys.executable, 'tools/build_simulation.py', '--bootstrap', '--int16',
         '--opt', '2', '--fast-divide', '--fast-math', '--elf-only'])
    run(['gdb', '-nx', '--batch', '-ex', 'set debuginfod enabled off',
         '-ex', 'source tools/simulation_schema_gdb.py', 'build/simulation/simulation.elf'],
        env=dict(os.environ, STUNTS_ROOT=str(ROOT)))
    with install_snapshot_source():
        if platform == 'windows':
            from prepare_windows_builder import build_windows_helpers
            build_windows_helpers()
        else:
            build_native('repldump', 'stunts_adlib_reference')
            trace = TOOLING / 'rom-builder/intro-studio-trace'
            trace.parent.mkdir(parents=True, exist_ok=True)
            compile_trace(trace)


def stage_release_source(project):
    manifest = ROOT / 'tools/release_staging/sources.txt'
    for name in manifest.read_text().splitlines():
        copy(ROOT / name, project / name)
    copy(ROOT / 'src', project / 'src')
    makefile = ROOT / 'tools/release_staging/Makefile'
    copy(makefile if makefile.is_file() else ROOT / 'Makefile', project / 'Makefile')
    inputs = ROOT / RELEASE_INPUTS
    copy(inputs / 'patches', project / 'patches')
    copy(inputs / 'qualification.json', project / RELEASE_INPUTS / 'qualification.json')
    for path in sorted((inputs / 'project').rglob('*')):
        if path.is_file():
            copy(path, project / path.relative_to(inputs / 'project'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--platform', choices=('linux', 'windows', 'appimage'), default='linux')
    parser.add_argument('--work-tree', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    apply()
    if args.platform == 'appimage' and args.work_tree is None:
        from package_linux_appimage import check_host
        check_host()
    output = args.output.resolve()
    if args.work_tree is not None:
        prepare_builder(args.platform)
        run([sys.executable, 'tools/package_rom_builder.py',
             '--output', output, '--platform', args.platform])
        return
    with tempfile.TemporaryDirectory(prefix='stunts-builder-source-') as directory:
        project = Path(directory)
        stage_release_source(project)
        subprocess_args = [sys.executable, project / 'tools/build_release_builder.py',
                           '--output', output, '--work-tree', project,
                           '--platform', args.platform]
        run(subprocess_args)


if __name__ == '__main__':
    main()
