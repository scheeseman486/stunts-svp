"""Build two resident pattern banks and a stable map for 8-pixel strip tilts."""
import struct

COMMON_TILES = 81
BANK_TILES = 119
MAP_FIRST_ROW = 24
PATCH_FIRST_ROW = 40
PATCH_ROWS = 5
REFERENCE_PATCH_FIRST_ROW = 31
REFERENCE_PATCH_ROWS = 14


def tile_number(slot):
    if slot < 160:
        return 0x740 + slot
    if slot < 304:
        return 0x670 + slot - 160
    assert slot < 320
    return 0x500 + slot - 304


def generate(pixels, panorama_width=512, *, reference=False):
    first_row = REFERENCE_PATCH_FIRST_ROW if reference else PATCH_FIRST_ROW
    row_count = REFERENCE_PATCH_ROWS if reference else PATCH_ROWS
    canvas = [[13] * 512 for _ in range(64)] + pixels
    banks = []
    for delta in range(-3, 4):
        tiles = []
        for ty in range(40):
            for tx in range(64):
                tile = []
                for y in range(8):
                    sy = ty * 8 + y - (delta if tx & 1 else 0)
                    for x in range(0, 8, 2):
                        a, b = (canvas[sy][tx * 8 + x:tx * 8 + x + 2]
                                if 0 <= sy < 320 else [13 if sy < 0 else 10] * 2)
                        tile.append(a * 16 + b)
                tiles.append(bytes(tile))
        banks.append(tiles)
    sky, ground = bytes([0xdd] * 32), bytes([0xaa] * 32)
    signatures = set(zip(*banks)) | {(sky,) * 7, (ground,) * 7}
    common = [s for s in sorted(signatures) if len(set(s)) == 1]
    common.remove((sky,) * 7)
    common.remove((ground,) * 7)
    common = [(sky,) * 7, (ground,) * 7] + common
    varying = [s for s in sorted(signatures) if len(set(s)) != 1]
    assert len(common) <= COMMON_TILES, len(common)
    assert len(varying) <= BANK_TILES, len(varying)
    common_index = {s: i for i, s in enumerate(common)}
    varying_index = {s: i for i, s in enumerate(varying)}
    maps = []
    for bank in range(2):
        names = []
        for signature in zip(*banks):
            slot = (common_index[signature] if signature in common_index else
                    COMMON_TILES + bank * BANK_TILES + varying_index[signature])
            names.append(tile_number(slot))
        maps.append(names)
    for index, (a, b) in enumerate(zip(*maps)):
        if a != b:
            row = MAP_FIRST_ROW + index // 64
            assert first_row <= row < first_row + row_count, row
    # A 512px physical window follows a shorter, tile-pair-aligned panorama.
    # Store bounded ROM patches so VBlank never has to assemble a map in RAM.
    patches = []
    assert panorama_width % 16 == 0
    for origin in range(0, panorama_width, 16):
        for bank in range(2):
            for row in range(40):
                shifted = [maps[bank][row * 64 + ((x * 8 + origin) % panorama_width) // 8]
                           for x in range(64)]
                if first_row <= MAP_FIRST_ROW + row < first_row + row_count:
                    patches.extend(shifted)
                else:
                    # Omitted rows must equal initialization for EVERY origin
                    # and bank, including transitions from a different theme.
                    # Fail generation if future artwork needs a wider patch.
                    assert shifted == maps[0][row * 64:(row + 1) * 64], (
                        'Background patch omits a changing row', MAP_FIRST_ROW + row, origin, bank)
    return dict(common=b"".join(s[0] for s in common).ljust(COMMON_TILES * 32, b"\0"),
                banks=b"".join(b"".join(s[phase] for s in varying).ljust(BANK_TILES * 32, b"\0")
                               for phase in range(7)),
                maps=struct.pack(">5120H", *(maps[0] + maps[1])),
                patches=struct.pack(">" + str(len(patches)) + "H", *patches),
                counts=dict(common_tiles=len(common), mutable_tiles=len(varying),
                            resident_tiles=COMMON_TILES + 2 * BANK_TILES,
                            patch_first_row=first_row, patch_rows=row_count))
