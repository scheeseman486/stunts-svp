#!/usr/bin/env python3
"""Publish editable track preview studies from the existing horizon and DOS oracle."""
import argparse
import json
import re
from shutil import copyfile

import numpy as np
from PIL import Image

from capture_policy import require_source
from convert_models import PALETTE
from dos_font import decode
from editor_ui import dialog_outline
from main_menu_study import FLIPS, flip, tile
from menu_layouts import track_preview_buttons
from menu_selector import corner_pixels, policy
from menu_workshop_assets import FORMAT, compile_project, composite
from menu_workshop_runtime import rgb_levels
from project_paths import ARTIFACTS, GENERATED, ROOT

WORKSHOP = ARTIFACTS / 'delivery/main-menu'
REFERENCES = ARTIFACTS / 'delivery/track-preview-study'
OUT = WORKSHOP / 'track-preview'
TRACKS = ('Bernies', 'Cherris', 'Default', 'Helens', 'Joes', 'Skids', 'Vancouvr')
THEMES = ('DESERT', 'TROPICAL', 'ALPINE', 'CITY', 'COUNTRY')
SLAB = (0, 64, 320, 120)
PICKER = (48, 48, 224, 128)
PAPER, WHITE, RED, MID_GREY, DARK_GREY = 14, 2, 13, 11, 5
DOS = ROOT / 'DOS/STUNTS11'


def text_width(font, text):
    return sum(font[0][ord(ch)] for ch in text)


def text(image, font, text, x, y, ink):
    for ch in text:
        for dy, bits in enumerate(font[1][ord(ch)]):
            for dx in range(font[0][ord(ch)]):
                if bits & (0x80 >> dx):
                    image[y+dy, x+dx] = ink
        x += font[0][ord(ch)]


