#!/usr/bin/env python3
"""Convert original local meshes to native-endian-neutral C data and metadata.

The generated geometry contains original game assets and remains under build/.
Source primitive types/materials/culling masks remain in the metadata sidecar.
"""
from pathlib import Path
from collections import Counter
import hashlib
import json
import math
import re
import struct
import zipfile
import subprocess
from inspect_assets import resources

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build/scene"
PALETTE = [
    (0, 0, 0),
    (0, 0, 0),
    (73, 73, 73),
    (146, 146, 146),
    (255, 255, 255),
    (255, 36, 36),
    (109, 0, 0),
    (0, 36, 146),
    (73, 146, 219),
    (0, 73, 0),
    (36, 146, 36),
    (109, 73, 36),
    (219, 182, 109),
    (109, 182, 255),
    (255, 219, 36),
    (182, 36, 182),
]


def material_tables():
    text = (
        ROOT / "third_party/restunts-bb11/src/restunts/c/data/full_data.c"
    ).read_text()
    body = text.split("legacy_s16 material_color_list[SHAPE3D_MATERIAL_COUNT] = {", 1)[
        1
    ].split("};", 1)[0]
    body = body.split("#else", 1)[1].split("#endif", 1)[0]
    colors = [int(x) for x in re.findall(r"-?\d+", body)]
    assert len(colors) == 129
    with zipfile.ZipFile(ROOT / "DOS/STUNTS11.zip") as archive:
        packed = BUILD / "SDMAIN.PVS"
        packed.write_bytes(archive.read("SDMAIN.PVS"))
    raw = packed.with_suffix(".VSH")
    subprocess.run(
        [str(ROOT / "third_party/stunpack/src/stunpack"), "-q", str(packed), str(raw)],
        check=True,
    )
    palette = dict(resources(raw.read_bytes()))["!pal"][16 : 16 + 768]
    assert len(palette) == 768
    rgb = [
        tuple(round(palette[i + j] * 255 / 63) for j in range(3))
        for i in range(0, 768, 3)
    ]
    # Static model paint, like VR: solid palette entries or a 50/50 pair.
    # Fit emitted light, with a small contrast penalty to avoid noisy mixtures.
    linear = [[(c / 255) ** 2.2 for c in p] for p in PALETTE]
    mapping = []
    for color in colors:
        target = [(c / 255) ** 2.2 for c in rgb[color]]

        def cost(pair):
            a, b = pair
            error = sum(
                ((linear[a][j] + linear[b][j]) / 2 - target[j]) ** 2 for j in range(3)
            )
            contrast = sum((linear[a][j] - linear[b][j]) ** 2 for j in range(3))
            return error + 0.01 * contrast

        a, b = min(((a, b) for a in range(1, 16) for b in range(a, 16)), key=cost)
        mapping.append(a if a == b else (a << 4) | b)
    return mapping, colors, rgb


def pattern_word(color, flags=0):
    if color < 16:
        return color * 0x1111
    # VR checker: colour 1 at odd x+y, colour 2 at even x+y.
    pair = ((color & 15) << 4) | (color >> 4) if flags & 4 else color
    return pair * 0x0101


