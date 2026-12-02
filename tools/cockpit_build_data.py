"""Derive cockpit compiler data from the production palette and restored layouts."""
import json
import re
import zipfile

from export_cockpits import decode
from project_paths import CATALOG, ROOT
from rom_builder_cockpits import CARS, unpack


def scene_words():
    header = (CATALOG / 'menu_scene_assets.h').read_text()
    match = re.search(r'scene_palette\[16\]\s*=\s*\{([^}]+)\}', header)
    if match is None:
        raise ValueError('Missing driving palette in the generated catalog')
    words = [int(word.strip(), 0) for word in match[1].split(',')]
    if len(words) != 16 or any(word & ~0xeee for word in words):
        raise ValueError('Invalid driving palette in the generated catalog')
    return words


def steering_pattern():
    with zipfile.ZipFile(ROOT / 'DOS/STUNTS11.zip') as archive:
        resource = archive.read('STDBCOUN.PVS')
    shapes = unpack(ROOT / 'third_party/stunpack/src/stunpack', resource)
    pixels, mask = (decode(shapes[name])['pixels'] for name in ('dot ', 'dota'))
    # The sprite uses a single palette slot and crops the three unused columns.
    return ''.join('e' if x < 5 and y < 4 and mask[y, x + 3] == 0 and pixels[y, x + 3] else '0'
                   for y in range(8) for x in range(8))


def build_data():
    layouts = ROOT / 'cockpits/layouts'
    steering = {'pattern': steering_pattern(), 'tracks': {}, 'gearCounts': {}}
    instruments = {}
    for index, car in enumerate(CARS):
        snapshot = json.loads((CATALOG / f'T0C{index:02d}/initial.json').read_text())
        driver = snapshot['values']['simd_player']
        points = driver['steeringdots']
        steering['tracks'][car] = [[round((points[i] & 255) * 0.8) - 2, (points[i + 1] & 255) + 14]
                                   for i in range(0, 62, 2)]
        steering['gearCounts'][car] = driver['num_gears']
        layout = json.loads((layouts / car / f'{car}.cockpit').read_text())
        instruments[car] = {key: layout[key] for key in ('instruments', 'instrumentMasks') if key in layout}
    return {'sceneWords': scene_words(), 'steeringAsset': steering, 'instrumentPresets': instruments}


if __name__ == '__main__':
    print(json.dumps(build_data(), separators=(',', ':')))
