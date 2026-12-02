#!/usr/bin/env python3
"""Export editable indexed cockpit PNGs, preserving original indices/palettes."""
from collections import Counter
from io import BytesIO
from pathlib import Path
import hashlib
import json
import struct
import subprocess
import zipfile

import numpy as np
from PIL import Image, PngImagePlugin

from inspect_assets import resources

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "cockpits"
WORK = ROOT / "build/cockpit-export"
MASKS = {"dasm", "inm1", "inm3", "dota", "gnab"}
BUFFERS = {"dot1", "dot2"}
LEVELS = np.array([0, 36, 73, 109, 146, 182, 219, 255], np.uint8)
OUTPUTS = {}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def add(path, data):
    assert path not in OUTPUTS
    OUTPUTS[path] = data


def add_json(path, value):
    add(path, (json.dumps(value, indent=2) + "\n").encode())


def indexed(path, pixels, palette, *, bits=8, transparent=None, metadata=None):
    pixels = np.asarray(pixels, np.uint8)
    image = Image.fromarray(pixels, "P")
    image.putpalette([int(c) for color in palette for c in color])
    info = PngImagePlugin.PngInfo()
    if metadata:
        info.add_text("Stunts", json.dumps(metadata, separators=(",", ":")))
    stream = BytesIO()
    options = dict(bits=bits, pnginfo=info, optimize=False)
    if transparent is not None:
        options["transparency"] = transparent
    image.save(stream, format="PNG", **options)
    data = stream.getvalue()
    assert data[24] == bits and data[25] == 3  # PNG IHDR: indexed colour.
    check = Image.open(BytesIO(data))
    assert check.mode == "P" and np.array_equal(np.asarray(check), pixels)
    wanted = [int(c) for color in palette for c in color]
    assert check.getpalette()[: len(wanted)] == wanted
    assert check.info.get("transparency") == transparent
    add(path, data)


