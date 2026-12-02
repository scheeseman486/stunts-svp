"""Derive ROM-only initialization, music and dialogue from the verified media."""

import json
import os
import shutil
import subprocess
import sys

from h40_accepted_music import write as write_music
from prepare_music import convert, original
from project_paths import ROOT, SIMULATION
from results_workshop import dialogue
from rom_builder_inputs import sha256
from typed_replay import replay_snapshot_command


def prepare_runtime(drive):
    references = json.loads((ROOT / 'release-inputs/qualification.json').read_text())
    oracle = ROOT / 'work/oracle'
    for path in (ROOT / 'DOS/STUNTS11').iterdir():
        shutil.copyfile(path, oracle / 'run-1/drive' / path.name)
    raw = oracle / 'initial/native-initial.bin'
    raw.parent.mkdir()
    env = dict(os.environ, STUNTS_SNAPSHOT=str(SIMULATION / 'initial.json'),
               STUNTS_INITIAL_RAW=str(raw), SDL_VIDEODRIVER='restunts-invalid-driver',
               SDL_AUDIODRIVER='restunts-invalid-driver')
    with (ROOT / 'work/initial.log').open('w') as log:
        subprocess.run(replay_snapshot_command(drive, drive / 'DEFAULT.RPL'),
                       cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
    if sha256(raw.read_bytes()) != references['initial_state_sha256']:
        raise ValueError('Native initial state differs from the original DOS state')
    for name, args in (
        ('prepare_simulation.py', []),
        ('prepare_game_presets.py', ['--original-sha256', references['d20_trace_sha256']]),
    ):
        subprocess.run([sys.executable, ROOT / 'tools' / name, *args], cwd=ROOT, check=True)

    original()
    metadata = convert()
    addresses = metadata['addresses']
    streams = {(song['id'], region): (ROOT / 'generated/music-test' /
               f"{song['id']}-{region}.stream").read_bytes()
               for song in metadata['songs'] for region in ('ntsc', 'pal')}
    accepted = ROOT / 'artifacts/delivery/h40-accepted-music'
    write_music(accepted, bytes(register for _, register in addresses).ljust(256, b'\0'),
                bytes(bank * 2 for bank, _ in addresses).ljust(256, b'\0'), streams)
    if json.loads((accepted / 'manifest.json').read_text()) != references['music_sha256']:
        raise ValueError('Converted music differs from the accepted music data')
    dialogue()
