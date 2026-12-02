"""Convert the authored replay workshop project to H32 VDP assets."""
import json
import struct

from portrait_codec import decode, encode, pack

from project_paths import ROOT

PROJECT = ROOT / 'cockpits/layouts/replay.cockpit'
BUTTONS = ('menu', 'camera', 'previous', 'stop', 'play', 'next', 'plus', 'minus')
DIRECTIONS = ('up', 'right', 'down', 'left')
MODES = ('car', 'heli', 'custom', 'tv')


def install(catalog):
    project = json.loads(PROJECT.read_text())
    art = project['replay']
    tiles = art['tiles']
    cells = project['cells']
    first_row = 21
    width, height = 32, 7
    assert project['width'] == width * 8 and project['height'] == 224
    assert project['view']['y'] + project['view']['h'] == first_row * 8
    assert all(timer['capacity'] == 7 and timer['y'] == 200 for timer in art['timers'])
    assert [timer['x'] for timer in art['timers']] == [96, 184]
    assert len({tile['code'] for tile in tiles}) == len(tiles)
    stock = {tile['code']: i for i, tile in enumerate(tiles)}
    base = [stock.get(cell['code'], 255) for cell in cells[first_row * width:]]
    assert len(base) == width * height
    assert all(cells[first_row * width+i] == tiles[tile] if tile != 255 else
               set(cells[first_row * width+i]['code']) == {'0'} for i, tile in enumerate(base))

    # Bank 0 belongs to the 3D world and horizon. Its authored black and white
    # have identical inks in bank 1, so the toolbar keeps the world palette.
    # The final eight internal pixels are clipped and clear. Their one
    # transparent pattern can follow the 608 visible tiles in each bank.
    view = project['view']
    assert view == {'x': 0, 'y': 16, 'w': 256, 'h': 152} and project['buffers'] == 2
    world_tiles = view['w'] * view['h'] // 64 + 1
    # The replay queue atomically replaces one horizon bank at its final
    # VBlank. The old second bank and the clipped world tails hold this atlas.
    ranges = [(world_tiles, 640 - world_tiles), (640 + world_tiles, 640 - world_tiles),
              (0xd300 // 32, 104), (0xa000 // 32, 16)]
    slots = [start + i for start, count in ranges for i in range(count)]
    patterns, indices, names = [], {}, []
    for tile in tiles:
        bank, code = tile['bank'], tile['code']
        if bank == 0:
            assert set(code) <= {'0', '1', '4'}
            assert project['palettes'][0][4] == project['palettes'][1][8]
            bank, code = 1, code.replace('4', '8')
        assert bank != 1 or 'f' not in code  # replay window border
        assert bank != 3 or 'e' not in code  # selector magenta
        rows = [code[i:i+8] for i in range(0, 64, 8)]
        code, h, v = min((''.join(row[::-1] if x else row for row in (rows[::-1] if y else rows)), x, y)
                         for x in (0, 1) for y in (0, 1))
        if code not in indices:
            indices[code] = len(patterns)
            patterns.append([int(code[i:i+4], 16) for i in range(0, 64, 4)])
        slot = slots[indices[code]]
        names.append(0x8000 | bank << 13 | (tile['h'] ^ h) << 11 | (tile['v'] ^ v) << 12 | slot)
    extra = slots[len(patterns):]
    assert len(extra) >= 7 and extra[:7] == list(range(extra[0], extra[0] + 7))
    blocks, offset = [], 0
    for start, capacity in ranges:
        count = min(capacity, len(patterns) - offset)
        if count:
            blocks.append([start, offset, count])
            offset += count

    def words(typ, name, values):
        return f'static const {typ} {name}[] = {{' + ','.join(map(str, values)) + '};'

    def matrix(typ, name, rows, size):
        body = '\n'.join('    {' + ','.join(map(str, row)) + '},' for row in rows)
        return f'static const {typ} {name}[][{size}] = {{\n{body}\n}};'

    def patch(pairs):
        assert all(0 <= cell < len(base) and 0 <= tile < len(tiles) for cell, tile in pairs)
        return [cell << 8 | tile for cell, tile in pairs]

    raw_atlas = pack([word for tile in patterns for word in tile])
    atlas = encode(raw_atlas)
    assert decode(atlas, len(raw_atlas) // 2) == raw_atlas
    assert len(raw_atlas) <= 608 * 32
    out = ['/* Generated from cockpits/layouts/replay.cockpit. */',
           *(f'#define REPLAY_VIEW_{key.upper()} {value}' for key, value in view.items()),
           f'#define REPLAY_ROW {first_row}',
           f'#define REPLAY_WORLD_TILES {world_tiles}',
           f'#define REPLAY_ART_EXTRA {extra[0]}',
           matrix('u16', 'replay_art_blocks', blocks, 3),
           words('u16', 'replay_art_names', names),
           f'#define REPLAY_ART_WORDS {len(raw_atlas) // 2}',
           words('u16', 'replay_art_packed', [n for n, in struct.iter_unpack('>H', atlas)]),
           words('u8', 'replay_art_base', base),
           matrix('u8', 'replay_hit', [art['buttons'][key] for key in BUTTONS], 4),
           words('u8', 'replay_seek', art['seek']),
           words('u8', 'replay_digit', [art['font'][c] for c in '0123456789:. '])]
    # Store VDP name spans for the camera strip so a live switch needs
    # four short transfers with no name reconstruction in the interrupt.
    camera_left, camera_top, camera_width, camera_height = 1, 2, 9, 4
    out += [f'#define REPLAY_CAMERA_LEFT {camera_left}',
            f'#define REPLAY_CAMERA_TOP {camera_top}',
            f'#define REPLAY_CAMERA_WIDTH {camera_width}',
            f'#define REPLAY_CAMERA_HEIGHT {camera_height}']
    for mode in MODES:
        overlay = dict(art['maps'][mode]['base'])
        assert all(camera_top <= cell // width < camera_top + camera_height and
                   camera_left <= cell % width < camera_left + camera_width for cell in overlay)
        strip = []
        for y in range(camera_top, camera_top + camera_height):
            first = y * width + camera_left
            strip.append([names[overlay.get(cell, base[cell])]
                          for cell in range(first, first + camera_width)])
        out.append(matrix('u16', f'replay_art_{mode}', strip, camera_width))
    for key in ('previous', 'stop', 'play', 'next'):
        pressed = art['maps']['car']['pressed'][key]
        assert all(art['maps'][mode]['pressed'][key] == pressed for mode in MODES)
        out.append(words('u16', f'replay_pressed_{key}', patch(pressed) + [65535]))
    sprite_keys = ('cursor', 'marker', *DIRECTIONS)
    assert all(len(art['sprites'][key]['tiles']) == 1 for key in sprite_keys)
    out.append(words('u8', 'replay_art_sprites', [art['sprites'][key]['tiles'][0] for key in sprite_keys]))
    masks = []
    for key in DIRECTIONS:
        m = art['masks'][key]
        assert m['w'] <= 32
        rows = [int(m['bits'][i:i+m['w']], 2) for i in range(0, len(m['bits']), m['w'])]
        assert len(rows) == m['h']
        out.append(words('u32', f'replay_mask_{key}', rows))
        s = art['sprites'][key]
        masks.append([m['x'], m['y'], m['w'], m['h'], s['x'], s['y']])
    out.append(matrix('u8', 'replay_direction', masks, 6))
    out.append(matrix('u16', 'replay_art_palette', [
        [(c & 7) << 9 | (c >> 3 & 7) << 5 | (c >> 6) << 1 for c in palette]
        for palette in project['palettes'][1:]], 16))
    (catalog / 'replay_art.h').write_text('\n'.join(out) + '\n')
