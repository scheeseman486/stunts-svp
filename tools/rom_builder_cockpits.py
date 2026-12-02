"""Round-trip the production cockpit projects as pixel deltas from DOS art."""
import base64
from functools import lru_cache
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from PIL import Image

from dos_font import decode as font_decode
from export_cockpits import assemble, decode, place
from inspect_assets import resources
from project_paths import ROOT
from rom_builder_inputs import sha256


CARS = ('ANSX', 'AUDI', 'COUN', 'FGTO', 'JAGU', 'LANC', 'LM02', 'P962', 'PC04', 'PMIN', 'VETT')
PROJECTS = {
    f'cockpits/layouts/{car}/{car}.cockpit': car for car in CARS
}
PROJECTS.update({
    'cockpits/layouts/COUN/static.cockpit.json': 'COUN',
    'cockpits/layouts/COUN/revisions/pre-gearstick.cockpit.json': 'COUN',
    'cockpits/layouts/COUN/steering.layers.json': 'COUN-layers',
    'cockpits/layouts/replay.cockpit': 'REPLAY',
})


def xor(a, b):
    if len(a) != len(b):
        raise ValueError('Asset delta and base lengths disagree')
    return bytes(x ^ y for x, y in zip(a, b))


def compact(project, ascii_only=True, newline=True):
    return (json.dumps(project, ensure_ascii=ascii_only, separators=(',', ':')) +
            ('\n' if newline else '')).encode()


def unpack(tool, data):
    with tempfile.TemporaryDirectory(prefix='stunts-dos-resource-') as folder:
        source = Path(folder) / 'packed'
        target = Path(folder) / 'unpacked'
        source.write_bytes(data)
        subprocess.run([tool, '-q', '-f', 'dsi', source, target], check=True)
        return dict(resources(target.read_bytes()))


def scale(pixels, size):
    return np.asarray(Image.fromarray(pixels).resize(size, Image.Resampling.NEAREST))


def align(pixels, palette, width, height, top=16):
    """Scale the DOS viewport to H32 and crop it to the Genesis canvas."""
    image = Image.fromarray(palette[pixels])
    resized = image.resize((width, 200), Image.Resampling.NEAREST)
    return np.asarray(resized.crop((0, -top, width, height - top)))


def tile_at(frame, index):
    cols = frame.shape[1] // 8
    row, col = divmod(int(index), cols)
    return frame[row * 8:row * 8 + 8, col * 8:col * 8 + 8]


def map_palette(tile, palette):
    colours = np.array([[(word >> shift) & 7 for shift in (0, 3, 6)] for word in palette])
    colours = (colours * 255 + 3) // 7
    errors = ((tile[..., None, :3].astype(np.int32) - colours[1:]) ** 2).sum(axis=-1)
    slots = np.where(tile[..., 3] != 0, errors.argmin(axis=-1) + 1, 0).ravel()
    return ((slots[::2] << 4) | slots[1::2]).astype(np.uint8).tobytes()