def decode(data):
    width, height, ax, ay, x, y = struct.unpack_from("<HHhhhh", data)
    raw = np.frombuffer(data[16:], np.uint8)
    assert len(raw) == width * height
    yy, xx = np.indices((height, width))
    layout = data[14] >> 4 if data[15] & 0xF0 == 0 else 0
    if layout == 0:
        addresses = yy * width + xx
    elif layout == 1:
        addresses = xx * height + yy
    elif layout == 2:
        addresses = xx * height + yy // 2 + (yy & 1) * ((height + 1) // 2)
    else:
        assert layout == 3
        addresses = np.where(
            yy & 1,
            width * ((height + 1) // 2) + xx * (height // 2) + yy // 2,
            xx * ((height + 1) // 2) + yy // 2,
        )
    pixels = raw[addresses].copy()
    # Lossless layout normalization: the exported indices recover every byte.
    inverse = np.zeros_like(raw)
    inverse[addresses.ravel()] = pixels.ravel()
    assert inverse.tobytes() == data[16:]
    return dict(
        width=width,
        height=height,
        x=x,
        y=y,
        anchor_x=ax,
        anchor_y=ay,
        layout=layout,
        plane_flags=list(data[12:16]),
        pixels=pixels,
        header_hex=data[:16].hex(),
        original_payload_sha256=digest(data[16:]),
    )


def place(canvas, image, x, y, operation="copy", alpha=None):
    h, w = image.shape
    left, top, right, bottom = (
        max(x, 0),
        max(y, 0),
        min(x + w, canvas.shape[1]),
        min(y + h, canvas.shape[0]),
    )
    if right <= left or bottom <= top:
        return
    source = image[top - y : bottom - y, left - x : right - x]
    target = canvas[top:bottom, left:right]
    if operation == "and":
        target &= source
        if alpha is not None:
            alpha[top:bottom, left:right] |= source == 0
    elif operation == "or":
        target |= source
        if alpha is not None:
            alpha[top:bottom, left:right] |= source != 0
    else:
        target[:] = source
        if alpha is not None:
            alpha[top:bottom, left:right] = True


def assemble(shapes, wheel):
    canvas = np.zeros((200, 320), np.uint8)
    alpha = np.zeros((200, 320), bool)
    for key in ["roof", "dash", "whl" + str(wheel)]:
        if key in shapes:
            s = shapes[key]
            place(canvas, s["pixels"], s["x"], s["y"], alpha=alpha)
    panel = shapes["ins2"]
    pixels = panel["pixels"].copy()
    if wheel != 2:
        for key, operation in [("inm" + str(wheel), "and"), ("ins" + str(wheel), "or")]:
            s = shapes[key]
            place(pixels, s["pixels"], s["x"], s["y"], operation)
    place(canvas, pixels, panel["x"], panel["y"], alpha=alpha)
    if "dast" in shapes:
        mask, top = shapes["dasm"], shapes["dast"]
        assert not np.any(top["pixels"][mask["pixels"] == 255])
        place(canvas, mask["pixels"], mask["x"], mask["y"], "and", alpha)
        place(canvas, top["pixels"], top["x"], top["y"], "or", alpha)
    return canvas, alpha


def draft_palette(shapes, rgb, car):
    # Preserve the established Indy palette for convenient comparison.
    if car == "PMIN":
        from cockpit_study import PALETTE

        return np.array(PALETTE, np.uint8)
    counts = np.zeros(256, np.int64)
    for key, s in shapes.items():
        if key not in MASKS | BUFFERS:
            counts += np.bincount(s["pixels"].ravel(), minlength=256)
    colors = rgb.astype(np.int32)
    weights = counts.astype(np.float64)
    used = weights > 0
    colors, weights = colors[used], weights[used]
    snapped = np.rint(colors / 255 * 7).astype(np.int32)
    centers = [np.array([0, 0, 0]), np.array([7, 7, 7])]
    # Reserve used saturated accents so small lamps/markings survive reduction.
    for channel in range(3):
        others = [c for c in range(3) if c != channel]
        selected = (snapped[:, channel] >= 4) & (snapped[:, others].max(1) <= 2)
        if selected.any():
            choices = np.where(selected)[0]
            centers.append(snapped[choices[np.argmax(weights[choices])]])
    selected = (snapped[:, 0] >= 4) & (snapped[:, 1] >= 4) & (snapped[:, 2] <= 2)
    if selected.any():
        choices = np.where(selected)[0]
        centers.append(snapped[choices[np.argmax(weights[choices])]])
    centers = list({tuple(c): c for c in centers}.values())
    locked = len(centers)
    metric = np.array([2, 3, 1])
    while len(centers) < 15:
        distance = (((snapped[:, None] - centers) ** 2) * metric).sum(2).min(1)
        centers.append(snapped[np.argmax(distance * np.sqrt(weights))].copy())
    centers = np.array(centers)
    for _ in range(20):
        distances = (((snapped[:, None] - centers) ** 2) * metric).sum(2)
        labels = distances.argmin(1)
        updated = centers.copy()
        for i in range(locked, 15):
            selected = labels == i
            if selected.any():
                updated[i] = np.rint(
                    np.average(snapped[selected], axis=0, weights=weights[selected])
                ).astype(int)
        if np.array_equal(updated, centers):
            break
        centers = updated
    palette = LEVELS[np.clip(centers, 0, 7)]
    return np.vstack([np.zeros((1, 3), np.uint8), palette])


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    original = ROOT / "DOS/STUNTS11.zip"
    original_hash = digest(original.read_bytes())
    collections = {}
    containers = {}
    with zipfile.ZipFile(original) as z:
        names = sorted(
            n
            for n in z.namelist()
            if n.startswith(("STDA", "STDB")) and n.endswith(".PVS")
        )
        for name in names + ["SDMAIN.PVS"]:
            packed = WORK / name
            packed.write_bytes(z.read(name))
            unpacked = packed.with_suffix(".VSH")
            subprocess.run(
                [ROOT / "third_party/stunpack/src/stunpack", "-q", packed, unpacked],
                check=True,
            )
            collections[packed.stem] = dict(resources(unpacked.read_bytes()))
            containers[name] = dict(
                packed_sha256=digest(z.read(name)),
                unpacked_sha256=digest(unpacked.read_bytes()),
            )
    palette6 = collections["SDMAIN"]["!pal"][16:784]
    assert len(palette6) == 768 and max(palette6) <= 63
    rgb = np.array([round(c * 255 / 63) for c in palette6], np.uint8).reshape(256, 3)
    add_json(
        "original/palette.json",
        dict(
            vga_rgb_6bit=np.frombuffer(palette6, np.uint8).reshape(256, 3).tolist(),
            png_rgb_8bit=rgb.tolist(),
            expansion="round(component * 255 / 63)",
        ),
    )
    indexed("original/palette.png", np.arange(256, dtype=np.uint8).reshape(16, 16), rgb)
    cars = sorted({n[4:8] for n in collections if n.startswith("STDA")})
    records = []
    for car in cars:
        shapes = {}
        metadata = []
        for prefix in ["STDA", "STDB"]:
            container = collections[prefix + car]
            for key, data in container.items():
                if key.startswith("!"):
                    continue
                s = decode(data)
                shapes[key] = s
                kind = (
                    "and_mask"
                    if key in MASKS
                    else "runtime_scratch_buffer" if key in BUFFERS else "artwork"
                )
                relative = f"{car}/{prefix}/{key.rstrip()}.png"
                meta = {k: v for k, v in s.items() if k != "pixels"}
                meta.update(
                    resource_id=key,
                    container=prefix + car + ".PVS",
                    kind=kind,
                    path=relative,
                )
                indexed("original/" + relative, s["pixels"], rgb, metadata=meta)
                metadata.append(meta)
        palette = draft_palette(shapes, rgb, car)
        distances = (
            ((rgb[:, None].astype(np.int32) - palette[None, 1:].astype(np.int32)) ** 2)
            * np.array([2, 3, 1])
        ).sum(2)
        mapping = distances.argmin(1).astype(np.uint8) + 1
        add_json(
            f"converted/{car}/palette.json",
            dict(
                rgb=palette.tolist(),
                transparent_index=0,
                method=(
                    "Existing Indy draft palette"
                    if car == "PMIN"
                    else "Per-car weighted palette snapped to Genesis 3-bit RGB; black/white and used saturated accents reserved"
                ),
                source_to_target_indices=mapping.tolist(),
            ),
        )
        indexed(
            f"converted/{car}/palette.png",
            np.arange(16, dtype=np.uint8).reshape(1, 16),
            palette,
            bits=4,
        )
        for meta in metadata:
            s = shapes[meta["resource_id"]]
            if meta["kind"] == "and_mask":
                assert set(s["pixels"].ravel()) <= {0, 255}
                indexed(
                    "converted/" + meta["path"],
                    (s["pixels"] == 255).astype(np.uint8),
                    [(0, 0, 0), (255, 255, 255)],
                    bits=1,
                    metadata=dict(
                        **meta,
                        mask_meaning="0 clears; 1 preserves. Control mask, not artwork.",
                    ),
                )
            else:
                indexed(
                    "converted/" + meta["path"],
                    mapping[s["pixels"]],
                    palette,
                    bits=4,
                    metadata=dict(
                        **meta,
                        zero_note="Component black is opaque; consult its separate AND mask.",
                    ),
                )
        layouts = []
        for number, name in [(1, "left"), (2, "center"), (3, "right")]:
            canvas, alpha = assemble(shapes, number)
            unused = next(i for i in range(255, -1, -1) if i not in set(canvas[alpha]))
            source_pixels = canvas.copy()
            source_pixels[~alpha] = unused
            indexed(
                f"original/{car}/layout/{name}-320x200.png",
                source_pixels,
                rgb,
                transparent=unused,
                metadata=dict(
                    static_reference=True,
                    instruments="No runtime needles, steering dot, gear knob or digital speed",
                ),
            )
            target = mapping[canvas]
            target[~alpha] = 0
            indexed(
                f"converted/{car}/layout/{name}-320x200.png",
                target,
                palette,
                bits=4,
                transparent=0,
            )
            cropped = target[:, 32:288]
            indexed(
                f"converted/{car}/cropped/{name}-256x200.png",
                cropped,
                palette,
                bits=4,
                transparent=0,
            )
            layouts.append(
                dict(
                    state=name,
                    original_transparent_index=unused,
                    crop_source_rectangle=[32, 0, 288, 200],
                )
            )
        add_json(
            f"original/{car}/metadata.json",
            dict(
                car=car,
                resources=metadata,
                layouts=layouts,
                palette_maps={
                    prefix: {
                        k: list(v[16:])
                        for k, v in collections[prefix + car].items()
                        if k.startswith("!")
                    }
                    for prefix in ["STDA", "STDB"]
                },
            ),
        )
        add_json(
            f"converted/{car}/metadata.json",
            dict(
                car=car,
                components="Original dimensions and coordinates, no resampling or dithering added",
                masks="Separate two-entry indexed masks; 0=clear, 1=preserve",
                resources=metadata,
                layouts=layouts,
            ),
        )
        records.append(
            dict(
                car=car,
                bitmap_components=len(metadata),
                static_layouts=3,
                converted_crops=3,
            )
        )
    # Also deliver the actual cleaned Indy asset from the reviewed Genesis preview.
    current = ROOT / "build/cockpit-study/crop/cockpit-clean-crop-indexed.png"
    if current.exists():
        im = Image.open(current)
        palette = np.array(im.getpalette()[:48], np.uint8).reshape(16, 3)
        indexed(
            "converted/PMIN/reviewed-draft/center-256x200.png",
            np.asarray(im),
            palette,
            bits=4,
            transparent=0,
            metadata=dict(
                source=str(current.relative_to(ROOT)),
                source_sha256=digest(current.read_bytes()),
                description="Exact indexed pixels and palette from the reviewed cleaned crop; static 2000-RPM needle.",
            ),
        )
    add("README.txt", README.encode())
    assert digest(original.read_bytes()) == original_hash
    report = dict(
        archive_sha256=original_hash,
        containers=containers,
        cars=records,
        bitmap_components=sum(c["bitmap_components"] for c in records),
        indexed_pngs=sum(n.endswith(".png") for n in OUTPUTS),
        files={
            name: dict(bytes=len(data), sha256=digest(data))
            for name, data in sorted(OUTPUTS.items())
        },
    )
    add_json("manifest.json", report)
    # Preflight every destination before publishing anything. Never overwrite art.
    for name, data in OUTPUTS.items():
        p = DEST / name
        if p.exists() and p.read_bytes() != data:
            raise FileExistsError(f"Refusing to overwrite existing/edited file: {p}")
    for name, data in OUTPUTS.items():
        p = DEST / name
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            p.write_bytes(data)
    for name, data in OUTPUTS.items():
        assert (DEST / name).read_bytes() == data
    print(
        json.dumps(
            dict(
                destination=str(DEST),
                cars=len(cars),
                components=report["bitmap_components"],
                indexed_pngs=report["indexed_pngs"],
                files=len(OUTPUTS),
            ),
            indent=2,
        )
    )


README = """STUNTS COCKPIT ARTWORK — EDITING EXPORT

original/ contains original VGA colours and pixel indices, at native sizes.
converted/ contains draft Genesis-palette conversions. Nothing is resampled.
All PNGs are indexed PNG (colour type 3), not RGB/RGBA PNGs.

START HERE
  original/PMIN/layout/center-320x200.png
  converted/PMIN/cropped/center-256x200.png
  converted/PMIN/reviewed-draft/center-256x200.png

The reviewed-draft Indy file is the cleaned crop shown over the Genesis capture.
The other converted files are fresh colour-reduction drafts, without descreening
or re-lettering. Each car has its own palette; PMIN uses the existing draft palette.

CAR DIRECTORIES
  ANSX Acura NSX                 AUDI Audi Quattro Sport
  COUN Lamborghini Countach      FGTO Ferrari GTO
  JAGU Jaguar XJR9               LANC Lancia Delta Integrale
  LM02 Lamborghini LM-002        P962 Porsche 962
  PC04 Porsche Carrera 4         PMIN Porsche/March Indy
  VETT Corvette ZR1

PER-CAR CONTENTS
  STDA/     Dashboard, roof (if any), wheel states, instruments, gearbox, masks.
  STDB/     Gear knob, steering indicator, digits (where present), masks/buffers.
  layout/   Assembled static left/center/right references at 320x200.
  cropped/  Converted references cropped to source x=32..287, at 256x200.
  metadata.json preserves original positions, anchors, identifiers/layout flags.

ORIGINAL COLOURS
The complete 256-entry VGA palette is retained in every original PNG, including
duplicate colours and unused entries. Source six-bit DAC values are preserved in
original/palette.json; PNG RGB uses round(channel * 255 / 63). No index remapping
is performed. Storage interleaving/transposition is losslessly normalized so the
PNGs appear correctly in an image editor. Original palette maps are in metadata.

MASKS AND TRANSPARENCY
Original component PNGs are opaque: index 0 is normally black, NOT transparency.
The game uses separate AND masks followed by OR artwork. Files named dasm,
inm1, inm3, dota and gnab are AND control masks. Their converted versions use a
separate two-entry black/white palette: 0 clears, 1 preserves. Do not paint these
with the cockpit colour palette. dot1/dot2 are original runtime scratch buffers,
included for completeness; their stored pixels are not authoritative artwork.

Assembled original layouts use an otherwise unused original palette index for
transparency; its number is in metadata.json. Converted layouts/crops use index 0
for transparency and indices 1..15 for opaque colours, including opaque black at
index 1. Converted components retain opaque black; use their AND mask when needed.
Static layouts omit runtime needles, steering indicators, gear knobs and digital
speed. They are editing references, not complete running-game screenshots.

EDITING
Keep PNGs indexed when saving. Prefer nearest-neighbour display zoom and disable
automatic palette optimisation/remapping if you want to retain index meanings.
The component exports keep all original pixels. Converted cropped references
remove 32 columns per side and can cut off instruments or gearbox parts; edit or
reposition the separately exported components as needed. No aspect correction is
baked in. We will handle native pixels and final display proportions separately.

The exporter is tools/export_cockpits.py. It verifies PNG indices/palettes and
refuses to overwrite any file whose bytes differ, protecting your touch-ups.
manifest.json records the initial export hashes. No ROM/game integration occurs.
"""


if __name__ == "__main__":
    main()
