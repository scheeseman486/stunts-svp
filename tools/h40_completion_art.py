"""Build the fixed sprite dialog for accelerated opponent completion."""

import re

import numpy as np

from cockpit_timer import glyphs as timer_glyphs
from editor_ui import dialog_outline
from main_menu_study import tile
from portrait_codec import encode
from portrait_study import load
from project_paths import ROOT


def install(put):
    _, _, fonts, _ = load()
    layout = {name: int(value) for name, value in re.findall(
        r'^#define UI_OPTIONS_(\w+) (\d+)$', (ROOT / 'src/ui_options_layout.h').read_text(), re.M)}
    width, height, left, top = 208, 48, 56, 88
    paper, border, white = 1, 5, 15
    image = np.full((height, width), paper, np.uint8)
    dialog_outline(image, 2, 2, width - 4, height - 4, border)

    def caption(canvas, text, y, font, x=None):
        advances, glyphs = fonts[font]
        if x is None:
            x = (canvas.shape[1] - sum(advances[ord(ch)] for ch in text)) // 2
        for ch in text:
            for row, bits in enumerate(glyphs[ord(ch)]):
                for col in range(8):
                    if bits & (0x80 >> col):
                        canvas[y + row, x + col] = white
            x += advances[ord(ch)]

    title_y = layout['TITLE_Y']
    footer_y = height - layout['FOOTER_INSET']
    caption(image, 'Calculating Opponent Time', title_y, 'FONTDEF')
    caption(image, 'B: Skip', footer_y, 'FONTN', x=layout['TEXT_X'])

    # These two ranges are outside selector bank zero and both name tables.
    top_base, bottom_base = 0xd000 // 32, 0xa000 // 32
    patterns = bytearray()
    sprites = []
    for y, h, base in ((0, 32, top_base), (32, 16, bottom_base)):
        first = len(patterns)
        chunks = {}
        for x in range(0, width, 32):
            w = min(width - x, 32)
            chunk = b''.join(tile(image[yy:yy+8, xx:xx+8])
                             for xx in range(x, x+w, 8) for yy in range(y, y+h, 8))
            if chunk not in chunks:
                chunks[chunk] = base + (len(patterns) - first) // 32
                patterns.extend(chunk)
            shape = ((w // 8 - 1) << 10) | ((h // 8 - 1) << 8)
            sprites.append((128 + top + y, shape, 0xc000 | chunks[chunk], 128 + left + x))

    digits = bottom_base + (len(patterns) - first) // 32
    bearings = []
    advance = 6
    for rows in timer_glyphs(ROOT, '0123456789:.'):
        pixels = (np.array(rows)[:, None] & (0x80 >> np.arange(8))) != 0
        columns = np.flatnonzero(pixels.any(axis=0))
        assert columns[-1] < advance
        bearings.append((columns[0], columns[-1] + 1))
        patterns.extend(tile(np.where(pixels, white, 0).astype(np.uint8)))
    assert first <= 0x1000 and len(patterns) - first <= 0xb0c0 - 0xa000
    assert len(sprites) + 9 <= 80 and width + 7*advance + 8 + 16 <= 320
    sat = ','.join(str(word) for i, (y, shape, name, x) in enumerate(sprites)
                   for word in (y, shape | (i + 10 if i + 1 < len(sprites) else 0), name, x))
    address = put('completion_dialog', encode(bytes(patterns)))
    return [
        f'#define COMPLETION_DIALOG_ART ((const u16 *){address:#x}UL)',
        f'#define COMPLETION_DIALOG_WORDS {len(patterns) // 2}',
        f'#define COMPLETION_DIALOG_TOP_BASE {top_base}',
        f'#define COMPLETION_DIALOG_BOTTOM_BASE {bottom_base}',
        f'#define COMPLETION_DIALOG_TOP_WORDS {first // 2}',
        f'#define COMPLETION_CLOCK_BASE {digits}',
        f'#define COMPLETION_CLOCK_Y {top + (title_y + footer_y) // 2}',
        f'#define COMPLETION_CLOCK_CENTER {left + width // 2}',
        f'#define COMPLETION_CLOCK_ADVANCE {advance}',
        'static const u8 completion_digit_left[]={' + ','.join(str(a) for a, _ in bearings) + '};',
        'static const u8 completion_digit_right[]={' + ','.join(str(b) for _, b in bearings) + '};',
        'static const u16 completion_dialog_sat[]={' + sat + '};',
    ]
