"""Bake the pause and replay windows using the proportional Options fonts."""
import re
import struct

from project_paths import ROOT
from ui_prompt_art import prompt_labels


def bake(fonts, advances):
    layout = {key: int(value) for key, value in re.findall(
        r'^#define UI_OPTIONS_(\w+) (\d+)$', (ROOT / 'src/ui_options_layout.h').read_text(), re.M)}
    width = layout['PANEL_WIDTH']
    pause = ('Restart Driving', 'Camera', 'Replay', 'Main Menu')
    camera = ('Dashboard', 'Hood', 'Behind')
    replay = ('Save Replay', 'Return to Evaluation', 'Practice Driving', 'Main Menu')
    prompts = prompt_labels()
    confirm = (prompts['NO'], prompts['YES'])
    close = (prompts['CLOSE'],)
    pages = (
        ('PAUSE_ROOT', 'Paused', pause, None, None),
        ('PAUSE_ROOT_DISABLED', 'Paused', pause, 2, None),
        ('PAUSE_CAMERA', 'Camera', camera, None, None),
        ('PAUSE_CAMERA_DISABLED', 'Camera', camera, 0, None),
        ('REPLAY_ROOT', 'Replay Menu', (replay[0], *replay[2:]), None, None),
        ('REPLAY_EVALUATION', 'Replay Menu', replay, None, None),
        ('REPLAY_OVERWRITE', 'Overwrite Replay?', confirm, None, 'Previously saved replay will be erased.'),
        ('REPLAY_LEAVE', 'Leave without Saving?', confirm, None, 'Current replay will be lost.'),
        ('REPLAY_SAVED', 'Replay Saved', close, None, ''),
        ('REPLAY_TRACK_FIRST', 'Save Track First', close, None, ''),
        ('REPLAY_FAILED', 'Save Failed', close, None, ''),
    )
    footer_extra = layout['ROW']
    full_height = (layout['PADDING'] + layout['ROW'] * len(pause) + footer_extra + 15) // 16 * 16
    atlases, first, maps, bottoms, heights = [], [], [], [], []

    def caption(canvas, label, x, y, ink, font=0):
        for char in label:
            code = ord(char)
            for row, bits in enumerate(fonts[font][code]):
                for col in range(8):
                    if bits & (128 >> col):
                        canvas[y + row][x + col] = ink
            x += advances[font][code]

    for key, title, labels, disabled, message in pages:
        dialog = message is not None
        height = layout['PADDING'] + layout['ROW'] * len(labels) + footer_extra
        replay = key.startswith('REPLAY_')
        footers = labels if dialog else (prompts['SELECT'], prompts['RESUME' if key.startswith('PAUSE_ROOT') else 'BACK'])
        if dialog:
            height = 64 if message else 48
        elif not replay:
            height = (height + 7) // 8 * 8
        heights.append(height)
        inset = (full_height - height) // 16
        white = 8 if replay else 15
        border = layout['REPLAY_BORDER_INK' if replay else 'PAUSE_BORDER_INK']
        first.append(len(maps))
        # Every focus position uses the same atlas. Only tilemap names change.
        tiles = {}
        for variant in range(1+len(footers) if dialog else len(labels)*2):
            focus,hover=(0,variant) if dialog else (variant//2,2*(variant%2))
            canvas = [[1] * width for _ in range(height)]
            rim = 2
            canvas[rim][rim:-rim] = [border] * (width - 2 * rim)
            canvas[-1 - rim][rim:-rim] = [border] * (width - 2 * rim)
            for row in canvas[rim:-rim]:
                row[rim] = row[-1 - rim] = border
            left = layout['TEXT_X']
            caption(canvas, title, left, layout['TITLE_Y'], white)
            if message:
                caption(canvas, message, left, 26, white, 1)
            def choice(label,x,y,font,ink,selected):
                if selected and ink == white:
                    ink = 1
                    label_width = sum(advances[font][ord(ch)] for ch in label)
                    for row in canvas[y:y + 8]:
                        row[x:x+label_width] = [white] * label_width
                caption(canvas,label,x,y,ink,font)
            if not dialog:
                for pos, label in enumerate(labels):
                    y = layout['FIRST_Y'] + layout['ROW'] * pos
                    choice(label,left,y,0,2 if pos == disabled else white,focus == pos)
            for pos,label in enumerate(footers):
                x = left + pos*layout['FOOTER_SECOND_X']
                y = height-layout['FOOTER_INSET']
                choice(label,x,y,1,white,hover == pos+1)
            names = [[65535] * (width // 8) for _ in range(full_height // 8)]
            for y in range(0, height // 8 * 8, 8):
                for x in range(0, width, 8):
                    tile = bytes(canvas[y+dy][x+dx] * 16 + canvas[y+dy][x+dx+1]
                                 for dy in range(8) for dx in range(0, 8, 2))
                    palette = 0x2000
                    if not replay and (y in (0, height - 8) or x in (0, width - 8)):
                        # The border uses scene black and red, leaving the
                        # separate cockpit palette available to the text.
                        assert all((byte >> 4) in (1, border) and (byte & 15) in (1, border)
                                   for byte in tile)
                        palette = 0
                    names[inset+y//8][x//8] = palette | tiles.setdefault(tile, len(tiles))
            maps.append(names)
        atlas = list(tiles)
        if height % 8:
            # Sprite pixels outside the partial tile row stay transparent,
            # revealing the replay raster beneath the exact panel edge.
            bottoms.append(len(tiles))
            strip = canvas[-(height % 8):] + [[0] * width for _ in range(8 - height % 8)]
            assert not any(8 in row for row in strip)
            for start in (0, 32, width - 32):
                for x in range(start, start + 32, 8):
                    atlas.append(bytes(row[x+dx] * 16 + row[x+dx+1]
                                       for row in strip for dx in range(0, 8, 2)))
        else:
            bottoms.append(65535)
        atlases.append(atlas)

    patterns, spans = share_atlases(atlases, first, maps, bottoms)

    words = [word for word, in struct.iter_unpack('>H', b''.join(patterns))]
    return words, spans, first, maps, bottoms, heights, [page[0] for page in pages]


def share_atlases(atlases, first, maps, bottoms):
    # Put two windows' common tiles at the join so each still uploads one
    # contiguous span of exactly its original size. Partial-row sprite
    # strips stay together in the exclusive part of their window.
    pairs = ((0, 1), (2, 3), (4, 5), (6, 7), (8,), (9, 10))
    storage = []
    spans = [None] * len(atlases)
    alternate_offsets = []

    def store(group, ordered, start):
        original = atlases[group]
        count = min(bottoms[group], len(original))
        positions = {tile: index for index, tile in enumerate(ordered)
                     if tile in original[:count]}
        end = first[group + 1] if group + 1 < len(first) else len(maps)
        for page in maps[first[group]:end]:
            for row in page:
                for x, name in enumerate(row):
                    if name != 65535:
                        index = positions[original[name & 2047]]
                        assert ordered[index] == original[name & 2047]
                        row[x] = (name & ~2047) | index
        if count < len(original):
            strip = original[count:]
            bottoms[group] = next(index for index in range(len(ordered) - len(strip) + 1)
                                  if ordered[index:index + len(strip)] == strip)
        assert len(ordered) == len(original)
        spans[group] = [start * 16, start * 16, len(ordered) * 32]

    for pair in pairs:
        left = pair[0]
        start = len(storage)
        if len(pair) == 1:
            storage.extend(atlases[left])
            store(left, atlases[left], start)
            continue
        right = pair[1]
        a, b = (atlases[group][:bottoms[group]] for group in pair)
        other = set(b)
        shared = [tile for tile in a if tile in other]
        common = set(shared)
        left_only = [tile for tile in a if tile not in common] + atlases[left][bottoms[left]:]
        right_only = [tile for tile in b if tile not in common] + atlases[right][bottoms[right]:]
        packed = left_only + shared + right_only
        store(left, packed[:len(atlases[left])], start)
        store(right, packed[len(left_only):], start + len(left_only))
        storage.extend(packed)
        if right < 4:
            alternate_offsets.append((pair, start, len(packed)))

    for pair, start, count in alternate_offsets:
        offset = len(storage) - start
        for group in pair:
            spans[group][1] += offset * 16
        for tile in storage[start:start + count]:
            storage.append(bytes((13 if b >> 4 == 15 else b >> 4) * 16 +
                                 (13 if b & 15 == 15 else b & 15) for b in tile))
    return storage, spans
