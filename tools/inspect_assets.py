#!/usr/bin/env python3
"""Decode local Stunts P3S files with stunpack and audit model complexity."""
from pathlib import Path
from collections import Counter
import hashlib
import json
import struct
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]

def resources(data):
    size, count = struct.unpack_from('<IH', data)
    start = 6 + 8 * count
    if size != len(data) or start > len(data):
        raise ValueError('Invalid resource container header')
    offsets = struct.unpack_from('<' + 'I' * count, data, 6 + 4 * count)
    if any(start + offset > len(data) for offset in offsets):
        raise ValueError('Resource offset outside container')
    for index, offset in enumerate(offsets):
        end = min((other for other in offsets if other > offset), default=len(data) - start)
        name = data[6 + index * 4:10 + index * 4].decode('ascii')
        yield name, data[start + offset:start + end]

def shape(data):
    vertices, primitives, paints, reserved = struct.unpack_from('4B', data)
    cursor = 4 + 6 * vertices + 8 * primitives
    if cursor > len(data):
        raise ValueError('Truncated shape header')
    types = Counter()
    for _ in range(primitives):
        kind, flags = struct.unpack_from('2B', data, cursor)
        count = kind if 1 <= kind <= 10 else {11: 2, 12: 6}.get(kind, 0)
        cursor += 2 + paints
        if cursor + count > len(data) or any(i >= vertices for i in data[cursor:cursor + count]):
            raise ValueError('Invalid primitive vertex indices')
        cursor += count
        types[str(kind)] += 1
    return {'vertices': vertices, 'primitives': primitives, 'paint_jobs': paints,
            'primitive_types': dict(types), 'polygons': sum(n for k, n in types.items() if 3 <= int(k) <= 10),
            'bytes': len(data), 'trailing_bytes': len(data) - cursor}

def main():
    directory = ROOT / 'work/assets'
    directory.mkdir(parents=True, exist_ok=True)
    archive = ROOT / 'DOS/STUNTS11.zip'
    original_hash = hashlib.sha256(archive.read_bytes()).hexdigest()
    report = {'archive_sha256': original_hash, 'containers': [], 'tracks': []}
    with zipfile.ZipFile(archive) as z:
        for entry in z.infolist():
            name = Path(entry.filename).name
            if name.upper().endswith('.TRK'):
                data = z.read(entry)
                if len(data) != 1802:
                    raise ValueError('Unexpected Stunts 1.1 track size')
                report['tracks'].append({'name': name, 'bytes': len(data), 'horizon': data[900],
                                         'track_grid_bytes': 900, 'terrain_grid_bytes': 900})
            if not name.upper().endswith('.P3S'):
                continue
            packed = directory / name
            unpacked = directory / (Path(name).stem + '.3SH')
            packed.write_bytes(z.read(entry))
            subprocess.run([str(ROOT / 'third_party/stunpack/src/stunpack'), '-q', str(packed), str(unpacked)], check=True)
            models = []
            for resource, data in resources(unpacked.read_bytes()):
                models.append({'id': resource, **shape(data)})
            report['containers'].append({'name': name, 'packed_bytes': packed.stat().st_size,
                                         'unpacked_bytes': unpacked.stat().st_size, 'models': models})
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == original_hash
    all_models = [model for item in report['containers'] for model in item['models']]
    report['totals'] = {'containers': len(report['containers']), 'models': len(all_models),
                         'vertices': sum(m['vertices'] for m in all_models),
                         'primitives': sum(m['primitives'] for m in all_models),
                         'polygons': sum(m['polygons'] for m in all_models),
                         'packed_bytes': sum(c['packed_bytes'] for c in report['containers']),
                         'unpacked_bytes': sum(c['unpacked_bytes'] for c in report['containers'])}
    destination = ROOT / 'docs/research/asset-inventory.json'
    destination.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report['totals'], indent=2))
    print('Counts include showroom variants, bounds vertices and non-polygon primitives; they are not per-frame draw counts.')

if __name__ == '__main__':
    main()