def triangulate(indices, vertices):
    """Ear clipping in the polygon's dominant plane; preserve winding."""
    if len(indices) == 3:
        return [indices]
    normal = [0, 0, 0]
    for a, b in zip(indices, indices[1:] + indices[:1]):
        p, q = vertices[a], vertices[b]
        normal[0] += (p[1] - q[1]) * (p[2] + q[2])
        normal[1] += (p[2] - q[2]) * (p[0] + q[0])
        normal[2] += (p[0] - q[0]) * (p[1] + q[1])
    drop = max(range(3), key=lambda i: abs(normal[i]))
    axes = [i for i in range(3) if i != drop]
    points = {i: (vertices[i][axes[0]], vertices[i][axes[1]]) for i in indices}
    cross = lambda a, b, c: (points[b][0] - points[a][0]) * (
        points[c][1] - points[a][1]
    ) - (points[b][1] - points[a][1]) * (points[c][0] - points[a][0])
    area = sum(
        points[a][0] * points[b][1] - points[b][0] * points[a][1]
        for a, b in zip(indices, indices[1:] + indices[:1])
    )
    if area == 0:
        return []
    sign = 1 if area > 0 else -1
    pending = list(indices)
    result = []
    while len(pending) > 3:
        found = False
        for k, b in enumerate(pending):
            a, c = pending[k - 1], pending[(k + 1) % len(pending)]
            value = cross(a, b, c) * sign
            if value == 0:
                pending.pop(k)
                found = True
                break
            if value < 0:
                continue
            if any(
                cross(a, b, p) * sign >= 0
                and cross(b, c, p) * sign >= 0
                and cross(c, a, p) * sign >= 0
                for p in pending
                if p not in (a, b, c)
            ):
                continue
            result.append([a, b, c])
            pending.pop(k)
            found = True
            break
        if not found:
            raise ValueError("Non-simple polygon or unresolved ear")
    if len(pending) == 3 and cross(*pending):
        result.append(pending)
    return result


def convert(data, paint, mapping):
    nv, np, npaint, reserved = data[:4]
    vertices = [list(struct.unpack_from("<hhh", data, 4 + i * 6)) for i in range(nv)]
    front = struct.unpack_from("<" + "I" * np, data, 4 + nv * 6)
    back = struct.unpack_from("<" + "I" * np, data, 4 + nv * 6 + np * 4)
    cursor = 4 + nv * 6 + np * 8
    faces = []
    primitives = []
    degenerate = 0
    anchor = None
    anchor_primitive = None
    depth_vertex = None
    parent_primitive = 255

    def face(indices, flags, material):
        nonlocal degenerate
        if material >= len(mapping):
            raise ValueError("Material outside declared original table")
        if len(indices) < 3:
            triangles = [indices]
        else:
            triangles = triangulate(indices, vertices)
        if not triangles:
            degenerate += 1
        for triangle in triangles:
            faces.append(
                {
                    "vertices": triangle,
                    "flags": flags | (4 if mapping[material] > 15 else 0),
                    "material": material,
                    "color": mapping[material],
                    "depth_vertex": depth_vertex,
                    "source_primitive": p,
                    "anchor_primitive": anchor_primitive,
                    "queue_tag": p | (parent_primitive << 8),
                }
            )

    for p in range(np):
        kind, flags = data[cursor : cursor + 2]
        assert flags & ~3 == 0, "Unknown original primitive flags"
        materials = list(data[cursor + 2 : cursor + 2 + npaint])
        count = kind if 1 <= kind <= 10 else {11: 2, 12: 6}.get(kind, 0)
        cursor += 2 + npaint
        indices = list(data[cursor : cursor + count])
        cursor += count
        if any(i >= nv for i in indices):
            raise ValueError("Invalid source index")
        material = materials[paint % npaint]
        if not (flags & 2):
            parent_primitive = p
        # Every primitive keeps its own depth. Flag 2 changes insertion, not Z.
        anchor = len(vertices)
        anchor_primitive = p
        vertices.append(
            [
                int(sum(vertices[i][axis] for i in indices) / len(indices))
                for axis in range(3)
            ]
        )
        depth_vertex = anchor
        primitives.append(
            {
                "kind": kind,
                "flags": flags,
                "materials": materials,
                "indices": indices,
                "cull_front": front[p],
                "cull_back": back[p],
            }
        )
        if 1 <= kind <= 10:
            face(indices, flags, material)
        elif kind == 12:
            # Keep one original wheel primitive. Projection and perimeter
            # construction replace 48 generated cylinder triangles per wheel.
            if indices[:3] != list(range(indices[0], indices[0] + 3)) or indices[
                3:
            ] != list(range(indices[3], indices[3] + 3)):
                first = len(vertices)
                vertices.extend([vertices[i].copy() for i in indices])
                indices = list(range(first, first + 6))
            faces.append(
                {
                    "vertices": indices,
                    "count": 12,
                    "flags": flags | (4 if mapping[material] > 15 else 0),
                    "material": material,
                    "color": mapping[material],
                    "wheel_colors": (mapping[min(material + 1, 128)] << 8)
                    | mapping[min(material + 2, 128)],
                    "depth_vertex": depth_vertex,
                    "source_primitive": p,
                    "anchor_primitive": p,
                    "queue_tag": p | (parent_primitive << 8),
                }
            )
        elif kind == 11:
            center = vertices[indices[0]]
            edge = vertices[indices[1]]
            radius = round(math.sqrt(sum((center[j] - edge[j]) ** 2 for j in range(3))))
            ids = []
            for axis in range(3):
                for sign in (-1, 1):
                    point = center.copy()
                    point[axis] += sign * radius
                    ids.append(len(vertices))
                    vertices.append(point)
            for x in (0, 1):
                for y in (2, 3):
                    for z in (4, 5):
                        triangle = [ids[x], ids[y], ids[z]]
                        p0, p1, p2 = [vertices[i] for i in triangle]
                        u = [p1[j] - p0[j] for j in range(3)]
                        v = [p2[j] - p0[j] for j in range(3)]
                        normal = [
                            u[1] * v[2] - u[2] * v[1],
                            u[2] * v[0] - u[0] * v[2],
                            u[0] * v[1] - u[1] * v[0],
                        ]
                        if sum(normal[j] * (p0[j] - center[j]) for j in range(3)) < 0:
                            triangle.reverse()
                        face(triangle, 0, material)
        elif kind != 0:
            raise ValueError("Unsupported primitive " + str(kind))
    assert (
        len(vertices) < 768
        and len(faces) <= 512
        and all(1 <= f["color"] <= 255 for f in faces)
    )
    return {
        "vertices": vertices,
        "faces": faces,
        "source_primitives": primitives,
        "degenerate_polygons": degenerate,
        "source_vertex_count": nv,
        "source_primitive_count": np,
        "paint": paint % npaint,
    }


