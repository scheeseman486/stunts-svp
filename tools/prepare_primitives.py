#!/usr/bin/env python3
"""Build a diagnostic cartridge's original-format primitive fixtures."""
from pathlib import Path
import json
import math
import struct
import convert_models as converter
from primitive_fixtures import cases, source_shape

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build/primitives"


def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    header = [
        '#include "engine/geometry.h"',
        '#define ASSET __attribute__((section(".assets")))',
    ]
    models = {}
    descriptions = []
    for i, (name, primitives) in enumerate(cases()):
        raw = source_shape(primitives)
        (BUILD / f"{i}.3sh").write_bytes(raw)
        model = converter.convert(raw, 0, [1 + (j % 15) for j in range(129)])
        models[f"case_{i}"] = model
        header.extend(converter.model_declarations(f"case_{i}", model))
        descriptions.append(
            {"case": i, "name": name, "source_primitives": len(primitives)}
        )
    header.append(
        "static const Mesh *const primitive_meshes[12]={"
        + ",".join("&mesh_case_" + str(i) for i in range(12))
        + "};"
    )
    header.append(
        "const s16 scene_sine[1024]={"
        + ",".join(
            str(round(math.sin(i * math.tau / 1024) * 16384)) for i in range(1024)
        )
        + "};"
    )
    cram = [
        round(r * 7 / 255) * 2 + round(g * 7 / 255) * 32 + round(b * 7 / 255) * 512
        for r, g, b in converter.PALETTE
    ]
    header.append(
        "static const u16 scene_palette[16]={" + ",".join(map(str, cram)) + "};"
    )
    (BUILD / "models.h").write_text("\n".join(header) + "\n")
    (BUILD / "models.json").write_text(
        json.dumps({"models": models, "palette": converter.PALETTE}, indent=2) + "\n"
    )
    (BUILD / "cases.json").write_text(json.dumps(descriptions, indent=2) + "\n")
    for detail in [0, 1]:
        for i in range(12):
            # Oracle input: count, then position XYZ, resource length, resource.
            raw = (BUILD / f"{i}.3sh").read_bytes()
            objects = 2 if i == 7 else 1
            data = struct.pack("<HH", objects, detail)
            for k in range(objects):
                r = source_shape(cases()[i][1], k)
                data += struct.pack("<hhhH", 0, 0, k * 1000, len(r)) + r
            (BUILD / f"{detail}-{i}.case").write_bytes(data)


if __name__ == "__main__":
    main()