def draw_button(image, font, bounds, lines):
    left, right, top, bottom = (bounds[key] for key in ('left', 'right', 'top', 'bottom'))
    image[top:bottom+1, left:right+1] = MID_GREY
    # Use the original menu's 3-pixel bevel, in the same draw order.
    for inset in range(3):
        image[top+inset, left+inset:right-inset+1] = WHITE
    for inset in range(3):
        image[top+inset:bottom-inset+1, left+inset] = WHITE
    for inset in range(3):
        image[bottom-inset, left+inset:right-inset+1] = DARK_GREY
    for inset in range(3):
        image[top+inset:bottom-inset+1, right-inset] = DARK_GREY
    first_y = top + (bottom-top-8*len(lines))//2 + 1
    for row, line in enumerate(lines):
        width = text_width(font, line)
        assert width < right-left-6
        text(image, font, line, left+(right-left-width)//2, first_y+row*8, PAPER)


def horizon(theme, pool, names):
    folder = GENERATED / 'menu/catalog' / ('background-' + theme)
    patterns = np.frombuffer((folder/'patterns.bin').read_bytes(), np.uint8).reshape(-1, 32)
    background_names = np.frombuffer((folder/'map.bin').read_bytes(), '>u2').reshape(32, 64)
    # Keep the opaque sky at screen row zero and the existing horizon ending at 64.
    for y in range(8):
        for x in range(40):
            src = int(background_names[y+4, x])
            names[y, x] = pool.add(patterns[(src & 2047)-0x740].tobytes()) | (src & 0x1800)
    ground = pool.add(bytes([0xaa])*32)
    names[8:28, :40] = ground
    return folder


class Patterns:
    def __init__(self):
        self.items = []
        self.indices = {}
        self.add(bytes(32))

    def add(self, raw):
        if raw not in self.indices:
            self.indices[raw] = len(self.items)
            self.items.append(raw)
        return self.indices[raw]

    def image(self, pixels, names, bank, x0=0, y0=0):
        for y in range(0, pixels.shape[0], 8):
            for x in range(0, pixels.shape[1], 8):
                patch = pixels[y:y+8, x:x+8]
                raw, flags = min((tile(flip(patch, f)), f) for f in FLIPS)
                names[(y+y0)//8, (x+x0)//8] = self.add(raw) | flags | (bank << 13)


def scene_from_dos(rgb, colors):
    # Use the real DOS 3D frame as a layout stand-in, converted to gameplay CRAM.
    # The title, button strip and original horizon stay outside this crop.
    sample = rgb[52:172].astype(np.int16)
    palette = np.rint(np.asarray(colors[1:], np.int32)*255/7).astype(np.int32)
    slots = 1 + np.argmin(((sample[:, :, None, :] - palette)**2).sum(axis=3), axis=2)
    slots[(sample == [36, 105, 32]).all(axis=2)] = 10
    slots[:3] = 10
    return slots


def publish_runtime_picker():
    """Publish preview geometry independently of the editable ROM input project."""
    header = (GENERATED/'h40-menus/frontend/track_preview_assets.h').read_text()
    geometry = {key: int(value) for key, value in re.findall(
        r'^#define TP_(\w+) (\d+)$', header, re.M)}
    layout = {key: int(value) for key, value in re.findall(
        r'^#define UI_OPTIONS_(\w+) (\d+)$', (ROOT/'src/ui_options_layout.h').read_text(), re.M)}
    widths, rows = decode((DOS/'FONTN.FNT').read_bytes())
    meta = {key.lower(): geometry[key] for key in
            ('ROWS', 'PITCH', 'LIST_LEFT', 'LIST_TOP', 'LIST_RIGHT', 'SCROLL_X', 'SCROLL_WIDTH', 'FOOTER_Y')}
    meta['rect'] = [geometry['DLG_'+axis] for axis in ('X','Y','W','H')]
    meta['footer_x'] = [meta['list_left'], meta['list_left']+layout['FOOTER_SECOND_X']]
    meta['font_narrow'] = dict(widths=widths, rows=rows)
    (OUT/'runtime-picker.json').write_text(json.dumps(meta, separators=(',', ':'))+'\n')
    for source, dest in [('menu_workshop.js', 'workshop.js'), ('menu_workshop_track.js', 'workshop-track.js')]:
        copyfile(ROOT/'tools'/source, WORKSHOP/dest)


def publish():
    require_source('project-renderer')
    OUT.mkdir(parents=True, exist_ok=True)
    fonts = [decode((DOS/(name+'.FNT')).read_bytes()) for name in ('FONTDEF', 'FONTN')]
    font, narrow = fonts
    shared = json.loads((WORKSHOP/'car-selection/vga-coun.project.json').read_text())
    pal3 = shared['palette_bands'][0][48:64]
    pal3[RED] = [5, 0, 0]
    gameplay = [[round(c*7/255) for c in rgb] for rgb in PALETTE]
    # Keep the horizon intact and use a separate fixed bank for the course.
    # Preserve the DOS grass highlights and water where the driving palette
    # otherwise rounds the plateau to grey and loses the lake edge.
    course = [entry[:] for entry in gameplay]
    course[4] = [4,6,4]
    course[7] = [3,5,3]
    course[9] = [2,3,1]
    course[13] = [0,4,6]
    palette = gameplay + course + [[0,0,0]]*16 + pal3
    cursor = shared['cursor_name'] & 2047
    buttons = track_preview_buttons()
    tracks = [dict(label=name.upper(), variant=name.lower()) for name in TRACKS]
    picker_layout = dict(rect=PICKER, tracks=tracks, rows=7, pitch=12,
                         list_left=60, list_top=78, list_right=248,
                         scroll_x=260, scroll_width=5, font=dict(widths=font[0], rows=font[1]))

    modes = []
    measures = []
    for name in (*TRACKS, 'Load Track'):
        picker = name == 'Load Track'
        variant = 'load-track' if picker else name.lower()
        base = 'default' if picker else variant
        source = REFERENCES/f'dos-{base}.png'
        raw = np.asarray(Image.open(source).convert('RGB'))
        if base == 'vancouvr':
            theme = THEMES[(DOS/'DEFAULT.RPL').read_bytes()[926]]
        else:
            theme = THEMES[(DOS/(base.upper()+'.TRK')).read_bytes()[900]]
        chrome = np.zeros((224, 320), np.uint8)
        title = "'" + base.upper() + "'"
        for line, y in [(title, 18)] + ([('FASTEST TIME', 30)] if base == 'default' else []):
            x = (320-text_width(font,line))//2
            text(chrome, font, line, x+1, y+1, PAPER)
            text(chrome, font, line, x, y, WHITE)
        if base == 'default':
            for label,x in [('Porsche/March INDY',120),('SV/INDY',224),('1:23.35',272)]:
                text(chrome, narrow, label, x, 42, PAPER)
        for bounds, labels in zip(buttons, [('More','Tracks'),('New/Edit','Tracks'),('Main Menu',)]):
            draw_button(chrome, font, bounds, labels)
        if picker:
            x,y,w,h = PICKER
            chrome[y:y+h, x:x+w] = PAPER
            dialog_outline(chrome, x+4, y+4, w-7, h-7, RED)
            chrome[72, x+5:x+w-4] = RED
            text(chrome, font, 'Load Track', x+12, y+9, WHITE)
        pool = Patterns()
        names = np.zeros((2,32,64), np.uint16)
        folder = horizon(theme, pool, names[1])
        pool.image(chrome, names[0], 3)
        static_count = len(pool.items) + 6  # Shared four cursor and two corner tiles.
        pool.image(scene_from_dos(raw, course), names[1], 1, *SLAB[:2])
        cursor_name = len(pool.items) | 0xe000
        pool.items.extend(bytes.fromhex(p) for p in shared['patterns'][cursor:cursor+4])
        corner_name = len(pool.items) | 0xe000
        pool.items.extend(tile(corner_pixels(p)) for p in (0,1))
        project = dict(format=FORMAT, menu_id='track-preview', variant=variant, width=320, height=224,
                       map_width=64, map_height=32, vscroll=0, shadow_highlight=False,
                       patterns=[p.hex() for p in pool.items], maps=names.reshape(2, -1).astype(int).tolist(),
                       palette_bands=[palette for _ in range(16)], operator_mask='0'*71680,
                       selection=0, cursor_name=cursor_name, corner_name=corner_name,
                       output_rgb_levels=rgb_levels(),
                       metadata=dict(runtime_preview_slab=SLAB, horizon_theme=theme,
                                     horizon_tile_source=str(folder.relative_to(ROOT)),
                                     kind='picker' if picker else 'track',
                                     vdp_scene='DOS 3D frame converted for the workshop only'))
        report,_ = compile_project(project)
        assert report['valid'], report['errors']
        (OUT/(variant+'.project.json')).write_text(json.dumps(project,separators=(',',':'))+'\n')
        Image.fromarray(composite(project)[0]).save(OUT/(variant+'.png'))
        dos = REFERENCES/'dos-load.png' if picker else source
        copyfile(dos, OUT/(variant+'.dos.png'))
        reference = np.zeros((224,320,3), np.uint8)
        reference[12:212] = np.asarray(Image.open(dos).convert('RGB'))
        Image.fromarray(reference).save(OUT/(variant+'.reference.png'))
        modes.append(dict(id=variant, label=name, png=variant+'.png',
                          reference=variant+'.reference.png', source=variant+'.dos.png'))
        measures.append(dict(variant=variant, static_patterns_including_ui_sprites=static_count,
                             editable_deduplicated_patterns=report['deduplicated_pattern_count']))

    selector = policy()
    selector.update(timing_mode='refresh',
                    refresh_rates=dict(ntsc=53693175/(3420*262), pal=53203424/(3420*313)),
                    phase_refreshes=dict(ntsc=18, pal=15))
    comparison = dict(menu_id='track-preview', default_mode='default', modes=modes,
                      buttons=buttons, previous=[2,0,1], next=[1,2,0],
                      navigation='horizontal', selector=selector, picker=picker_layout,
                      measurements=measures)
    (OUT/'comparison.json').write_text(json.dumps(comparison,indent=2)+'\n')
    for source,dest in [('menu_workshop.html','index.html'),('menu_workshop.js','workshop.js'),
                        ('menu_workshop_track.js','workshop-track.js')]:
        copyfile(ROOT/'tools'/source, WORKSHOP/dest)
    print(json.dumps(measures,indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--runtime-only', action='store_true', help='Refresh just the browser preview from the production layout')
    if not parser.parse_args().runtime_only:
        publish()
    publish_runtime_picker()