def model_declarations(name, model, *, wide_quads=False):
    header = []
    header.append(f"static const Vec3 {name}_vertices[] ASSET={{")
    header += ["{" + ",".join(map(str, v)) + "}," for v in model["vertices"]]
    header.append("};")
    header.append(f"static const Face {name}_faces[] ASSET={{")
    for f in model["faces"]:
        indices = f["vertices"] + [0] * (6 - len(f["vertices"]))
        header.append(
            "{{"
            + ",".join(map(str, indices))
            + "},"
            + ",".join(
                map(
                    str,
                    [
                        f.get("count", len(f["vertices"])),
                        f["flags"],
                        f["color"],
                        f["material"],
                        f["depth_vertex"],
                        f["queue_tag"],
                        f.get("wheel_colors", 0),
                    ],
                )
            )
            + "},"
        )
    header.append("};")
    header.append(f"static const u16 {name}_svp_faces[] ASSET={{")
    for face in model["faces"]:
        if face.get("count") == 12:
            # Wheel descriptors use two contiguous control triples, plus three
            # paints. The geometry overlay expands this directly on the SSP.
            header.append(
                ",".join(
                    map(
                        str,
                        [
                            12,
                            face["flags"],
                            pattern_word(face["color"], face["flags"]),
                            face["vertices"][0] * 6,
                            face["vertices"][3] * 6,
                            pattern_word(face["wheel_colors"] & 255, 4),
                            pattern_word(face["wheel_colors"] >> 8, 4),
                            face["queue_tag"],
                        ],
                    )
                )
                + ","
            )
            continue
        indices = face["vertices"][:3] + [0] * (3 - len(face["vertices"][:3]))
        svp_flags=face["flags"]
        if len(face["vertices"])==4:
            fourth=face["vertices"][3]*(1 if wide_quads else 6)
            assert fourth<=255
            svp_flags|=fourth<<8
        header.append(
            ",".join(
                map(
                    str,
                    [
                        face.get("count", len(face["vertices"])),
                        svp_flags,
                        pattern_word(face["color"], face["flags"]),
                    ]
                    + [i * 6 for i in indices]
                    + [face["depth_vertex"] * 6, face["queue_tag"]],
                )
            )
            + ","
        )
    header.append("};")
    header.append(
        f'static const Mesh mesh_{name} ASSET={{{name}_vertices,{name}_faces,{len(model["vertices"])},{len(model["faces"])},{name}_svp_faces,0}};'
    )
    return header


