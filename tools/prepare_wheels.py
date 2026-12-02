#!/usr/bin/env python3
"""Build isolated original-format wheels at useful projected sizes and limits."""
from pathlib import Path
import json
import math
import struct
import convert_models as converter

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build/wheels"


def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    header = [
        '#include "engine/geometry.h"',
        '#define ASSET __attribute__((section(".assets")))',
    ]
    models = {}
    mapping = [1] * 129
    mapping[39], mapping[40] = 0x12, 4
    for i, radius in enumerate([6, 36, 32, 64, 64, 64, 64, 64, 64, 64, 6, 32]):
        width = max(4, radius // 2)
        vertices = [
            (0, 0, 0),
            (0, radius, 0),
            (0, 0, -radius),
            (width, 0, 0),
            (width, radius, 0),
            (width, 0, -radius),
        ]
        # The eight resource box corners precede the six original control points.
        vertices = [
            (x, y, z)
            for y in [-radius, radius]
            for z in [-radius, radius]
            for x in [0, width]
        ] + vertices
        raw = bytes([14, 1, 1, 0]) + b"".join(struct.pack("<hhh", *p) for p in vertices)
        raw += struct.pack("<II", 0xFFFFFFFF, 0) + bytes(
            [12, 0, 38, 8, 9, 10, 11, 12, 13]
        )
        model = converter.convert(raw, 0, mapping)
        models[f"wheel_{i}"] = model
        header.extend(converter.model_declarations(f"wheel_{i}", model))
    header.append(
        "static const Mesh *const wheel_meshes[12]={"
        + ",".join(f"&mesh_wheel_{i}" for i in range(12))
        + "};"
    )
    header.append(
        "const s16 scene_sine[1024]={"
        + ",".join(
            str(round(math.sin(i * math.tau / 1024) * 16384)) for i in range(1024)
        )
        + "};"
    )
    header.append(
        "static const u16 scene_palette[16]={"
        + ",".join(
            str(
                round(r * 7 / 255) * 2
                + round(g * 7 / 255) * 32
                + round(b * 7 / 255) * 512
            )
            for r, g, b in converter.PALETTE
        )
        + "};"
    )
    (BUILD / "models.h").write_text("\n".join(header) + "\n")
    (BUILD / "models.json").write_text(
        json.dumps({"models": models, "palette": converter.PALETTE}, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
