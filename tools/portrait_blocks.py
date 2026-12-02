"""Regenerable looser portrait blocks and reversible storage filters.

All fitting is offline. The target reads MSB-first fields and the same four
block modes for key/delta poses. Every pose references the decoded key directly.
"""
import json
import struct
from collections import Counter
import numpy as np
from portrait_codec import encode, decode, pack
from project_paths import GENERATED


def compressed(raw):
    raw += bytes(len(raw) & 1)
    result = encode(raw)
    assert decode(result, len(raw) // 2) == raw
    return result, len(raw) // 2


def bitpack(values, count):
    a = np.asarray(values, np.uint8).ravel()
    return np.packbits(((a[:, None] >> np.arange(count - 1, -1, -1)) & 1).ravel()).tobytes()


def unpack(data, count, bits):
    values = np.unpackbits(np.frombuffer(data, np.uint8))[:count * bits].reshape(count, bits)
    return (values * (1 << np.arange(bits - 1, -1, -1))).sum(1).astype(np.uint8)


def fit(scene, variant, raw):
    from portrait_test_assets import source_indices, tile_pool
    pixels = source_indices(raw, variant['patterns'], scene['tw'], scene['th'], variant['poses'])
    lookup = np.zeros((scene['th'], 31, 3), np.int16)
    forbidden = np.full(scene['th'], -1, np.int16)
    palettes = np.array([[[c >> 1 & 7, c >> 5 & 7, c >> 9 & 7] for c in band]
                         for band in variant['palettes']], np.int16)
    for y in range(scene['th']):
        band = min(y // 16, len(palettes) - 1)
        cram = palettes[band].copy()
        if variant['budget'] == 4 and y % 16 == 15 and band + 1 < len(palettes):
            old, nxt = variant['palettes'][band:band + 2]
            changed = [i for i, (a, b) in enumerate(zip(old, nxt)) if a != b]
            first = min(min(changed) if changed else 0, 28)
            if first % 16 and old[first] != nxt[first]:
                cram[first] = palettes[band + 1, first]
                forbidden[y] = (first // 16) * 15 + first % 16
        lookup[y, 1:16], lookup[y, 16:] = cram[1:16], cram[17:32]
    rgb = np.stack([lookup[np.arange(scene['th'])[:, None], pose] for pose in pixels])
    cost = ((rgb[:, None].astype(np.int32) - rgb[None, :]) ** 2).sum((2, 3, 4))
    key = int(cost.sum(1).argmin())
    output = pixels.copy()
    for f in range(len(pixels)):
        if f == key:
            continue
        for y in range(0, scene['th'], 4):
            for x in range(0, scene['tw'], 4):
                target = pixels[f, y:y + 4, x:x + 4]
                delta = rgb[f, y:y + 4, x:x + 4] - rgb[key, y:y + 4, x:x + 4]
                if (delta.astype(np.int32) ** 2).mean() <= .5 and np.abs(delta).max() <= 2:
                    output[f, y:y + 4, x:x + 4] = pixels[key, y:y + 4, x:x + 4]
                    continue
                colours = np.unique(target)
                desired = rgb[f, y:y + 4, x:x + 4].reshape(16, 3)
                rows = np.repeat(np.arange(y, y + 4), 4)
                options = lookup[rows[:, None], colours[None, :]]
                errors = ((options - desired[:, None, :]).astype(np.int32) ** 2).sum(-1)
                pair_cost = np.minimum(errors[:, :, None], errors[:, None, :]).sum(0)
                a, b = np.unravel_index(pair_cost.argmin(), pair_cost.shape)
                values = colours[np.where(errors[:, b] < errors[:, a], b, a)].reshape(4, 4)
                delta = lookup[np.arange(y, y + 4)[:, None], values] - rgb[f, y:y + 4, x:x + 4]
                allowed = not np.any(values == forbidden[y:y + 4, None])
                if allowed and (delta.astype(np.int32) ** 2).mean() <= .5 and np.abs(delta).max() <= 2:
                    output[f, y:y + 4, x:x + 4] = values
    assert not np.any(output == forbidden[None, :, None]), 'IRQ4 reserved scanline colour'
    reconstructed = np.stack([lookup[np.arange(scene['th'])[:, None], pose] for pose in output])
    error = reconstructed.astype(np.int32) - rgb
    assert np.abs(error).max() <= 2
    block_error = (error ** 2).reshape(len(pixels), scene['th'] // 4, 4, scene['tw'] // 4, 4, 3).mean((2, 4, 5))
    assert block_error.max() <= .5
    planes = [[(np.where((p > b * 15) & (p <= (b + 1) * 15), p - b * 15, 0).astype(np.uint8), b)
               for b in range(2)] for p in output]
    patterns, maps = tile_pool(planes)
    return output, key, patterns + pack([n for names in maps for n in names])


def pose_record(pixels, key, reference):
    modes, literals = [], bytearray()
    for y in range(0, pixels.shape[0], 4):
        for x in range(0, pixels.shape[1], 4):
            block = pixels[y:y + 4, x:x + 4]
            colours = np.unique(block)
            if reference is not None and np.array_equal(block, reference[y:y + 4, x:x + 4]):
                modes.append(0)
            elif len(colours) == 1:
                modes.append(1); literals.append(int(colours[0]))
            elif len(colours) == 2:
                modes.append(2); literals.extend(colours.tobytes())
                literals.extend(np.packbits((block.ravel() == colours[1]).astype(np.uint8)).tobytes())
            else:
                modes.append(3); literals.extend(bitpack(block, 5))
    raw = bitpack(modes, 2) + literals
    return raw


def check_pose(raw, shape, reference):
    h, w = shape; count = h * w // 16; flags = (count * 2 + 7) // 8
    modes = unpack(raw[:flags], count, 2); at = flags
    output = np.zeros(shape, np.uint8) if reference is None else reference.copy()
    for i, mode in enumerate(modes):
        y, x = i // (w // 4) * 4, i % (w // 4) * 4
        if mode == 0:
            assert reference is not None; continue
        if mode == 1:
            values = np.full((4, 4), raw[at], np.uint8); at += 1
        elif mode == 2:
            a, b = raw[at:at + 2]; mask = unpack(raw[at + 2:at + 4], 16, 1)
            values = np.where(mask, b, a).astype(np.uint8).reshape(4, 4); at += 4
        else:
            values = unpack(raw[at:at + 10], 16, 5).reshape(4, 4); at += 10
        output[y:y + 4, x:x + 4] = values
    assert at == len(raw)
    return output


def prepare(catalog):
    """Rewrite only generated target assets; source captures remain untouched."""
    out = GENERATED / 'portrait-test'; frequency = Counter(); ids = {}; frame_sets = []
    ui_atlas = bytearray()
    # UI atlas ordinal == global ID: no extra atlas-to-cache identity table.
    for scene in catalog['scenes']:
        directory = out / scene['id']; raw = (directory / 'ui.raw').read_bytes()
        for i in range(scene['ui_patterns']):
            tile = raw[i * 32:i * 32 + 32]
            if tile not in ids:
                ids[tile] = len(ids); ui_atlas.extend(tile)
    catalog['ui_atlas'] = []
    offsets = []; tiles = bytearray()
    for at in range(0, len(ui_atlas), 32):
        values = struct.unpack('>16H', ui_atlas[at:at + 32])
        mask = 0; literals = []
        for i, value in enumerate(values):
            if value != (values[i - 2] if i >= 2 else 0):
                mask |= 1 << (15 - i); literals.append(value)
        offsets.append(len(ui_atlas) // 32 + len(tiles) // 2)
        tiles.extend(pack([mask] + literals))
        source = iter(literals); restored = []
        for i in range(16):
            restored.append(next(source) if mask & (1 << (15 - i)) else restored[i - 2] if i >= 2 else 0)
        assert restored == list(values)
    random_atlas = pack(offsets) + tiles
    assert len(random_atlas) <= 0x20000
    for tile, offset in enumerate(offsets):
        at = offset * 2; mask = struct.unpack_from('>H', random_atlas, at)[0]; at += 2; values = []
        for i in range(16):
            if mask & (1 << (15 - i)):
                value = struct.unpack_from('>H', random_atlas, at)[0]; at += 2
            else: value = values[i - 2] if i >= 2 else 0
            values.append(value)
        assert pack(values) == ui_atlas[tile * 32:tile * 32 + 32]
        assert at == (offsets[tile + 1] * 2 if tile + 1 < len(offsets) else len(random_atlas))
    (out / 'ui-atlas.tiles').write_bytes(random_atlas)
    (out / 'ui-atlas.raw').write_bytes(ui_atlas)
    catalog['ui_random_patterns'] = len(ui_atlas) // 32
    for at in range(0, len(ui_atlas), 4096):
        raw = bytes(ui_atlas[at:at + 4096]); packed, count = compressed(raw)
        tag = f'ui-atlas-{at // 4096:02d}'
        (out / (tag + '.raw')).write_bytes(raw); (out / (tag + '.wzc')).write_bytes(packed)
        catalog['ui_atlas'].append(dict(tag=tag, packed_words=len(packed) // 2, words=count))
    for scene in catalog['scenes']:
        directory = out / scene['id']; raw = (directory / 'ui.raw').read_bytes()
        ui_ids = [ids[raw[i * 32:i * 32 + 32]] for i in range(scene['ui_patterns'])]
        # Sorting local tiles by atlas ID makes each chunk a contiguous gather.
        # It needs only (chunk, first local tile, count), rather than rescanning
        # every local tile for every chunk. VDP pixels/attributes are unchanged.
        order = sorted(range(len(ui_ids)), key=ui_ids.__getitem__)
        inverse = {old: new for new, old in enumerate(order)}
        names = np.frombuffer(raw[scene['ui_patterns'] * 32:scene['ui_patterns'] * 32 + 8192], '>u2')
        mapped = [(int(n) & ~2047) | inverse[int(n) & 2047] for n in names]
        raw = b''.join(raw[i * 32:i * 32 + 32] for i in order) + pack(mapped) + raw[scene['ui_patterns'] * 32 + 8192:]
        (directory / 'ui.raw').write_bytes(raw)
        ui_ids = [ui_ids[i] for i in order]
        (directory / 'ui.ids').write_bytes(pack(ui_ids)); frequency.update(set(ui_ids) - {0})
        scene['ui_chunks'] = []
        for chunk in sorted({i // 128 for i in ui_ids}):
            local = [i for i, gid in enumerate(ui_ids) if gid // 128 == chunk]
            assert local == list(range(local[0], local[0] + len(local)))
            scene['ui_chunks'].append([chunk, local[0], len(local)])
        maps = raw[scene['ui_patterns'] * 32:]; packed, count = compressed(maps)
        (directory / 'ui.maps.raw').write_bytes(maps); (directory / 'ui.maps.wzc').write_bytes(packed)
        scene['ui_packed_words'] = len(packed) // 2
        for variant in scene['variants']:
            tag = variant['tag']; original = (directory / (tag + '.raw')).read_bytes()
            pixels, key, raw = fit(scene, variant, original)
            variant['fitting_key'] = key
            def storage_cost(reference):
                key_blocks = compressed(pose_record(pixels[reference], reference, None))[0]
                key_pixels = compressed(bitpack(pixels[reference], 5))[0]
                return min(len(key_blocks), len(key_pixels)) + sum(
                    len(compressed(pose_record(frame, reference, pixels[reference]))[0])
                    for pose, frame in enumerate(pixels) if pose != reference)
            # Keep the already fitted pixels. A first-pose reference avoids a
            # second cold reconstruction, with an explicit <=1 KiB/clip cost.
            variant['first_key_cost_bytes'] = storage_cost(0) - storage_cost(key) if key else 0
            if key and variant['first_key_cost_bytes'] <= 1024:
                key = 0
            variant['words'], variant['patterns'] = len(raw) // 2, (len(raw) - variant['poses'] * scene['tw'] // 8 * (scene['th'] // 8) * 4) // 32
            variant['key'] = key; variant['blocks'] = []
            variant['intro'] = key != 0
            intro_blocks = pose_record(pixels[0], 0, None)
            intro_block_size = len(compressed(intro_blocks)[0])
            intro_pixels_size = len(compressed(bitpack(pixels[0], 5))[0])
            variant['intro_raw'] = intro_pixels_size < intro_block_size
            key_blocks = pose_record(pixels[key], key, None)
            a, _ = compressed(key_blocks); b, _ = compressed(bitpack(pixels[key], 5))
            variant['key_raw'] = len(b) < len(a)
            for pose, frame in enumerate(pixels):
                independent = pose == key or (pose == 0 and variant['intro'])
                raw_pose = variant['key_raw'] if pose == key else variant['intro_raw']
                if independent and raw_pose:
                    payload = bitpack(frame, 5); restored = unpack(payload, frame.size, 5).reshape(frame.shape)
                else:
                    payload = pose_record(frame, key, None if independent else pixels[key])
                    restored = check_pose(payload, frame.shape, None if independent else pixels[key])
                assert np.array_equal(restored, frame)
                packed, count = compressed(payload); name = f'{tag}.pose-{pose}'
                assert count + 16 <= 0x1400, 'Block payload overlaps the upload stage'
                (directory / (name + '.raw')).write_bytes(payload); (directory / (name + '.wzc')).write_bytes(packed)
                variant['blocks'].append(dict(tag=name, packed_words=len(packed) // 2, words=count))
            (directory / (tag + '.raw')).write_bytes(raw)
            map_raw = raw[variant['patterns'] * 32:]; packed, count = compressed(map_raw)
            (directory / (tag + '.maps.raw')).write_bytes(map_raw); (directory / (tag + '.maps.wzc')).write_bytes(packed)
            variant['packed_words'] = len(packed) // 2
            local = []
            for at in range(0, variant['patterns'] * 32, 32):
                tile = raw[at:at + 32]
                if tile not in ids: ids[tile] = len(ids)
                local.append(ids[tile])
            masks = [0] * len(local)
            for pose, names in enumerate(np.frombuffer(map_raw, '>u2').reshape(variant['poses'], -1)):
                live = set()
                for name in names: masks[int(name) & 2047] |= 1 << pose; live.add(local[int(name) & 2047])
                frame_sets.append(set(ui_ids) | live)
            (directory / (tag + '.ids')).write_bytes(pack(local)); (directory / (tag + '.masks')).write_bytes(pack(masks))
            deltas = [local[0]] + [(b - a) & 65535 for a, b in zip(local, local[1:])]
            packed, _ = compressed(pack(deltas + masks)); (directory / (tag + '.meta.wzc')).write_bytes(packed)
            variant['meta_packed_words'] = len(packed) // 2
            assert scene['tw'] * scene['th'] // 2 <= 0x1800, 'Packed key overlaps metadata'
            assert 0x1800 + len(local) * 2 + 16 <= 0x2800, 'Metadata overlaps quadrant ledger'
            patches = list(variant['palettes'][0])
            for old, nxt in zip(variant['palettes'], variant['palettes'][1:]):
                changed = [i for i, (a, b) in enumerate(zip(old, nxt)) if a != b]
                first = min(min(changed) if changed else 0, 32 - variant['budget'])
                assert all(first <= i < first + variant['budget'] for i in changed)
                patches += [first] + nxt[first:first + variant['budget']]
            variant['palette_patches'] = patches
        (directory / 'scene.json').write_text(json.dumps(scene, indent=2) + '\n')
    common = sorted(sorted(frequency, key=lambda i: (-frequency[i], i))[:112])
    by_id = {v: k for k, v in ids.items()}
    (out / 'common.ids').write_bytes(pack(common)); (out / 'common.raw').write_bytes(b''.join(by_id[i] for i in common))
    catalog.update(global_patterns=len(ids), max_pair_patterns=max(len(a | b) for i, a in enumerate(frame_sets) for b in frame_sets[i:]),
                   max_dynamic_pair_patterns=max(len((a | b) - set(common)) for i, a in enumerate(frame_sets) for b in frame_sets[i:]),
                   block_profile='looser-4x4-mse0.5-peak2')
    assert len(ids) < 65536 and catalog['max_dynamic_pair_patterns'] <= catalog['cache_capacity']
    (out / 'catalog.json').write_text(json.dumps(catalog, indent=2) + '\n')
    return catalog