def main():
    global BUILD
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=BUILD)
    BUILD = parser.parse_args().output.resolve()
    BUILD.mkdir(parents=True, exist_ok=True)
    mapping, colors, rgb = material_tables()
    selected = [
        ("road", "GAME1", "road"),
        ("ramp", "GAME2", "ramp"),
        ("loop", "GAME1", "loop"),
        ("pmin", "STPMIN", "car1"),
        ("pmin_low", "STPMIN", "car2"),
    ]
    models = {}
    header = [
        "/* Generated locally from supplied Stunts data. Do not redistribute with source. */",
        '#include "engine/geometry.h"',
        '#define ASSET __attribute__((section(".assets")))',
    ]
    manifest = []
    for name, container, key in selected:
        raw = (ROOT / "work/assets" / f"{container}.3SH").read_bytes()
        data = dict(resources(raw))[key]
        model = convert(data, 0, mapping)
        models[name] = model
        header.extend(model_declarations(name, model))
        manifest.append(
            {
                "name": name,
                "container": container + ".P3S",
                "resource": key,
                "source_sha256": hashlib.sha256(data).hexdigest(),
                "vertices": len(model["vertices"]),
                "faces": len(model["faces"]),
                "primitive_types": dict(
                    Counter(p["kind"] for p in model["source_primitives"])
                ),
                "degenerate_polygons": model["degenerate_polygons"],
            }
        )
    sine = [round(math.sin(i * math.tau / 1024) * 16384) for i in range(1024)]
    header.append("const s16 scene_sine[1024]={" + ",".join(map(str, sine)) + "};")
    cram = [
        (
            (round(r / 255 * 7) << 1)
            | (round(g / 255 * 7) << 5)
            | (round(b / 255 * 7) << 9)
        )
        for r, g, b in PALETTE
    ]
    header.append(
        "static const u16 scene_palette[16]={" + ",".join(map(str, cram)) + "};"
    )
    (BUILD / "models.h").write_text("\n".join(header) + "\n")
    (BUILD / "models.json").write_text(
        json.dumps(
            {"models": models, "palette": PALETTE, "material_mapping": mapping},
            indent=2,
        )
        + "\n"
    )
    report = {
        "date": "2026-11-08",
        "models": manifest,
        "source_material_vga_indices": colors,
        "world_palette": PALETTE,
        "material_mapping": mapping,
        "generated_header_sha256": hashlib.sha256(
            (BUILD / "models.h").read_bytes()
        ).hexdigest(),
        "approximations": [
            "Original screen-space wheel controls/perimeters; compact convex silhouette and rim fills",
            "Octahedron spheres",
            "Flat material colors; original pattern metadata retained",
            "Geometric culling replaces original precomputed angular masks",
            "Source primitive centroid depth anchors are quantized to whole model units",
            "Child primitives retain their own depth and source parent identity for bounded cursor insertion and visibility suppression",
        ],
    }
    (ROOT / "docs/implementation/model-conversion.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
