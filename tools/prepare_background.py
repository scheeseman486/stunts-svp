#!/usr/bin/env python3
"""Convert local Stunts panorama resources to a deduplicated Genesis tilemap."""
from pathlib import Path
import hashlib, json, struct, subprocess, zipfile, os
from build_lock import exclusive_lock
from inspect_assets import resources
from convert_models import PALETTE
from background_preshear import generate

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "generated/background-assets"


def atomic_write(path, data):
    temporary = path.with_name(path.name + "." + str(os.getpid()) + ".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)


def main(theme=None):
    theme = theme or os.environ.get("BACKGROUND_THEME")
    OUT.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ROOT / "DOS/STUNTS11.zip") as z:
        if theme is None:
            theme = ["DESERT", "TROPICAL", "ALPINE", "CITY", "COUNTRY"][
                z.read("DEFAULT.RPL")[926]
            ]
        for name in [theme, "SDMAIN"]:
            p = OUT / (name + ".PVS")
            p.write_bytes(z.read(name + ".PVS"))
            subprocess.run(
                [
                    str(ROOT / "third_party/stunpack/src/stunpack"),
                    "-q",
                    str(p),
                    str(p.with_suffix(".VSH")),
                ],
                check=True,
            )
    pal = dict(resources((OUT / "SDMAIN.VSH").read_bytes()))["!pal"][16:784]
    rgb = [tuple(round(c * 255 / 63) for c in pal[i : i + 3]) for i in range(0, 768, 3)]
    mapping = [
        min(
            range(1, 16),
            key=lambda j: sum((a - b) ** 2 for a, b in zip(color, PALETTE[j])),
        )
        for color in rgb
    ]
    mapping[117] = 13
    # Keep the complete heading cycle. A 416px period is the nearest native
    # 16px pair to 512 * 256/320; compacting the art and its angular travel by
    # the same 13/16 avoids changing the landmarks' compass directions.
    panorama_width = 416
    source = [[13] * 1024 for _ in range(256)]
    for y in range(96, 256):
        source[y] = [10] * 1024
    images = dict(resources((OUT / (theme + ".VSH")).read_bytes()))
    shapes = []
    for name, start in zip(["scen", "sce2", "sce3", "sce4"], [0, 320, 512, 832]):
        data = images[name]
        w, h = struct.unpack_from("<HH", data)
        assert len(data) >= 16 + w * h
        assert data[12:16] == bytes([1, 2, 4, 8]), data[:16].hex()
        shapes.append(dict(name=name, width=w, height=h, offset=start))
        for y in range(h):
            for x in range(w):
                source[96 - h + y][start + x] = mapping[data[16 + y * w + x]]
    pixels = [[row[(x % panorama_width) * 1024 // panorama_width]
               for x in range(512)] for row in source]
    tiles = [bytes([0xDD] * 32), bytes([0xAA] * 32)]
    names = []
    for ty in range(32):
        for tx in range(64):
            tile = bytes(
                (pixels[ty * 8 + y][tx * 8 + x] << 4)
                | pixels[ty * 8 + y][tx * 8 + x + 1]
                for y in range(8)
                for x in range(0, 8, 2)
            )
            if tile not in tiles:
                tiles.append(tile)
            names.append(0x740 + tiles.index(tile))
    assert len(tiles) <= 160, len(tiles)
    patterns = b"".join(tiles).ljust(5120, b"\0")
    nametable = struct.pack(">2048H", *names)
    atomic_write(OUT / "patterns.bin", patterns)
    atomic_write(OUT / "map.bin", nametable)
    preshear = generate(pixels, panorama_width)
    reference = generate(pixels, panorama_width, reference=True)
    preshear["counts_data"] = struct.pack(">2H", preshear["counts"]["common_tiles"], preshear["counts"]["mutable_tiles"])
    for name in ["common", "banks", "maps", "patches"]:
        atomic_write(OUT / ("preshear-" + name + ".bin"), preshear[name])

    def array(name, values):
        return (
            "static const u16 "
            + name
            + "[]"
            + (' __attribute__((section(".assets")))' if name in ["background_common", "background_banks", "background_maps", "background_patches"] else "")
            + " = {\n"
            + ",\n".join(
                ",".join(str(v) for v in values[i : i + 16])
                for i in range(0, len(values), 16)
            )
            + "\n};\n"
        )

    atomic_write(
        OUT / "assets.h",
        (
            "#ifndef STUNTS_BG_ASSETS_H\n#define STUNTS_BG_ASSETS_H\n"
            + array("background_patterns", struct.unpack(">2560H", patterns))
            + array("background_names", names)
            + "".join(("#ifdef BACKGROUND_PATCH_REFERENCE\n"
                       + array("background_patches", struct.unpack(">" + str(len(reference[name]) // 2) + "H", reference[name]))
                       + "#else\n" if name == "patches" else "")
                      + array("background_" + name,
                            struct.unpack(">" + str(len(preshear[name]) // 2) + "H", preshear[name]))
                      + ("#endif /* BACKGROUND_PATCH_REFERENCE */\n" if name == "patches" else "")
                      for name in ["common", "banks", "maps", "patches", "counts_data"])
            + "#endif\n"
        ).encode(),
    )
    report = dict(
        theme=theme,
        shapes=shapes,
        source_panorama_width=1024,
        target_width=512,
        panorama_period=panorama_width,
        horizontal_scale=[13, 32],
        previous_period=512,
        cadence_reduction_percent=18.75,
        horizon=96,
        tiles=len(tiles),
        pattern_bytes=5120,
        map_bytes=4096,
        preshear=preshear["counts"],
        archive_sha256=hashlib.sha256(
            (ROOT / "DOS/STUNTS11.zip").read_bytes()
        ).hexdigest(),
    )
    atomic_write(OUT / "assets.json", (json.dumps(report, indent=2) + "\n").encode())
    print(json.dumps(report))


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with exclusive_lock(OUT / ".generation.lock"):
        main()
