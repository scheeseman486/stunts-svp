"""Bake dimmed substitutes for the VDP's fixed-brightness highlight operator."""
from collections import defaultdict

from menu_workshop_assets import composite, unpack
from portrait_codec import pack


def effect_words(project, sprites, read_tile, cursor_inks=(2,3)):
    _, maps, palettes, mask = unpack(project)
    _, indices = composite(project)
    shade_inks = palettes[0, 48:64]
    assert all((row[48:64] == shade_inks).all() for row in palettes)
    assert 56 not in indices, 'Fade ink must not recolour a background tile'
    pixels = defaultdict(list)
    originals = {}
    scroll = project['vscroll']
    for y, size, name, x in sprites:
        left, top = (x & 511) - 128, (y & 511) - 128
        width, height = ((size >> 10 & 3) + 1) * 8, ((size >> 8 & 3) + 1) * 8
        for dy in range(height):
            sy = top + dy
            if not 0 <= sy < 224:
                continue
            row = (sy + scroll) & 255
            py = height - 1 - dy if name & 0x1000 else dy
            for dx in range(width):
                sx = left + dx
                if not 0 <= sx < 320 or mask[sy, sx] != 14:
                    continue
                px = width - 1 - dx if name & 0x800 else dx
                tile = (name & 2047) + (px // 8) * (height // 8) + py // 8
                offset = (py & 7) * 2 + (px & 7) // 4
                address = tile * 32 + offset * 2
                shift = (3 - px % 4) * 4
                raw = read_tile(tile)
                word = int.from_bytes(raw[offset * 2:offset * 2 + 2], 'big')
                assert (word >> shift) & 15 == 14
                originals[address] = word
                color = palettes[row // 16, indices[sy, sx]]
                high = (int(maps[0, row // 8, sx // 8]) | int(maps[1, row // 8, sx // 8])) & 0x8000
                pixels[address, shift].append(tuple(int(v) + 7 if high else int(v) * 2 for v in color))

    changed = {address: [word] * 4 for address, word in originals.items()}
    for (address, shift), full in pixels.items():
        limit = tuple(min(values) for values in zip(*full))
        for level in (1, 2, 3):
            candidates = {
                ink: tuple(max(0, int(v) - level) * 2 for v in shade_inks[ink])
                for ink in range(1, 14) if ink not in cursor_inks
            }
            candidates[8] = (2 * (5 - level),) * 3
            def cost(ink):
                color = candidates[ink]
                return sum((actual - max(0, v - 2 * level)) ** 2
                           for sample in full for actual, v in zip(color, sample))
            chosen = min((ink for ink, rgb in candidates.items()
                          if all(v <= ceiling for v, ceiling in zip(rgb, limit))), key=cost)
            limit = candidates[chosen]
            changed[address][level] &= ~(15 << shift)
            changed[address][level] |= chosen << shift
    # Merge small gaps to keep DMA setup inside the physical blank.
    # Unchanged intervening tiles are copied byte for byte.
    runs = []
    for tile in sorted({address // 32 for address in changed}):
        if runs and tile <= runs[-1][1] + 4:
            runs[-1] = runs[-1][0], tile
        else:
            runs.append((tile, tile))
    assert len(runs) <= 10
    assert sum((last + 1 - first) * 32 + 4 for first, last in runs) + 2 <= 3600
    offsets, data = [], []
    for level in range(4):
        offsets.append(4 + len(data))
        data.append(len(runs))
        for first, last in runs:
            data.extend((first * 32, (last + 1 - first) * 32))
            for tile in range(first, last + 1):
                raw = read_tile(tile)
                for offset in range(0, 32, 2):
                    address = tile * 32 + offset
                    word = int.from_bytes(raw[offset:offset + 2], 'big')
                    data.append(changed[address][level] if address in changed else word)
    return pack(offsets + data)
