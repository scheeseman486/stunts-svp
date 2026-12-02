#!/usr/bin/env python3
"""Packed colour-pair/phase/transparent-nibble diagnostic data."""
from pathlib import Path
from itertools import combinations_with_replacement
import json
import math
import convert_models as converter

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build/shades"


def add(model, points, color, flags, primitive):
    first = len(model["vertices"])
    model["vertices"].extend(points)
    anchor = len(model["vertices"])
    model["vertices"].append(
        [int(sum(v[a] for v in points) / len(points)) for a in range(3)]
    )
    groups = (
        [[first, first + 1, first + 2], [first, first + 2, first + 3]]
        if len(points) == 4
        else [list(range(first, first + len(points)))]
    )
    for indices in groups:
        model["faces"].append(
            {
                "vertices": indices,
                "color": color,
                "flags": flags,
                "material": 0,
                "depth_vertex": anchor,
                "queue_tag": primitive | (primitive << 8),
            }
        )


def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    models = {}
    pairs = list(combinations_with_replacement(range(16), 2))
    for checker in [0, 1]:
        model = {"vertices": [], "faces": []}
        for i, (a, b) in enumerate(pairs):
            color = a if a == b else (a << 4) | b if a else b << 4
            left = (i % 16) * 16
            top = (i // 16) * 16 + 8
            points = [
                [x - 128, 80 - y, 168]
                for x, y in [
                    (left, top),
                    (left + 12, top),
                    (left + 12, top + 12),
                    (left, top + 12),
                ]
            ]
            add(model, points, color, 1 | (4 if checker else 0), i)
        models[f"grid_{checker}"] = model
        probes = {"vertices": [], "faces": []}
        for i in range(8):
            x = i * 4
            y = i % 2
            add(
                probes,
                [[x - 130, 80 - y, 168], [x - 112, 72 - y, 168]],
                0x15 if i & 1 else 0x10,
                1 | (4 if checker else 0),
                i,
            )
        for i in range(8):
            add(
                probes,
                [[i - 128, 80 - (i & 1), 168]],
                0x10 if i & 1 else 0x7C,
                1 | (4 if checker else 0),
                i + 8,
            )
        models[f"probes_{checker}"] = probes
    header = [
        '#include "engine/geometry.h"',
        '#define ASSET __attribute__((section(".assets")))',
    ]
    for name, model in models.items():
        header.extend(converter.model_declarations(name, model))
    header.append(
        "static const Mesh *const shade_grids[2]={&mesh_grid_0,&mesh_grid_1};"
    )
    header.append(
        "static const Mesh *const shade_probes[2]={&mesh_probes_0,&mesh_probes_1};"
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
        json.dumps(
            {"models": models, "palette": converter.PALETTE, "pairs": pairs}, indent=2
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
