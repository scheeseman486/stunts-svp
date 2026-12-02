#!/usr/bin/env python3
"""Offline DOS portrait/H40 study. Does not build or modify a playable ROM.

Render only original asset pixels, through the project-renderer privacy gate.
Fixed palettes across all poses prevent temporal palette shimmer. Raster mode
uses two dynamic CRAM banks per 16-line band; the other two banks stay reserved.
"""
import hashlib
import json
import math
import random
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from capture_policy import run_capture
from dos_font import decode as font_decode
from export_cockpits import decode as shape_decode
from inspect_assets import resources
from portrait_codec import encode, decode, pack, words
from project_paths import ROOT, ARTIFACTS

OUT = ARTIFACTS / 'evidence/portrait-codec'
MODES = [('one-plane', 1, 0, 0), ('two-plane', 2, 0, 0),
         ('two-plane-raster16', 2, 16, 30), ('two-plane-raster16-sparse4', 2, 16, 4)]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load():
    names = ['SDMAIN.PVS', 'SDOSEL.PVS', 'MISC.PRE']
    names += [f'OPP{i}.PRE' for i in range(1, 7)]
    names += [f'OPP{i}{suffix}.PVS' for i in range(1, 7) for suffix in ('WIN', 'LOSE')]
    collections, hashes = {}, {}
    with zipfile.ZipFile(ROOT / 'DOS/STUNTS11.zip') as archive, tempfile.TemporaryDirectory() as folder:
        for name in names:
            data = archive.read(name)
            hashes[name] = sha(data)
            a, b = Path(folder) / name, Path(folder) / 'unpacked'
            a.write_bytes(data)
            subprocess.run([ROOT / 'third_party/stunpack/src/stunpack', '-q', '-f', 'dsi', a, b], check=True)
            collections[name] = dict(resources(b.read_bytes()))
        font = {name: font_decode(archive.read(name + '.FNT')) for name in ('FONTDEF', 'FONTN')}
    palette = np.frombuffer(collections['SDMAIN.PVS']['!pal'][16:], np.uint8).reshape(256, 3)
    palette = np.rint(palette.astype(float) * 255 / 63).astype(np.uint8)
    return collections, palette, font, hashes


