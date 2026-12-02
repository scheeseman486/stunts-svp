#!/usr/bin/env python3
"""Offline PMIN cockpit reconstruction and letterboxed layout study.

No game assets, runtime code or ROMs are changed. Source masks and gauge
coordinates come from the recovered Stunts dashboard renderer. Display
previews use NTSC H32 8:7 pixel aspect; native PNGs remain 256x224.
"""
from pathlib import Path
import argparse
import hashlib
import json
import struct

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import maximum_filter, minimum_filter, uniform_filter

from inspect_assets import resources

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build/cockpit-study"
AUDIT = ROOT / "build/cockpit-audit"
ORIGINAL = OUT / "run-pmin-source"
PAR = 8 / 7
SX = 256 / 320
SY = SX * PAR / (5 / 6)
OY = 200 - 200 * SY
# One transparent entry and fifteen opaque, 3-bit RGB colours. RGB previews
# use evenly spaced code levels; CRT transfer/composite filtering is not baked in.
PALETTE = [
    (0, 0, 0),
    (0, 0, 0),
    (36, 36, 36),
    (73, 73, 73),
    (109, 109, 109),
    (146, 146, 146),
    (182, 182, 182),
    (73, 73, 219),
    (109, 109, 0),
    (182, 182, 0),
    (255, 255, 0),
    (255, 255, 73),
    (219, 0, 0),
    (36, 109, 36),
    (182, 109, 36),
    (255, 255, 255),
]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def shape(container, key):
    data = container[key]
    w, h, ax, ay, x, y = struct.unpack_from("<HHhhhh", data)
    pixels = np.frombuffer(data[16:], np.uint8)
    assert len(pixels) == w * h
    layout = data[14] >> 4 if not data[15] & 0xF0 else 0
    yy, xx = np.indices((h, w))
    if layout == 1:
        pixels = pixels[xx * h + yy]
    elif layout == 2:
        pixels = pixels[xx * h + yy // 2 + (yy & 1) * ((h + 1) // 2)]
    elif layout == 3:
        pixels = pixels[
            np.where(
                yy & 1,
                w * ((h + 1) // 2) + xx * (h // 2) + yy // 2,
                xx * ((h + 1) // 2) + yy // 2,
            )
        ]
    else:
        assert layout == 0
        pixels = pixels.reshape(h, w)
    return dict(pixels=pixels.copy(), x=x, y=y, ax=ax, ay=ay, width=w, height=h)


def put(canvas, pixels, x, y, operation="copy"):
    h, w = pixels.shape
    target = canvas[y : y + h, x : x + w]
    assert target.shape == pixels.shape, (x, y, pixels.shape)
    if operation == "and":
        target &= pixels
    elif operation == "or":
        target |= pixels
    else:
        target[:] = pixels


def load_state():
    layout = json.loads((ROOT / "build/layout/original.json").read_text())
    data = (ORIGINAL / "state-0002.bin").read_bytes()
    base = next(
        f["bit_offset"] // 8
        for f in layout["GAMESTATE"]["fields"]
        if f["name"] == "playerstate"
    )
    return {
        f["name"]: int.from_bytes(
            data[
                base
                + f["bit_offset"] // 8 : base
                + f["bit_offset"] // 8
                + f["type"]["size"]
            ],
            "little",
            signed=True,
        )
        for f in layout["CARSTATE"]["fields"]
        if f["type"]["kind"] == "scalar"
    }


def stunts_line(pixels, start, end, color):
    """Unclipped original 16.16 DDA (shape3d_lines/shape2d.c), no PIL ties."""
    x, y = start
    ex, ey = end
    if y > ey:
        x, y, ex, ey = ex, ey, x, y
    dx, dy = ex - x, ey - y
    direction = 1 if dx >= 0 else -1
    major, minor = max(abs(dx), dy), min(abs(dx), dy)
    if not major:
        pixels[y, x] = color
        return
    quotient, remainder = divmod(minor << 16, major)
    if major >= 50 and remainder > major // 2:
        quotient += 1
    fraction = 0x8000
    for _ in range(major + 1):
        pixels[y, x] = color
        fraction += quotient
        carry, fraction = divmod(fraction, 65536)
        if abs(dx) >= dy:
            x += direction
            y += carry
        else:
            y += 1
            x += direction * carry


def reconstruct(a, b, simd, state, wheel=1, rpm=None):
    canvas = np.zeros((200, 320), np.uint8)
    alpha = np.zeros_like(canvas)
    dash = shape(a, "dash")
    put(canvas, dash["pixels"], dash["x"], dash["y"])
    alpha[dash["y"] :] = 255
    # Original static redraw, steering state, then instrument panel update.
    w = shape(a, "whl" + str(wheel + 1))
    put(canvas, w["pixels"], w["x"], w["y"])
    panel = shape(a, "ins2")
    panel_pixels = panel["pixels"].copy()
    index = min(
        (state["car_currpm"] if rpm is None else rpm) >> 7, simd["revnumpoints"] - 1
    )
    center = simd["revcenter"]
    endpoint = simd["revpoints"][index * 2 : index * 2 + 2]
    needle_colors = simd["reserved_handling_words"][4]
    color = (needle_colors >> 8) or (needle_colors & 255)
    stunts_line(panel_pixels, (center["px"], center["py"]), endpoint, color)
    if wheel != 1:
        suffix = str(wheel + 1)
        mask = shape(a, "inm" + suffix)
        image = shape(a, "ins" + suffix)
        put(panel_pixels, mask["pixels"], mask["x"], mask["y"], "and")
        put(panel_pixels, image["pixels"], image["x"], image["y"], "or")
    put(canvas, panel_pixels, panel["x"], panel["y"])
    # PMIN's speed gauge is deliberately hidden in the original SIMD resource.
    assert simd["spdcenter"]["py"] == -1
    dot = shape(b, "dot ")
    mask = shape(b, "dota")
    # Straight-ahead steering for the independently captured source frame.
    dot_x, dot_y = (n & 255 for n in simd["steeringdots"][:2])
    if wheel != 1:
        steering_index = 15
        dot_x, dot_y = (
            n & 255
            for n in simd["steeringdots"][steering_index * 2 : steering_index * 2 + 2]
        )
        if wheel == 0:
            dot_x = (2 * (simd["steeringdots"][0] & 255) - dot_x) & 255
    put(canvas, mask["pixels"], dot_x - mask["ax"], dot_y - mask["ay"], "and")
    put(canvas, dot["pixels"], dot_x - dot["ax"], dot_y - dot["ay"], "or")
    # Original AND mask + OR image for the silhouette above the solid dash.
    mask, top = shape(a, "dasm"), shape(a, "dast")
    put(canvas, mask["pixels"], mask["x"], mask["y"], "and")
    put(canvas, top["pixels"], top["x"], top["y"], "or")
    put(alpha, 255 - mask["pixels"], mask["x"], mask["y"])
    return canvas, alpha


def rgba(indices, alpha, rgb):
    return Image.fromarray(np.dstack((rgb[indices], alpha)).astype(np.uint8))


def descreen(image):
    pixels = np.asarray(image).astype(np.float32).copy()
    colors = pixels[:, :, :3]
    # Neutral dither on carbon fibre and the wheel is averaged only away from
    # strong edges. Chromatic text, warning colours and steering dot are protected.
    neutral = colors.max(2) - colors.min(2) < 24
    luma = colors.mean(2)
    contrast = maximum_filter(luma, 3) - minimum_filter(luma, 3)
    flat = neutral & (contrast < 112) & (pixels[:, :, 3] > 0)
    # Protect the gauge markings and needle; edit these separately at final size.
    flat[164:200, 120:200] = False
    average = uniform_filter(colors, size=(3, 3, 1), mode="nearest")
    colors[flat] = 0.12 * colors[flat] + 0.88 * average[flat]
    return Image.fromarray(np.uint8(np.clip(pixels, 0, 255)))


def transform(image):
    # Bottom anchored; crop only sky at the top, never scale to 224 lines.
    return image.transform(
        (256, 200),
        Image.Transform.AFFINE,
        (1 / SX, 0, 0, 0, 1 / SY, -OY / SY),
        Image.Resampling.BICUBIC,
    )


def quantize(image):
    p = np.asarray(image)
    colors = p[:, :, :3].astype(np.int32)
    # Fixed palette, no error diffusion. Index zero is reserved for transparency.
    candidates = np.array(PALETTE[1:], np.int32)
    distance = ((colors[:, :, None, :] - candidates) ** 2 * np.array([2, 3, 1])).sum(3)
    result = distance.argmin(2).astype(np.uint8) + 1
    result[p[:, :, 3] < 128] = 0
    return result


def pimage(indices):
    image = Image.fromarray(indices, "P")
    image.putpalette([c for rgb in PALETTE for c in rgb] + [0] * (768 - 48))
    image.info["transparency"] = 0
    return image


GLYPHS = {
    "0": (7, 5, 5, 5, 7),
    "1": (2, 6, 2, 2, 7),
    "2": (7, 1, 7, 4, 7),
    "3": (7, 1, 7, 1, 7),
    "4": (5, 5, 7, 1, 1),
    "5": (7, 4, 7, 1, 7),
    "6": (7, 4, 7, 5, 7),
    "7": (7, 1, 1, 2, 2),
    "8": (7, 5, 7, 5, 7),
    "9": (7, 5, 7, 1, 7),
    ":": (0, 2, 0, 2, 0),
    "R": (6, 5, 6, 5, 5),
    "P": (6, 5, 6, 4, 4),
    "M": (5, 7, 7, 5, 5),
    "x": (0, 5, 2, 5, 0),
}


def tiny_text(pixels, text, x, y, color):
    for letter in text:
        for yy, row in enumerate(GLYPHS[letter]):
            for xx in range(3):
                if row & (4 >> xx):
                    pixels[y + yy, x + xx] = color
        x += 4


def clean_gauge(target, a, simd, state, wheel):
    """Re-letter the crowded tachometer at final pixel size, without dither.

    This is deliberate study artwork: fewer numeric labels, the original
    white needle calibration, original red warning region, and original
    steering-dependent masking. It is not a claim of pixel parity.
    """
    original = target.copy()
    im = Image.fromarray(target)
    draw = ImageDraw.Draw(im)
    # Coordinates below are physical screen coordinates; translate the art
    # into its 200-line picture coordinates before drawing.
    polygon = [
        (97, 201),
        (99, 193),
        (103, 184),
        (110, 178),
        (117, 174),
        (124, 172),
        (131, 172),
        (140, 174),
        (148, 180),
        (154, 187),
        (158, 201),
    ]
    draw.polygon([(x, y - 12) for x, y in polygon], fill=3, outline=1)
    draw.line(
        [(147, 180 - 12), (151, 185 - 12), (155, 193 - 12), (157, 200 - 12)],
        fill=12,
        width=2,
    )
    result = np.asarray(im).copy()
    for label, x, y in [
        ("2", 100, 191),
        ("4", 106, 182),
        ("6", 116, 176),
        ("8", 127, 175),
        ("10", 137, 178),
        ("12", 145, 185),
        ("14", 150, 195),
    ]:
        tiny_text(result, label, x, y - 12, 10)
    tiny_text(result, "RPM", 123, 187 - 12, 10)
    tiny_text(result, "x1000", 119, 194 - 12, 10)
    # Reproject the original RPM endpoints, keeping their calibration.
    index = min(state["car_currpm"] >> 7, simd["revnumpoints"] - 1)
    ex, ey = simd["revpoints"][index * 2 : index * 2 + 2]
    cx, cy = simd["revcenter"]["px"], simd["revcenter"]["py"]
    im = Image.fromarray(result)
    ImageDraw.Draw(im).line(
        (
            round((120 + cx) * SX),
            round((164 + cy) * SY + OY),
            round((120 + ex) * SX),
            round((164 + ey) * SY + OY),
        ),
        fill=15,
    )
    result = np.asarray(im).copy()
    if wheel != 1:
        mask = shape(a, "inm" + str(wheel + 1))
        preserve = np.full((200, 320), 255, np.uint8)
        put(preserve, mask["pixels"], 120 + mask["x"], 164 + mask["y"])
        projected = Image.fromarray(preserve).transform(
            (256, 200),
            Image.Transform.AFFINE,
            (1 / SX, 0, 0, 0, 1 / SY, -OY / SY),
            Image.Resampling.NEAREST,
        )
        result[np.asarray(projected) == 0] = original[np.asarray(projected) == 0]
    return result


def framed(cockpit, background):
    image = Image.new("RGB", (256, 224), "black")
    content = background.copy()
    content.paste(cockpit.convert("RGBA"), (0, 0), cockpit.convert("RGBA"))
    # Original timer, deliberately inside the letterbox. Label is an offline study.
    pixels = np.asarray(content).copy()
    pixels[3:12, 232:254] = 0
    tiny_text(pixels, "0:00", 235, 5, (255, 255, 255))
    content = Image.fromarray(pixels)
    image.paste(content, (0, 12))
    return image


def tile_stats(indices):
    # Count patterns on the physical 256x224 tile grid, including the 12-line
    # offset. Actual allocation must also reserve names and animation scratch.
    frame = np.zeros((224, 256), np.uint8)
    frame[12:212] = indices
    tiles = []
    unique = set()
    flipped = set()
    for y in range(0, 224, 8):
        for x in range(0, 256, 8):
            tile = frame[y : y + 8, x : x + 8]
            if not tile.any():
                continue
            packed = ((tile[:, ::2] << 4) | tile[:, 1::2]).tobytes()
            tiles.append(packed)
            unique.add(packed)
            flipped.add(
                min(
                    ((variant[:, ::2] << 4) | variant[:, 1::2]).tobytes()
                    for variant in (tile, tile[:, ::-1], tile[::-1], tile[::-1, ::-1])
                )
            )
    return (
        dict(
            occupied_cells=len(tiles),
            unique_patterns=len(unique),
            pattern_bytes=32 * len(unique),
            unique_patterns_with_hv_flip=len(flipped),
            pattern_bytes_with_hv_flip=32 * len(flipped),
        ),
        unique,
    )


def save_display(image, path):
    # Exactly 8:7 horizontal PAR: horizontal scale 4, vertical scale 3.5.
    image.resize((1024, 784), Image.Resampling.NEAREST).save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--capture",
        action="store_true",
        help="Capture PMIN in a private DOS drive first",
    )
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.capture:
        import oracle_interactive

        # Keep the capture helper's destructive cleanup constrained to this
        # dedicated generated run directory, never a source/DOS asset directory.
        oracle_interactive.WORK = OUT
        oracle_interactive.capture(ORIGINAL, 2, preset="car", car="PMIN")
    a = dict(resources((AUDIT / "STDAPMIN.VSH").read_bytes()))
    b = dict(resources((AUDIT / "STDBPMIN.VSH").read_bytes()))
    pal = dict(resources((AUDIT / "SDMAIN.VSH").read_bytes()))["!pal"][16:784]
    rgb = np.array([round(c * 255 / 63) for c in pal], np.uint8).reshape(256, 3)
    simd = json.loads((ROOT / "generated/menu/catalog/T0C09/initial.json").read_text())[
        "values"
    ]["simd_player"]
    state = load_state()
    indices, alpha = reconstruct(a, b, simd, state)
    source = rgba(indices, alpha, rgb)
    source.save(OUT / "source-cockpit-rgba.png")
    # Normalize DOSBox's exact 2x integer capture to original source pixels.
    captured = Image.open(ORIGINAL / "captures/game_001.png").convert("RGB")
    assert captured.size == (640, 400)
    captured = captured.resize((320, 200), Image.Resampling.NEAREST)
    captured.save(OUT / "original-vga-320x200.png")
    reconstruction = captured.copy()
    reconstruction.paste(source, (0, 0), source)
    reconstruction.save(OUT / "reconstructed-vga-320x200.png")
    # Compare RGB with a three-level tolerance for 6-bit DAC expansion; duplicate
    # VGA palette entries cannot be distinguished from a screenshot's RGB.
    screenshot_rgb = np.asarray(captured).astype(np.int32)
    differences = np.abs(screenshot_rgb - rgb[indices].astype(np.int32)).max(2)
    mismatches = (differences > 3) & (alpha > 0)
    check = dict(
        opaque_pixels=int((alpha > 0).sum()),
        mismatching_pixels=int(mismatches.sum()),
        rgb_dac_tolerance=3,
    )
    assert not mismatches.any(), check
    Image.fromarray(np.uint8(mismatches) * 255).save(
        OUT / "source-reconstruction-difference.png"
    )
    # Full source visual at DOS display proportions, not raw 8:5 storage aspect.
    reconstruction.resize((640, 480), Image.Resampling.NEAREST).save(
        OUT / "source-display.png"
    )
    raw = quantize(transform(source))
    clean = quantize(transform(descreen(source)))
    # Keep every source-mask boundary identical in both candidates.
    clean[raw == 0] = 0
    clean[(raw != 0) & (clean == 0)] = 1
    background = transform(captured.convert("RGBA")).convert("RGB")
    states = {}
    unions = set()
    animation = []
    for wheel, name in enumerate(("left", "center", "right")):
        if wheel == 1:
            target = clean.copy()
        else:
            ii, aa = reconstruct(a, b, simd, state, wheel=wheel)
            target = quantize(transform(descreen(rgba(ii, aa, rgb))))
        if wheel == 1:
            pimage(target).save(
                OUT / "cockpit-source-labels-256x200.png", transparency=0
            )
        target = clean_gauge(target, a, simd, state, wheel)
        asset = pimage(target)
        asset.save(OUT / f"cockpit-{name}-256x200.png", transparency=0)
        frame = framed(asset, background)
        frame.save(OUT / f"layout-{name}-native.png")
        save_display(frame, OUT / f"layout-{name}-display.png")
        stats, patterns = tile_stats(target)
        states[name] = stats
        unions |= patterns
        animation.append(frame.resize((512, 448), Image.Resampling.NEAREST))
    animation[0].save(
        OUT / "steering-study.gif",
        save_all=True,
        append_images=[animation[1], animation[2], animation[1]],
        duration=700,
        loop=0,
        optimize=False,
    )
    raw_image = framed(pimage(raw), background)
    raw_image.save(OUT / "layout-unfiltered-native.png")
    save_display(raw_image, OUT / "layout-unfiltered-display.png")
    clean_image = Image.open(OUT / "layout-center-native.png")
    # Optional common emulator framing: stretch the complete 256x224 canvas
    # to 4:3. This differs slightly from the timing-based NTSC 8:7 preview.
    # 4:3 means 7:6 pixel aspect for a 256x224 canvas. Keep this preview exact.
    clean_image.resize((1024, 768), Image.Resampling.NEAREST).save(
        OUT / "layout-center-4x3.png"
    )
    # A separate annotation avoids baking implementation guides into the art.
    guide = clean_image.resize((768, 672), Image.Resampling.NEAREST)
    draw = ImageDraw.Draw(guide)
    for y, color in ((12, "#ff66cc"), (144, "#66ffff"), (212, "#ff66cc")):
        draw.line((0, y * 3, 767, y * 3), fill=color, width=2)
    draw.text((8, 43), "256 x 200 picture: y=12..211", fill="white")
    draw.text((8, 405), "132-line world rectangle ends here", fill="#66ffff")
    guide.save(OUT / "layout-guides.png")
    comparison = Image.new("RGB", (1536, 300), "#18202b")
    draw = ImageDraw.Draw(comparison)
    for x, label, im in [
        (0, "Unfiltered VGA reduction", raw_image),
        (768, "Cleaned neutral surfaces / fixed palette", clean_image),
    ]:
        draw.text((x + 12, 8), label, fill="white")
        crop = im.crop((0, 132, 256, 212)).resize((768, 240), Image.Resampling.NEAREST)
        comparison.paste(crop, (x, 34))
    comparison.save(OUT / "dither-comparison.png")
    report = dict(
        scope="Offline art/layout study only; DOS world reference, no Genesis runtime integration.",
        picture=dict(width=256, height=200, top=12, bottom_exclusive=212),
        aspect=dict(
            source_par="5:6",
            target_preview_par="8:7 NTSC H32",
            scale_x=SX,
            scale_y=SY,
            bottom_anchor_offset_y=OY,
            pal_note="PAL hardware display geometry requires a separate review; no region-specific runtime art chosen.",
        ),
        reconstruction=check,
        dashboard_solid_top_physical=144,
        world_rectangle_height=132,
        hypothetical_raster_height_if_16_line_strips=144,
        theoretical_pixels_saved_vs_256x160_percent=17.5,
        padded_strip_pixels_saved_percent=10.0,
        palette=dict(
            entries=PALETTE,
            opaque_entries=15,
            dither="No introduced error diffusion; selective neutral-source descreening.",
        ),
        gauge_art="Final-size 3x5 labels at every 2000 RPM; original needle endpoints and steering masks, simplified face and warning arc.",
        steering=states,
        all_three_states_unique_patterns=len(unions),
        all_three_states_pattern_bytes=32 * len(unions),
        inputs={
            str(p.relative_to(ROOT)): sha(p)
            for p in [
                AUDIT / "STDAPMIN.VSH",
                AUDIT / "STDBPMIN.VSH",
                AUDIT / "SDMAIN.VSH",
                ORIGINAL / "captures/game_001.png",
                ORIGINAL / "state-0002.bin",
                ROOT / "generated/menu/catalog/T0C09/initial.json",
            ]
        },
    )
    assert clean.shape == (200, 256) and clean.max() <= 15
    assert alpha[:130].max() == 0
    assert np.all(np.asarray(clean_image)[:12] == 0)
    assert np.all(np.asarray(clean_image)[212:] == 0)
    assert (np.array(PALETTE) >= 0).all() and (np.array(PALETTE) <= 255).all()
    report["runtime_unchanged"] = {
        str(p.relative_to(ROOT)): sha(p)
        for p in [
            ROOT / "src/genesis.c",
            ROOT / "src/video_mode.h",
            ROOT / "src/boot.S",
            ROOT / "build/menu/game/stunts-svp-play.bin",
            ROOT / "DOS/STUNTS11.zip",
        ]
    }
    assert (
        report["runtime_unchanged"]["build/menu/game/stunts-svp-play.bin"]
        == "a4c0e1c0aa3536c2c44312a09246b3bebe2e3a97d950eb8c0f9c659b9f765e2d"
    )
    report["outputs"] = {p.name: sha(p) for p in sorted(OUT.glob("*.png"))}
    report["outputs"]["steering-study.gif"] = sha(OUT / "steering-study.gif")
    report["script_sha256"] = sha(Path(__file__))
    (OUT / "study.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
