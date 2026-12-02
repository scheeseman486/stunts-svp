#!/usr/bin/env python3
"""Extract original AD15 instruments/effect notes; generate bounded FM lookup data."""
import hashlib
import json
import struct
import zipfile
from project_paths import ROOT, GENERATED
from inspect_assets import resources
from audio_patch import tables

NAMES = ['ENGI', 'STAR', 'STOP', 'BLOW', 'CRAS', 'SKID', 'SKI2', 'BUMP', 'SCRA']


def chunks(data):
    # VCE files have up to a DOS paragraph of padding beyond the logical size.
    return dict(resources(data[:struct.unpack_from('<I', data)[0]]))


def variable(data, pos):
    value = 0
    while True:
        byte = data[pos]; pos += 1
        value = (value << 7) | (byte & 127)
        if not byte & 128:
            return value, pos


def effect_note(data):
    table = chunks(data)
    stream = table['T0S0'][4:]
    pos = 0
    # Shipped car SFX have instrument, optional priority, one note, then return.
    while pos < len(stream):
        delay, pos = variable(stream, pos)
        command = stream[pos]; pos += 1
        if command in (220, 222):
            pos += 1
        elif command < 217:
            velocity = stream[pos] if command > 128 else 127
            if command > 128: pos += 1
            duration, pos = variable(stream, pos)
            return dict(note=command & 127, velocity=velocity, duration=duration, delay=delay)
        else:
            raise ValueError(('Unexpected car sound command', command))
    raise ValueError('Car effect has no note')


def prepare():
    out = GENERATED / 'audio'
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ROOT / 'DOS/STUNTS11.zip') as archive:
        files = {n: archive.read(n) for n in ['AD15.DRV', 'ADENG1.VCE', 'GEENG.SFX']}
    voices, effects = chunks(files['ADENG1.VCE']), chunks(files['GEENG.SFX'])
    assert voices['ENGI'][14:16] == bytes([11, 0])
    records = []
    header = ['/* Generated from the supplied DOS AdLib bank; no music. */',
              'static const u8 audio_instruments[9][94] = {']
    for name in NAMES:
        voice = voices.get(name)
        if voice is not None:
            (out / (name + '.bin')).write_bytes(voice[:94])
        note = effect_note(effects[name]) if name != 'ENGI' else dict(note=255, velocity=127, duration=0, delay=0)
        records.append(dict(id=name, instrument_present=voice is not None,
                            instrument_sha256=hashlib.sha256(voice[:94]).hexdigest() if voice else None,
                            sequence=note, original_instrument=list(voice[:94]) if voice else None))
        header.append(' {' + ','.join(map(str, voice[:94] if voice else bytes(94))) + '}, /* '+name+' */')
    header += ['};', tables(records), 'static const u16 audio_note_durations[9] = {' + ','.join(str(r['sequence']['duration']) for r in records) + '};',
               'static const u8 audio_notes[9] = {' + ','.join(str(r['sequence']['note']) for r in records) + '};',
               'static const u16 audio_frequencies[2][1024] = {']
    for clock in [53693175/7, 53203424/7]:
        header.append(' {' + ','.join(str(round(i * 4 * 3579545 / clock)) for i in range(1024)) + '},')
    header += ['};']
    (out / 'audio_assets.h').write_text('\n'.join(header)+'\n')
    report = dict(format='original AD15 instrument prefix + original GEENG effect note/duration',
                  source_sha256={n:hashlib.sha256(v).hexdigest() for n,v in files.items()},
                  instruments=records, missing_adlib_instruments=['SKI2'],
                  engine_rpm_divisor=11, engine_rate_base=0,
                  policy='SKI2 uses PSG white noise as an explicit Genesis enhancement. OPL rectified waveforms are approximated by sine FM patches; waveform 2/3 multiplier periodicity is retained. No music resources are emitted.')
    (out / 'inventory.json').write_text(json.dumps(report,indent=2)+'\n')
    return out


if __name__ == '__main__':
    print(prepare())