def convert(frames, planes, band_rows, updates=0, initial_palette=None, contiguous_updates=False):
    height = math.ceil(max(p.shape[0] for p in frames) / 8) * 8
    width = math.ceil(max(p.shape[1] for p in frames) / 8) * 8
    source = np.zeros((len(frames), height, width, 3), np.uint8)
    valid = np.zeros(source.shape[:-1], bool)
    for i, frame in enumerate(frames):
        source[i, :frame.shape[0], :frame.shape[1]] = frame
        valid[i, :frame.shape[0], :frame.shape[1]] = True
    # First round to the actual RGB3 lattice. Quantization is lossy; codec isn't.
    rgb3 = np.rint(source.astype(float) * 7 / 255).astype(np.uint8)
    band_rows = band_rows or height
    indices = np.zeros(source.shape[:-1], np.uint8)
    output = np.zeros_like(source)
    palettes = []
    previous = None
    error = 0.0
    for y in range(0, height, band_rows):
        part = rgb3[:, y:y + band_rows]
        mask = valid[:, y:y + band_rows]
        samples = part[mask]
        colors = planes * 15
        # Median-cut determines the fixed clip/band palette, followed by exact
        # nearest-colour assignment on the hardware lattice, with black free.
        training = Image.fromarray((samples.reshape(1, -1, 3) * 36).astype(np.uint8))
        quantized = training.quantize(colors=colors, method=Image.Quantize.MEDIANCUT)
        entries = quantized.getpalette()[:colors * 3]
        entries += [0] * (colors * 3 - len(entries))
        centers = np.array(entries, np.uint8).reshape(colors, 3)
        centers = np.rint(centers.astype(float) / 36).astype(np.int16)
        centers = np.vstack((np.zeros((1, 3), np.int16), centers))
        if previous is None and initial_palette is not None:
            assert len(initial_palette)==planes*16
            values=[initial_palette[bank*16+slot] for bank in range(planes) for slot in range(1,16)]
            centers=np.array([[0,0,0]]+[[v>>1&7,v>>5&7,v>>9&7]for v in values],np.int16)
        if previous is not None and updates < colors:
            candidates = np.unique(centers[1:], axis=0)
            centers = previous.copy()
            unique, weights = np.unique(samples, axis=0, return_counts=True)
            candidate_errors = ((unique.astype(np.int16)[:, None, :] - candidates) ** 2).sum(-1)
            windows=[range(1,colors+1)]
            if contiguous_updates and updates>1:
                windows=[range(bank*15+start,bank*15+start+updates)for bank in range(planes)for start in range(1,17-updates)]
            winner=centers.copy();winner_error=float('inf')
            for window in windows:
                trial=centers.copy();available=list(window)
                for _ in range(updates):
                    errors=((unique.astype(np.int16)[:,None,:]-trial)**2).sum(-1)
                    best_error=float((errors.min(1)*weights).sum());best=None
                    for slot in available:
                        rest=np.delete(errors,slot,axis=1).min(1)
                        totals=(np.minimum(rest[:,None],candidate_errors)*weights[:,None]).sum(0)
                        pick=int(totals.argmin())
                        if totals[pick]<best_error:best_error,best=float(totals[pick]),(slot,candidates[pick])
                    if best is None:break
                    trial[best[0]]=best[1]
                    if contiguous_updates:available.remove(best[0])
                total=float((((unique.astype(np.int16)[:,None,:]-trial)**2).sum(-1).min(1)*weights).sum())
                if total<winner_error:winner_error=total;winner=trial
            centers=winner
        previous = centers.copy()
        distances = ((part.astype(np.int16)[..., None, :] - centers) ** 2).sum(axis=-1)
        ix = distances.argmin(axis=-1).astype(np.uint8)
        ix[~mask] = 0
        indices[:, y:y + band_rows] = ix
        output[:, y:y + band_rows] = np.rint(centers[ix] * (255 / 7)).astype(np.uint8)
        error += float((((source[:, y:y + band_rows].astype(float) - output[:, y:y + band_rows]) ** 2).sum(axis=-1))[mask].sum())
        cram = [0] * (planes * 16)
        for i, (r, g, b) in enumerate(centers[1:]):
            cram[(i // 15) * 16 + (i % 15) + 1] = int((b << 9) | (g << 5) | (r << 1))
        palettes.append(cram)
    if contiguous_updates and updates==4:
        # H40 has three enabled-display FIFO service slots in the blanking
        # interval. Preload the first colour one HBlank early, and reserve that
        # slot on the intervening row in every pose.
        for band in range(1,len(palettes)):
            old,next=palettes[band-1],palettes[band]
            changed=[i for i,(a,b)in enumerate(zip(old,next))if a!=b]
            first=min(changed)if changed else 0;first=min(first,planes*16-updates)
            if first%16==0 or old[first]==next[first]:continue
            forbidden=(first//16)*15+first%16
            centers=np.array([[0,0,0]]+[[v>>1&7,v>>5&7,v>>9&7]for bank in range(planes)for v in old[bank*16+1:bank*16+16]],np.int16)
            row=band*band_rows-1
            distances=((rgb3[:,row].astype(np.int16)[...,None,:]-centers)**2).sum(-1)
            distances[...,forbidden]=32767
            ix=distances.argmin(-1).astype(np.uint8);ix[~valid[:,row]]=0
            indices[:,row]=ix;output[:,row]=np.rint(centers[ix]*255/7).astype(np.uint8)
        error=float((((source.astype(float)-output)**2).sum(-1))[valid].sum())
    pool, lookup, maps = [bytes(32)], {bytes(32): 0}, []
    for pose in indices:
        pose_maps = []
        for plane in range(planes):
            pixels = np.where((pose > plane * 15) & (pose <= (plane + 1) * 15), pose - plane * 15, 0).astype(np.uint8)
            names = []
            for y in range(0, height, 8):
                for x in range(0, width, 8):
                    tile = pixels[y:y + 8, x:x + 8]
                    variants = []
                    for flip, a in [(0, tile), (0x800, tile[:, ::-1]), (0x1000, tile[::-1]), (0x1800, tile[::-1, ::-1])]:
                        flat = a.ravel()
                        variants.append((((flat[::2] << 4) | flat[1::2]).tobytes(), flip))
                    pattern, flip = min(variants)
                    if pattern not in lookup:
                        lookup[pattern] = len(pool)
                        pool.append(pattern)
                    names.append(lookup[pattern] | flip | (plane << 13))
            pose_maps.append(names)
        maps.append(pose_maps)
    assert len(pool) <= 2048, 'VDP pattern-index overflow'
    raw = b''.join(pool) + pack([n for pose in maps for plane in pose for n in plane])
    compressed = encode(raw)
    assert decode(compressed, len(raw) // 2) == raw
    # Independent VDP name/pattern compositing validates tile order, flips,
    # nibble order, colour-bank attributes and transparency for every pixel.
    for f, pose in enumerate(maps):
        reconstructed = np.zeros((height, width), np.uint8)
        for plane in pose:
            for cell, name in enumerate(plane):
                a = np.frombuffer(pool[name & 2047], np.uint8)
                tile = np.stack((a >> 4, a & 15), axis=1).reshape(8, 8)
                if name & 0x800:
                    tile = tile[:, ::-1]
                if name & 0x1000:
                    tile = tile[::-1]
                y, x = divmod(cell, width // 8)
                target = reconstructed[y * 8:y * 8 + 8, x * 8:x * 8 + 8]
                target[tile != 0] = tile[tile != 0] + ((name >> 13) & 3) * 15
        assert np.array_equal(reconstructed, indices[f])
    rmse = math.sqrt(error / (int(valid.sum()) * 3))
    palette_snapshots = sum(len(p) * 2 for p in palettes)
    palette_storage = palette_snapshots
    if 0 < updates < planes * 15:
        # First full palette, then (scanline,count) and (CRAM slot,value) pairs.
        palette_storage = len(palettes[0]) * 2
        for old, new in zip(palettes, palettes[1:]):
            changed = sum(a != b for a, b in zip(old, new))
            assert changed <= updates
            palette_storage += 4 + changed * 4
    metadata = dict(planes=planes, band_rows=band_rows, width=width, height=height,
        poses=len(frames), patterns=len(pool), pattern_bytes=len(pool) * 32,
        map_bytes=len(raw) - len(pool) * 32, decoded_bytes=len(raw),
        codec_bytes=len(compressed), palette_bytes=palette_storage,
        palette_snapshot_bytes=palette_snapshots,
        rgb_rmse=round(rmse, 3), psnr_db=round(20 * math.log10(255 / rmse), 3),
        palette_writes_per_boundary=min(updates, planes * 15),
        palette_boundaries=len(palettes) - 1,
        map_bytes_per_pose=width // 8 * (height // 8) * planes * 2,
        full_pattern_refresh_bytes=width // 8 * (height // 8) * planes * 32,
        codec_roundtrip_exact=True, vdp_composite_exact=True)
    return metadata, output, compressed, raw, palettes


def test_codec():
    rng = random.Random(1601)
    vectors = [b'', pack([7] * 17000), pack(list(range(4000)) * 3), pack([0, 65535] * 20000)]
    vectors += [pack([rng.randrange(65536) for _ in range(n)]) for n in (1, 2, 3, 127, 16385)]
    vectors += [pack([rng.randrange(8) for _ in range(300)]) for _ in range(30)]
    for data in vectors:
        encoded = encode(data)
        assert decode(encoded, len(data) // 2) == data
    bad = [(b'\0', 1), (pack([0xc000]), 1), (pack([0x8000, 0]), 1),
           (pack([0x8000, 1]), 1), (pack([0x4001, 4]), 1),
           (pack([0, 5, 9]), 1), (pack([0x4000]), 1), (pack([1, 5]), 2)]
    for stream, size in bad:
        try:
            decode(stream, size)
        except ValueError:
            continue
        raise AssertionError('Malformed stream accepted')
    return dict(roundtrip_vectors=len(vectors), malformed_vectors_rejected=len(bad))


def render(collections, palette, font, previews):
    """Use genuine DOS framebuffer captures as the layout and UI reference."""
    mode = 'two-plane-raster16-sparse4'
    specifications = [('selection', 'opp1', 112, 6, 80, 83),
                      ('player-wins', 'OPP1LOSE', 200, 7, 112, 84),
                      ('player-loses', 'OPP1WIN', 192, 10, 120, 79)]
    comparison = Image.new('RGB', (1280, 3 * 480), '#242424')
    draw = ImageDraw.Draw(comparison)
    ui_report = []
    for row, (name, key, x, y, w, h) in enumerate(specifications):
        reference = OUT / f'dos-original-{name}-native.png'
        if not reference.exists():
            raise RuntimeError('Run tools/portrait_dos_reference.py before this study')
        original = np.asarray(Image.open(reference).convert('RGB')).copy()
        assert original.shape == (200, 320, 3)
        # Actual DOS content assertion rejects the intro/driving probe captures.
        if name == 'selection':
            assert original[80, 40].mean() > 200
            sources = [palette[shape_decode(collections['SDOSEL.PVS'][key])['pixels']]]
            sequence = [1]
        else:
            assert original[110, 4].mean() > 60
            sources = previews['sources'][key]
            sequence = list(collections['OPP1.PRE']['lose' if name == 'player-wins' else 'winn'].rstrip(b'\0'))
        crop = original[y:y + h, x:x + w].astype(float)
        pose = min(range(len(sources)), key=lambda i: float(((crop - sources[i].astype(float)) ** 2).mean()))
        # Letterbox the complete DOS composition without independently moving
        # its portrait or replacing its bevel. Tile padding is a storage concern.
        native = np.full((224, 320, 3), original[0, 0], np.uint8)
        native[12:212] = original
        base = native.copy()
        target_y = y + 12
        visible = np.ones((h, w), bool)
        if name == 'selection':
            # DOS draws its clipboard clip over the photograph. Preserve that
            # existing occlusion, allowing one DAC expansion rounding step.
            visible = np.max(np.abs(crop - sources[pose].astype(float)), axis=2) <= 3
            assert np.count_nonzero(~visible) == 450
        base[target_y:target_y + h, x:x + w][visible] = 0
        outside = np.ones((224, 320), bool)
        outside[target_y:target_y + h, x:x + w] = False
        assert np.array_equal(base[outside], native[outside]), 'Original border or layout moved'
        metadata, ui_images, *_ = convert([base], 2, 0)
        hardware = ui_images[0].copy()
        picture = previews[(key, mode)][pose][:h, :w]
        hardware[target_y:target_y + h, x:x + w][visible] = picture[visible]
        protected = outside.copy()
        protected[target_y:target_y + h, x:x + w] = ~visible
        assert np.array_equal(hardware[protected], ui_images[0][protected]), 'Portrait overwrote UI'
        tile_x, tile_y = x // 8 * 8, target_y // 8 * 8
        tile_w = ((x + w + 7) // 8) * 8 - tile_x
        tile_h = ((target_y + h + 7) // 8) * 8 - tile_y
        Image.fromarray(hardware).save(OUT / f'h40-{name}.png')
        for col, (title, frame) in enumerate([('Original DOS / original executable / 320 x 200', native),
                                             ('H40 mockup / 320 x 224 / two planes + sparse palette bands', hardware)]):
            draw.text((col * 640 + 8, row * 480 + 6), name + ' - ' + title, fill='white')
            comparison.paste(Image.fromarray(frame).resize((640, 448), Image.Resampling.NEAREST),
                             (col * 640, row * 480 + 24))
        ui_report.append(dict(screen=name, reference=str(reference.relative_to(ROOT)),
            reference_sha256=sha(reference.read_bytes()), selected_pose=pose + 1,
            original_portrait=[x, y, w, h], h40_portrait=[x, target_y, w, h],
            h40_tile_bounds=[tile_x, tile_y, tile_w, tile_h],
            portrait_offset_in_tiles=[x - tile_x, target_y - tile_y],
            border_reused_from_reference=True, protected_ui_pixels_exact=True,
            preserved_portrait_occlusion_pixels=int(np.count_nonzero(~visible)),
            reserved_ui_banks=[2, 3], ui_patterns=metadata['patterns'],
            ui_pattern_bytes=metadata['pattern_bytes'],
            scope='UI quantized into two reserved banks; picture palette changes affect only banks 0/1. IRQ timing and combined scanout not executed.'))
        if name != 'selection':
            animated = []
            for index in sequence:
                before, after = native.copy(), ui_images[0].copy()
                before[y + 12:y + 12 + h, x:x + w] = sources[index - 1]
                after[target_y:target_y + h, x:x + w] = previews[(key, mode)][index - 1][:h, :w]
                pair = Image.fromarray(np.concatenate((before, after), axis=1))
                animated.append(pair.resize((1280, 448), Image.Resampling.NEAREST))
            animated[0].save(OUT / f'{name}-pose-preview.gif', save_all=True,
                append_images=animated[1:], duration=200, loop=0, disposal=2)
    comparison.save(OUT / 'dos-vs-h40-screens.png')
    colour = Image.new('RGB', (800, 12 * 112), '#222222')
    draw = ImageDraw.Draw(colour)
    for row, (name, sources) in enumerate(previews['sources'].items()):
        for col, label in enumerate(['source', 'one-plane', 'two-plane', 'two-plane-raster16', mode]):
            short = label.replace('two-plane-', '').replace('raster16-sparse4', '4 writes/band')
            draw.text((col * 160 + 4, row * 112 + 2), name + ' / ' + short, fill='white')
            pixels = sources[0] if label == 'source' else previews[(name, label)][0]
            colour.paste(Image.fromarray(pixels), (col * 160 + 4, row * 112 + 17))
    colour.save(OUT / 'colour-comparison.png')
    return ui_report


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    collections, palette, font, hashes = load()
    report = dict(scope='Offline codec and H40 mockups; no SVP execution or IRQ timing measured',
        input_sha256=hashes, codec_tests=test_codec(), clips=[], stills=[])
    previews = {'sources': {}}
    for name, container in collections.items():
        if not (name.startswith('OPP') and name.endswith('.PVS')):
            continue
        key = name[:-4]
        shapes = [shape_decode(value) for ident, value in sorted(container.items()) if ident.startswith('op')]
        frames = [palette[shape['pixels']] for shape in shapes]
        previews['sources'][key] = frames
        opponent = int(name[3])
        sequence_name = 'winn' if 'WIN' in name else 'lose'
        sequence = list(collections[f'OPP{opponent}.PRE'][sequence_name].rstrip(b'\0'))
        assert sequence and min(sequence) >= 1 and max(sequence) <= len(frames)
        entry = dict(name=key, source_dimensions=[[s['width'], s['height']] for s in shapes],
            distinct_poses=len(frames), sequence=sequence, modes={})
        for mode, planes, band, updates in MODES:
            metadata, images, compressed, raw, palettes = convert(frames, planes, band, updates)
            # Container accounting: 32-byte proposed header, sequence words,
            # palettes, payload. Raw storage fallback never expands the payload.
            metadata['rom_bytes_with_header'] = 32 + len(sequence) * 2 + metadata['palette_bytes'] + min(len(raw), len(compressed))
            metadata['payload_storage'] = 'word-codec' if len(compressed) < len(raw) else 'raw'
            metadata['decoded_sha256'] = sha(raw)
            metadata['payload_sha256'] = sha(compressed)
            prefix = OUT / (key + '-' + mode)
            prefix.with_suffix('.wzc').write_bytes(compressed)
            prefix.with_suffix('.raw').write_bytes(raw)
            prefix.with_suffix('.json').write_text(json.dumps(dict(**metadata, palettes=palettes, sequence=sequence), indent=2) + '\n')
            entry['modes'][mode] = metadata
            previews[(key, mode)] = images
            # Sample beginning/middle/end truncation on every real stream.
            for end in sorted({0, 2, len(compressed) // 4 * 2, len(compressed) - 2}):
                try:
                    decode(compressed[:end], len(raw) // 2)
                except ValueError:
                    continue
                raise AssertionError('Truncated asset accepted')
        report['clips'].append(entry)
    for i in range(7):
        key = f'opp{i}'
        shape = shape_decode(collections['SDOSEL.PVS'][key])
        frames = [palette[shape['pixels']]]
        entry = dict(name=key, modes={})
        for mode, planes, band, updates in MODES:
            metadata, images, *_ = convert(frames, planes, band, updates)
            entry['modes'][mode] = metadata
            previews[(key, mode)] = images
        report['stills'].append(entry)
    report['screens'] = run_capture(lambda: render(collections, palette, font, previews), source='project-renderer')
    report['source_sha256'] = {n: sha((ROOT / n).read_bytes()) for n in ['tools/portrait_study.py', 'tools/portrait_codec.py', 'tools/portrait_dos_reference.py']}
    report['outputs_sha256'] = {p.name: sha(p.read_bytes()) for p in sorted(OUT.iterdir()) if p.suffix in ('.png', '.gif', '.raw', '.wzc')}
    (ROOT / 'docs/research/portrait-codec-study.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({mode: dict(codec_bytes=sum(c['modes'][mode]['rom_bytes_with_header'] for c in report['clips']),
        max_decoded=max(c['modes'][mode]['decoded_bytes'] for c in report['clips']),
        max_patterns=max(c['modes'][mode]['patterns'] for c in report['clips']),
        mean_psnr=round(sum(c['modes'][mode]['psnr_db'] for c in report['clips']) / len(report['clips']), 2)) for mode, *_ in MODES}, indent=2))


if __name__ == '__main__':
    main()
