#!/usr/bin/env python3
"""Build the current production ROM inside the shipped build workspace."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from check_build_layout import check as check_layout

from build_resources import apply, command
from project_paths import GAME_ROM, NATIVE_DEBUG, ROOT
from rom_builder_art import CAR, DosArt, car_text_and_graphs, restore_patches as restore_art
from rom_builder_cockpits import DosCockpits, restore_patches as restore_cockpits
from rom_builder_inputs import identify, read_manifest, sha256, stage_dos
from rom_builder_regions import REGIONS, regional_rom


PATCHES = ROOT / 'patches'
DRIVE = ROOT / 'work/game-presets/drive'
REFERENCE_REPLAY_SHA256 = '55a82032ca7f8a31d27d698d0294d30ab231048589910e336d461753f1994b89'


def prepare(source, repldump):
    supplied = identify([source], read_manifest(ROOT / 'tools/rom_builder_data/dos-sha256.json'))
    stage_dos(ROOT, supplied)
    print(f'Verified {len(supplied)} Stunts resources by SHA-256', flush=True)
    dos = DosCockpits(ROOT / 'third_party/stunpack/src/stunpack', supplied)
    restore_cockpits(ROOT, PATCHES / 'cockpits', dos)
    restore_art(ROOT, PATCHES / 'art', DosArt(dos))
    for name, data in car_text_and_graphs(ROOT, supplied).items():
        (ROOT / CAR / name).write_bytes(data)

    # Regenerate the replay states used by the track renderer from the supplied
    # data. The typed tick-zero fixtures seed the production compiler inputs.
    with (ROOT / 'work/repldump.log').open('w') as log:
        subprocess.run([repldump, '--data-dir', DRIVE, DRIVE / 'DEFAULT.RPL', '1'],
                       cwd=ROOT, env=dict(os.environ, SDL_VIDEODRIVER='restunts-invalid-driver',
                                          SDL_AUDIODRIVER='restunts-invalid-driver'),
                       stdout=log, stderr=subprocess.STDOUT, check=True)
    data = (DRIVE / 'DEFAULT.BNI').read_bytes()
    if sha256(data) != REFERENCE_REPLAY_SHA256:
        raise ValueError('Native replay generator differs from the accepted DEFAULT replay')
    path = ROOT / 'work/oracle/run-1/drive/DEFAULT.BIN'
    path.parent.mkdir(parents=True)
    path.write_bytes(data)


def build_rom():
    build = json.loads((PATCHES / 'production.json').read_text())
    env = dict(os.environ, SOURCE_DATE_EPOCH=str(build['source_date_epoch']), TZ='UTC')
    base = GAME_ROM.parent.parent / 'h40-base'
    for script, options in [
        ('build_h40_menu_base.py', ['--output', base]),
        ('build_h40_menus.py', ['--base', base, '--output', GAME_ROM.parent]),
    ]:
        subprocess.run(command([sys.executable, ROOT / 'tools' / script, *options]),
                       cwd=ROOT, env=env, check=True)
    output = ROOT / GAME_ROM
    rom = output.read_bytes()
    actual = sha256(rom)
    if actual != build['rom_sha256']:
        raise ValueError(f"ROM SHA-256 differs from the reference. Got {actual}, expected {build['rom_sha256']}")
    print(f'Verified ROM SHA-256 {actual}')
    return output, rom


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--region', choices=REGIONS, default='auto')
    parser.add_argument('--repldump', type=Path, default=NATIVE_DEBUG / 'repldump')
    args = parser.parse_args()
    apply()
    try:
        check_layout()
        prepare(args.source, args.repldump)
        if 'STUNTS_TYPED_REPLDUMP' in os.environ:
            from rom_builder_prepare import prepare_runtime
            prepare_runtime(DRIVE)
        output, rom = build_rom()
        if args.region != 'auto':
            report = json.loads(output.with_name('build.json').read_text())
            rom = regional_rom(rom, report, args.region)
            output.write_bytes(rom)
            print(f'Built {args.region.upper()} ROM SHA-256 {sha256(rom)}')
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