class DosCockpits:
    def __init__(self, tool, supplied):
        self.tool = tool
        self.supplied = supplied
        self.palette = self.load_palette()
        self.replay_sources = {}

    @lru_cache(maxsize=None)
    def load(self, role):
        return unpack(self.tool, self.supplied[role])

    def load_palette(self):
        raw = self.load('SDMAIN.PVS')['!pal'][16:]
        rgb = (np.frombuffer(raw, np.uint8).reshape(256, 3).astype(np.uint16) * 255 + 31) // 63
        return rgb.astype(np.uint8)

    @lru_cache(maxsize=None)
    def baselines(self, car, width, height):
        shape = self.load(f'STDA{car}.PVS')
        shapes = {key: decode(raw) for key, raw in shape.items() if not key.startswith('!')}
        size = width, height
        center, opaque = assemble(shapes, 2)
        result = {'centre': align(center, self.palette, *size)}
        alpha = scale(opaque.astype(np.uint8) * 255, (size[0], 200))
        alpha = np.asarray(Image.fromarray(alpha).crop((0, -16, size[0], size[1] - 16)))
        result['centre'] = np.dstack((result['centre'], alpha))
        for side, pose in [('left', 'whl1'), ('right', 'whl3')]:
            frame = np.zeros((200, 320), np.uint8)
            mask = np.zeros_like(frame, dtype=bool)
            item = shapes.get(pose)
            if item is not None:
                place(frame, item['pixels'], item['x'], item['y'], alpha=mask)
            rgba = np.column_stack((self.palette, np.full(256, 255, dtype=np.uint8)))
            picture = rgba[frame]
            picture[~mask] = 0
            image = Image.fromarray(picture).resize((size[0], 200), Image.Resampling.NEAREST)
            result[side] = np.asarray(image.crop((0, -16, size[0], size[1] - 16)))
        return result

    def knob(self, car, width, height):
        source = self.load(f'STDB{car}.PVS')
        pixels = decode(source['gnob'])['pixels']
        alpha = decode(source['gnab'])['pixels'] == 0
        image = np.dstack((self.palette[pixels], alpha.astype(np.uint8) * 255))
        # Gear sprites have column-major VDP pattern order.
        output = np.zeros((height, width, 4), np.uint8)
        fitted = scale(image, ((pixels.shape[1] * 4 + 2) // 5, pixels.shape[0]))
        h, w = min(height, fitted.shape[0]), min(width, fitted.shape[1])
        output[:h, :w] = fitted[:h, :w]
        return output

    def transform(self, project, car):
        """XOR is symmetric. The workshop's layout and color assignments are preserved."""
        if car == 'REPLAY':
            self.replay(project)
            return
        if car == 'COUN-layers':
            frames = self.baselines('COUN', 256, 224)
            for name in ('base', 'gearBackground'):
                self.rgba_tiles(project[name], frames['centre'])
            for side, tiles in project['wheels'].items():
                self.rgba_tiles(tiles, frames[side])
            gear = project['gearKnob']
            size = len(base64.b64decode(gear['rgba']))
            image = self.knob('COUN', 16, 16).tobytes()
            gear['rgba'] = base64.b64encode(xor(base64.b64decode(gear['rgba']), image[:size])).decode()
            return
        width, height = project['width'], project['height']
        frames = self.baselines(car, width, height)
        for index, cell in enumerate(project.get('cells', ())):
            self.cell(project, cell, tile_at(frames['centre'], index))
        for index, cell in project.get('gearUnderlay', {}).items():
            self.cell(project, cell, tile_at(frames['centre'], index))
        for side, tiles in project.get('wheels', {}).items():
            self.rgba_tiles(tiles, frames[side])
        knob = project.get('gearKnob')
        if knob and 'patterns' in knob:
            w, h = knob.get('w', 2), knob.get('h', 2)
            frame = self.knob(car, w * 8, h * 8)
            for index, code in enumerate(knob['patterns']):
                row, col = index % h, index // h
                image = tile_at(frame, row * w + col)
                base = map_palette(image, project['palettes'][knob['bank']])
                knob['patterns'][index] = xor(bytes.fromhex(code), base).hex()

    @staticmethod
    def rgba_tiles(tiles, frame):
        for index, code in tiles.items():
            pixels = tile_at(frame, index).tobytes()
            tiles[index] = base64.b64encode(xor(base64.b64decode(code), pixels)).decode()

    def replay(self, project):
        art = project['replay']
        game = self.load('SDGAME.PVS')
        modes = dict(car='rpic', heli='rpac', custom='rpmc', tv='rptc')
        sources = ('rply', *modes.values(), 'bon2', 'bon3', 'bon4', 'bon5')
        shapes = {key: decode(game[key]) for key in sources}

        def frame(camera, button=None):
            pixels = np.zeros((200, 320), np.uint8)
            for key in ('rply', camera, button):
                if key is not None:
                    shape = shapes[key]
                    place(pixels, shape['pixels'], shape['x'], shape['y'])
            rgba = np.dstack((self.palette[pixels], np.full_like(pixels, 255)))
            return np.asarray(Image.fromarray(scale(rgba, (256, 200))).crop((0, -17, 256, 207)))

        predictors = {}
        for mode, camera in modes.items():
            variants = art['maps'][mode]
            images = [('base', frame(camera))]
            for action, key in [('previous', 'bon2'), ('stop', 'bon3'), ('play', 'bon4'), ('next', 'bon5')]:
                images.append((action, frame(camera, key)))
            for action, image in images:
                pairs = variants['base'] if action == 'base' else variants['pressed'][action]
                for slot, index in pairs:
                    predictors.setdefault(index, tile_at(image, slot + 21 * 32))
        base = frame(modes['car'])
        # The default transport cells name the first occurrence of the shared tiles.
        # Prefer their first map occurrence from the authored recipe.
        for cell, index in self.replay_sources.items():
            predictors.setdefault(int(index), tile_at(base, int(cell)))
        for index, cell in enumerate(project['cells']):
            self.cell(project, cell, tile_at(base, index))
        widths, rows = font_decode(self.supplied['FONTLED.FNT'])
        for char, index in art['font'].items():
            canvas = np.zeros((8, 8, 4), np.uint8)
            canvas[..., 3] = 255
            for y, bits in enumerate(rows[ord(char)]):
                for x in range(widths[ord(char)]):
                    canvas[y, x + 1, :3] = 255 if bits & (128 >> x) else 0
            predictors.setdefault(index, canvas)
        for index, cell in enumerate(art['tiles']):
            if index in predictors:
                self.cell(project, cell, predictors[index])

    @staticmethod
    def cell(project, cell, pixels):
        if not cell or 'code' not in cell:
            return
        if cell.get('h'):
            pixels = pixels[:, ::-1]
        if cell.get('v'):
            pixels = pixels[::-1]
        base = map_palette(pixels, project['palettes'][cell['bank']])
        cell['code'] = xor(bytes.fromhex(cell['code']), base).hex()


def make_patches(root, destination, dos):
    destination.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for name, car in PROJECTS.items():
        data = (root / name).read_bytes()
        project = json.loads(data)
        ascii_only = data.isascii()
        newline = data.endswith(b'\n')
        if compact(project, ascii_only, newline) != data:
            raise ValueError(f'Unsupported workshop serialization in {name}')
        if car == 'REPLAY':
            lookup = {tile['code']: i for i, tile in enumerate(project['replay']['tiles'])}
            dos.replay_sources = {index: lookup[cell['code']] for index, cell in enumerate(project['cells'])
                                  if index >= 21 * 32 and cell['code'] in lookup}
        dos.transform(project, car)
        manifest[name] = dict(car=car, ascii_only=ascii_only, newline=newline, digest=sha256(data))
        if car == 'REPLAY':
            manifest[name]['base_sources'] = dos.replay_sources
        (destination / f'{len(manifest)}.json').write_bytes(compact(project))
    (destination / 'manifest.json').write_bytes(compact(manifest))


def restore_patches(root, patches, dos):
    manifest = json.loads((patches / 'manifest.json').read_bytes())
    for index, (name, entry) in enumerate(manifest.items(), 1):
        project = json.loads((patches / f'{index}.json').read_bytes())
        dos.replay_sources = entry.get('base_sources', {})
        dos.transform(project, entry['car'])
        data = compact(project, entry['ascii_only'], entry['newline'])
        if sha256(data) != entry['digest']:
            raise ValueError(f'Cockpit pixel delta did not reproduce {name}')
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
