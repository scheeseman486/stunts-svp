"""Prepare and restore authored H40 artwork relative to the supplied DOS bitmaps."""
from functools import lru_cache
from io import BytesIO
import json
from pathlib import Path

import numpy as np
from PIL import Image

from export_cockpits import decode, place
from main_menu_study import flip, tile
from portrait_blocks import bitpack, compressed, pose_record
from portrait_codec import pack
from portrait_test_assets import source_indices, tile_pool
from prepare_intro_workshop import credits_frames
from dos_font import decode as font_decode
from inspect_assets import resources
from rom_builder_cockpits import CARS, compact, xor
from rom_builder_inputs import sha256


MAIN_MENU = Path('artifacts/delivery/main-menu')
CAR = MAIN_MENU / 'car-selection'
RESULTS = Path('assets/menu/results')
OPPONENT = Path('assets/menu/opponent-selection')
INTRO = MAIN_MENU / 'intro'
TRACK = MAIN_MENU / 'track-preview'
RESULT_IDS = tuple(f'{driver}-{view}' for driver in range(1, 7) for view in (1, 2))

PROJECTS = {
    MAIN_MENU / 'border/project.json': ('main',),
    CAR / 'vga-coun.project.json': ('car',),
    INTRO / 'publisher.project.json': ('publisher',),
    INTRO / 'credits.project.json': ('credits',),
    Path('assets/intro/title.project.json'): ('title',),
    TRACK / 'default.project.json': ('track',),
    TRACK / 'load-track.project.json': ('track',),
    **{OPPONENT / f'runtime-{driver}.project.json': ('opponent', driver) for driver in range(7)},
    **{RESULTS / 'ui' / f'{key}.project.json': ('result', key) for key in RESULT_IDS},
    **{RESULTS / 'ui' / f'{key}.project.json': ('result', source) for key, source in
       [('neutral', '1-1'), ('controls-continue', '1-1'), ('controls-actions', '1-2'), ('controls-trial', '1-2')]},
}
PNGS = {
    **{CAR / f'vga-{car.lower()}.png': ('car',) for car in CARS},
    CAR / 'transmission-manual-vga.png': ('manual',),
    **{RESULTS / key / 'dos.png': ('result', key) for key in RESULT_IDS},
}


class DosArt:
    def __init__(self, dos):
        self.dos = dos
        self.catalog = None

    @lru_cache(maxsize=None)
    def bitmap(self, role, key):
        return decode(self.dos.load(role)[key])

    def draw(self, frame, role, key, x=None, y=None):
        shape = self.bitmap(role, key)
        place(frame, shape['pixels'], shape['x'] if x is None else x, shape['y'] if y is None else y)

    @lru_cache(maxsize=None)
    def credits(self):
        words = dict(resources(self.dos.supplied['CRED.RES']))
        return credits_frames(self.dos.load('SDCRED.PES'), words,
                              font_decode(self.dos.supplied['FONTDEF.FNT']))

    @staticmethod
    def result_role(ident):
        driver, view = ident.split('-')
        return f'OPP{driver}{"LOSE" if view == "1" else "WIN"}.PVS'

    @lru_cache(maxsize=None)
    def frame(self, name, arg=None):
        frame = np.zeros((200, 320), np.uint8)
        if name == 'main':
            self.draw(frame, 'SDMSEL.PVS', 'scrn')
        elif name in ('title', 'publisher'):
            self.draw(frame, 'SDTITL.PVS', 'titl' if name == 'title' else 'prod')
        elif name == 'credits':
            frame = self.credits()[arg or 'arrw']
        elif name == 'car':
            self.draw(frame, 'SDCSEL.PVS', 'stop')
            self.draw(frame, 'SDCSEL.PVS', 'grap')
        elif name == 'opponent':
            self.draw(frame, 'SDOSEL.PVS', 'scrn')
            self.draw(frame, 'SDOSEL.PVS', f'opp{arg}')
            self.draw(frame, 'SDOSEL.PVS', 'clip')
        elif name == 'result':
            s = next(row for row in self.catalog['scenes'] if row['id'] == arg)
            frame.fill(7)
            self.draw(frame, self.result_role(arg), 'op01', s['x'], s['y'] - 12)
        elif name == 'track':
            # The workshop track view uses the original decoded horizon.
            self.draw(frame, 'ALPINE.PVS', 'scen')
        else:
            raise ValueError(name)
        return self.dos.palette[frame]

    def project(self, target, source):
        rgb = self.frame(*source)
        height, width = target['map_height'] * 8, target['map_width'] * 8
        frame = np.zeros((height, width, 3), np.uint8)
        top = 12 + target['vscroll']
        frame[top:top + rgb.shape[0], :rgb.shape[1]] = rgb
        maps = [(plane, 0, 0, width // 8, target['palette_bands'], target['vscroll'])
                for plane in target['maps']]
        self.patterns(target, maps, [frame] * len(maps))

    def animation(self, target):
        row, col, _, cols = target['rect']
        palette = [[(0, 0, 0)] * 48 + target['palette']]
        frame_names = ['arrw', *(f'arw{i}' for i in range(1, 9)), 'type']
        frames = [np.pad(self.frame('credits', name), ((12, 12), (0, 0), (0, 0))) for name in frame_names]
        maps = [(words, row, col, cols, palette, 0) for words in target['maps']]
        self.patterns(target, maps, frames)

    @staticmethod
    def patterns(target, maps, frames):
        bases = {0: bytes(32)}
        for (names, row, col, cols, bands, scroll), frame in zip(maps, frames):
            for index, name in enumerate(names):
                slot = name & 2047
                if slot in bases:
                    continue
                y, x = divmod(index, cols)
                y, x = (y + row) * 8, (x + col) * 8
                bank = (name >> 13) & 3
                band = min(max((y - scroll) // 16, 0), len(bands) - 1)
                palette = (np.asarray(bands[band][bank * 16:bank * 16 + 16], dtype=np.int32) * 255 + 3) // 7
                pixels = frame[y:y + 8, x:x + 8].astype(np.int32)
                distance = ((pixels[..., None, :] - palette) ** 2).sum(axis=-1)
                bases[slot] = tile(flip(distance.argmin(axis=-1).astype(np.uint8), name & 0x1800))
        target['patterns'] = [xor(bytes.fromhex(code), bases.get(i, bytes(32))).hex()
                              for i, code in enumerate(target['patterns'])]

    def png(self, source, size):
        w, h = size
        if source[0] == 'manual':
            return self.frame('car')[174:174 + h, 230:230 + w]
        frame = self.frame(*source)
        if h == 224:
            frame = np.pad(frame, ((12, 12), (0, 0), (0, 0)))
        return frame

    def portrait_poses(self, s, v):
        role = self.result_role(s['id'])
        height, width = s['th'], s['tw']
        banks = np.asarray(v['palettes'], dtype=np.int32)
        colours = (np.stack([(banks >> k) & 7 for k in (1, 5, 9)], axis=-1) * 255 + 3) // 7
        choices = colours[np.minimum(np.arange(height) // 16, len(colours) - 1)]
        choices = choices[:, [0, *range(1, 16), *range(17, 32)]]
        baselines = []
        for key in sorted(self.dos.load(role)):
            if not key.startswith('op'):
                continue
            frame = np.zeros((height, width, 3), np.int32)
            item = self.bitmap(role, key)['pixels']
            y, x = s['y'] - s['ty'], s['x'] - s['tx']
            frame[y:y + item.shape[0], x:x + item.shape[1]] = self.dos.palette[item]
            errors = ((frame[:, :, None, :] - choices[:, None, :, :]) ** 2).sum(axis=-1)
            baselines.append(errors.argmin(axis=-1).astype(np.uint8))
        return np.array(baselines)


def png_bytes(pixels):
    output = BytesIO()
    Image.fromarray(pixels).save(output, format='PNG')
    return output.getvalue()


def portrait_files(scene, variant, poses):
    planes = [[(np.where((p > bank * 15) & (p <= (bank + 1) * 15),
                         p - bank * 15, 0).astype(np.uint8), bank)
               for bank in range(2)] for p in poses]
    patterns, maps = tile_pool(planes)
    names = pack([word for row in maps for word in row])
    masks = [0] * (len(patterns) // 32)
    for pose, row in enumerate(maps):
        for name in row:
            masks[name & 2047] |= 1 << pose
    files = {'clip-4.raw': patterns + names, 'clip-4.maps.wzc': compressed(names)[0],
             'clip-4.masks': pack(masks)}
    key = variant['key']
    for pose, block in enumerate(variant['blocks']):
        independent = pose == key or (pose == 0 and variant['intro'])
        raw_pose = variant['key_raw'] if pose == key else variant['intro_raw']
        data = (bitpack(poses[pose], 5) if independent and raw_pose else
                pose_record(poses[pose], key, None if independent else poses[key]))
        files[block['tag'] + '.wzc'] = compressed(data)[0]
    return files


def make_patches(root, dest, art):
    dest.mkdir(parents=True)
    manifest = {}
    art.catalog = json.loads((root / RESULTS / 'catalog.json').read_bytes())

    def record(path, base, delta, **recipe):
        key = f'{len(manifest) + 1}.patch'
        manifest[str(path)] = dict(file=key, sha256=sha256((root / path).read_bytes()), **recipe)
        (dest / key).write_bytes(delta)
        if base is not None and len(base) != len(delta):
            raise ValueError(f'Art delta length mismatch for {path}')

    for path, source in PROJECTS.items():
        project = json.loads((root / path).read_bytes())
        art.project(project, source)
        record(path, None, compact(project), kind='project', source=source)
    path = INTRO / 'credits-animation.json'
    project = json.loads((root / path).read_bytes())
    art.animation(project)
    record(path, None, compact(project), kind='motion')
    for path, source in PNGS.items():
        image = Image.open(root / path).convert('RGB')
        base = art.png(source, image.size).tobytes()
        record(path, base, xor(image.tobytes(), base), kind='png', source=source, size=image.size)
    for s in art.catalog['scenes']:
        v = s['variants'][0]
        directory = RESULTS / s['id']
        path = directory / 'clip-4.raw'
        target = source_indices((root / path).read_bytes(), v['patterns'], s['tw'], s['th'], v['poses'])
        base = art.portrait_poses(s, v).tobytes()
        record(path, base, xor(target.tobytes(), base), kind='portrait', scene=s['id'])
        for name, output in portrait_files(s, v, target).items():
            if (root / directory / name).read_bytes() != output:
                raise ValueError(f'Portrait encoder differs from the accepted {directory / name}')
    (dest / 'manifest.json').write_bytes(compact(manifest))


def restore_patches(root, patches, art):
    manifest = json.loads((patches / 'manifest.json').read_bytes())
    art.catalog = json.loads((root / RESULTS / 'catalog.json').read_bytes())
    scenes = {s['id']: s for s in art.catalog['scenes']}
    for path, recipe in manifest.items():
        output = root / path
        delta = (patches / recipe['file']).read_bytes()
        kind = recipe['kind']
        if kind in ('motion', 'project'):
            project = json.loads(delta)
            if kind == 'project':
                art.project(project, recipe['source'])
            else:
                art.animation(project)
            data = compact(project)
        elif kind == 'png':
            w, h = recipe['size']
            base = art.png(recipe['source'], (w, h)).tobytes()
            data = png_bytes(np.frombuffer(xor(base, delta), np.uint8).reshape(h, w, 3))
        elif kind == 'portrait':
            s = scenes[recipe['scene']]
            v = s['variants'][0]
            base = art.portrait_poses(s, v)
            poses = np.frombuffer(xor(base.tobytes(), delta), np.uint8).reshape(base.shape)
            outputs = portrait_files(s, v, poses)
            output.parent.mkdir(parents=True, exist_ok=True)
            for name, payload in outputs.items():
                (output.parent / name).write_bytes(payload)
            data = outputs[output.name]
        else:
            raise ValueError(f'Unknown artwork recipe {kind}')
        if sha256(data) != recipe['sha256']:
            raise ValueError(f'Artwork delta did not reproduce {path}')
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(data)


def car_text_and_graphs(root, supplied):
    """Derive the description table and exact graph runs from restored UI inputs."""
    import struct
    from car_menu_study import graph_runs

    font = supplied['FONTN.FNT']
    descriptions = {
        car: dict(resources(supplied[f'CAR{car}.RES']))['edes'].rstrip(b'\0') for car in CARS
    }
    glyphs = sorted(set(b''.join(descriptions.values())) - {ord(']')})
    font_data = bytearray([len(glyphs)])
    for char in glyphs:
        address = struct.unpack_from('<H', font, 22 + char * 2)[0]
        font_data.extend(bytes((char,)) + font[address:address + 9])
    text = bytearray()
    for car, description in descriptions.items():
        pixels = np.asarray(Image.open(root / CAR / f'vga-{car.lower()}.png').convert('RGB'))
        graph = graph_runs(np.all(pixels[129:194, 28:67] == (0, 0, 182), axis=2))
        text.extend(car.encode() + struct.pack('>HH', len(description), len(graph)) + description + graph)
    return {'car-ui.bin': bytes(text), 'description-font.bin': bytes(font_data)}
