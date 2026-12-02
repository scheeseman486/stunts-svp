#!/usr/bin/env python3
"""Build DEFAULT track instances and exact original-oracle render poses.

Tables are read from the pinned recovered source. Original assets and serialized
oracle states are read-only inputs; reusable game data stays under generated/track.
"""
from pathlib import Path
import ast
from collections import Counter
import hashlib
import json
import math
import re
import struct
import zipfile
import convert_models as converter
from ordering_fixtures import windmill_states
from inspect_assets import resources

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "generated/track"
SOURCE = ROOT / "third_party/restunts-bb11/src/restunts/c"


def body(text, marker):
    return text.split(marker, 1)[1].split("};", 1)[0]


def expression(text):
    values = {
        "ANGLE_QUARTER_TURN": 256,
        "ANGLE_HALF_TURN": 512,
        "ANGLE_THREE_QUARTER_TURN": 768,
    }
    return values[text.strip()] if text.strip() in values else int(text.strip())


def objects(text, marker, count):
    result = []
    for row in re.findall(r"\{([^{}]*)\}", body(text, marker)):
        fields = [x.strip() for x in row.split(",")]
        assert len(fields) == 10, fields
        shape = lambda x: (
            65535
            if x.strip() == "0"
            else int(re.search(r"(?:TRACK_SHAPE\(|game3dshapes\[)(\d+)", x).group(1))
        )
        result.append(
            {
                "yaw": expression(fields[1]),
                "high": shape(fields[2]),
                "low": shape(fields[3]),
                "overlay": expression(fields[4]),
                "paint": expression(fields[5]),
                "unsorted": expression(fields[6]),
                "multi": expression(fields[7]),
                "physical": expression(fields[8]),
            }
        )
    assert len(result) == count, (marker, len(result))
    return result


def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    converter.BUILD = BUILD
    mapping, colors, rgb = converter.material_tables()
    strings = (SOURCE / "data/full_strings.c").read_text()
    tokens = re.findall(
        r"'(?:\\.|[^'])'|(?<![A-Za-z])\b0\b", body(strings, "game_shape_names[580] = {")
    )
    names = bytes(0 if t == "0" else ord(ast.literal_eval(t)) for t in tokens)
    assert len(names) == 580
    names = [names[i : i + 4].decode("ascii") for i in range(0, len(names), 5)]
    types = objects(
        (SOURCE / "headless/headless_trackdata.c").read_text(),
        "struct TRACKOBJECT trkObjectList[215] = {",
        215,
    )
    terrains = objects(
        (SOURCE / "data/full_data.c").read_text(),
        "struct TRACKOBJECT terrain_scene_objects[19] = {",
        19,
    )
    util = (SOURCE / "trkutil.c").read_text()
    hill_pieces = [
        list(map(int, re.findall(r"\d+", row)))
        for row in re.findall(
            r"\{([^{}]*)\}",
            body(
                util,
                "hillroad_pieces[HILLROAD_TERRAIN_COUNT][HILLROAD_PIECE_VARIANT_COUNT] = {",
            ),
        )
    ]
    hill_shapes = [
        list(map(int, re.findall(r"\d+", row)))
        for row in re.findall(
            r"\{([^{}]*)\}",
            body(
                util,
                "hillroad_shapes[HILLROAD_TERRAIN_COUNT][HILLROAD_SHAPE_COUNT] = {",
            ),
        )
    ]
    assert len(hill_pieces) == len(hill_shapes) == 4
    with zipfile.ZipFile(ROOT / "DOS/STUNTS11.zip") as archive:
        replay = archive.read("DEFAULT.RPL")
    elements = replay[26:926]
    terrain_bytes = replay[927:1827]
    assert len(elements) == len(terrain_bytes) == 900
    resolved = []
    required = set()
    for row in range(30):
        for column in range(30):
            element = elements[row * 30 + column]
            terrain = terrain_bytes[(29 - row) * 30 + column]
            if element not in (253, 254, 255) and element and 7 <= terrain <= 10:
                variants = hill_pieces[terrain - 7]
                element = (
                    hill_shapes[terrain - 7][min(3, variants.index(element))]
                    if element in variants
                    else 0
                )
            if element and element < 215:
                required.add(element)
            resolved.append(element)
    pending = list(required)
    while pending:
        overlay = types[pending.pop()]["overlay"]
        if 0 < overlay < 215 and overlay not in required:
            required.add(overlay)
            pending.append(overlay)
    containers = {
        name: dict(resources((ROOT / "work/assets" / f"{name}.3SH").read_bytes()))
        for name in ["GAME1", "GAME2", "STPMIN"]
    }
    models = {}
    registry = []
    cache = {}
    missing = []

    def ensure(shape, paint=0, container=None, key=None):
        if key is None:
            if shape == 65535:
                return 65535
            if shape >= 116:
                missing.append(shape)
                return 65535
            key = names[shape]
            container = "GAME1" if key in containers["GAME1"] else "GAME2"
        data = containers[container][key]
        paint = paint % data[2]
        identity = (container, key, paint)
        if identity in cache:
            return cache[identity]
        name = f"model_{len(registry):03d}"
        model = converter.convert(data, paint, mapping)
        model.update(
            container=container,
            resource=key,
            source_sha256=hashlib.sha256(data).hexdigest(),
        )
        model["radius"] = math.ceil(
            math.sqrt(max(sum(c * c for c in p) for p in model["vertices"]))
        )
        models[name] = model
        cache[identity] = len(registry)
        registry.append(name)
        return cache[identity]

    car_high = ensure(0, container="STPMIN", key="car1")
    car_low = ensure(0, container="STPMIN", key="car2")
    # The fixed 256x160 chase view needs the original wheels but gains little
    # from the detailed body. Preserve car1 for close diagnostics and combine
    # its four wheel controls with car2's coarse body for normal play.
    source_high = models[registry[car_high]]
    source_low = models[registry[car_low]]
    chase = {
        "vertices": [],
        "faces": [],
        "source_primitives": [],
        "paint": 0,
        "container": "STPMIN",
        "resource": "car2+car1-wheels",
        "wheel_source_sha256": source_high["source_sha256"],
        "body_source_sha256": source_low["source_sha256"],
    }
    lookup = {}

    def vertex(p):
        key = tuple(p)
        if key not in lookup:
            lookup[key] = len(chase["vertices"])
            chase["vertices"].append(p.copy())
        return lookup[key]

    for source, wheel_only, offset in [(source_high, True, 0), (source_low, False, 4)]:
        for f in source["faces"]:
            if wheel_only and f.get("count") != 12:
                continue
            own, parent = f["queue_tag"] & 255, f["queue_tag"] >> 8
            if wheel_only:
                first = len(chase["vertices"])
                chase["vertices"] += [
                    source["vertices"][v].copy() for v in f["vertices"]
                ]
                indices = list(range(first, first + 6))
                # Wheel controls move independently of body vertices, even
                # when an immutable body coordinate happens to coincide.
                anchor = first
            else:
                indices = [vertex(source["vertices"][v]) for v in f["vertices"]]
                anchor = vertex(source["vertices"][f["depth_vertex"]])
            new = {
                **f,
                "vertices": indices,
                "source_primitive": own + offset,
                "queue_tag": own + offset
                | ((parent + offset if parent != 255 else 255) << 8),
                "depth_vertex": anchor,
            }
            chase["faces"].append(new)
        chase["source_primitives"] += [
            p for p in source["source_primitives"] if not wheel_only or p["kind"] == 12
        ]
    chase["radius"] = math.ceil(
        math.sqrt(max(sum(c * c for c in p) for p in chase["vertices"]))
    )
    chase["source_kind"] = "composite-original-body-and-wheels"
    chase["source_sha256"] = hashlib.sha256(
        json.dumps(chase, sort_keys=True).encode()
    ).hexdigest()
    car_chase = len(registry)
    models[f"model_{car_chase:03d}"] = chase
    registry.append(f"model_{car_chase:03d}")
    output_types = []
    for index, t in enumerate(types):
        result = {
            **t,
            "high_id": 65535,
            "low_id": 65535,
            "high_alt": 65535,
            "low_alt": 65535,
        }
        if index in required:
            result["high_id"] = ensure(t["high"], max(0, t["paint"]))
            result["low_id"] = ensure(t["low"], max(0, t["paint"]))
            result["high_alt"] = (
                ensure(t["high"], 1) if t["paint"] < 0 else result["high_id"]
            )
            result["low_alt"] = (
                ensure(t["low"], 1) if t["paint"] < 0 else result["low_id"]
            )
            assert result["high_id"] != 65535, (index, t)
        output_types.append(result)
    terrain_output = []
    for index, t in enumerate(terrains):
        terrain_output.append(
            {
                **t,
                "model_id": ensure(t["high"]) if index else 65535,
                "height": 450 if index == 6 else 0,
            }
        )
    # Oracle states are post-update ticks, serialized little endian by original code.
    import hill_fill_assets
    hill_fills = hill_fill_assets.generate(registry, models, terrain_output[6]["model_id"])
    import perimeter_fence
    fence = perimeter_fence.generate(registry, models, ensure, "model_")
    original = (ROOT / "work/oracle/run-1/drive/DEFAULT.BIN").read_bytes()
    count = struct.unpack_from("<H", original)[0]
    assert count == 958 and len(original) == 2 + count * 1120

    def pose(state, tick):
        car = state[338:546]
        position = [x >> 6 for x in struct.unpack_from("<iii", car)]
        assert all(-32768 <= x <= 32767 for x in position)
        return {
            "tick": tick,
            "position": position,
            "angles": list(struct.unpack_from("<hhh", car, 24)),
            "speed": struct.unpack_from("<H", car, 44)[0],
            "gear": car[190],
            "crash": car[201],
            "fraction_x": struct.unpack_from("<I", car)[0] & 63,
            "fraction_z": struct.unpack_from("<I", car, 8)[0] & 63,
            "surface": int(any(value != 4 for value in car[194:198])),
            "steering": struct.unpack_from("<h", car, 32)[0],
            "suspension": list(struct.unpack_from("<4h", car, 84)),
        }

    poses = [
        pose(original[2 + tick * 1120 : 2 + (tick + 1) * 1120], tick + 1)
        for tick in range(count)
    ]
    initial_pose = pose(
        (ROOT / "work/oracle/initial/native-initial.bin").read_bytes(), 0
    )
    tables = (SOURCE / "data/full_tables.c").read_text()
    lookahead_names = re.findall(
        r"lookahead_\w+", body(tables, "lookahead_tiles_tables[8] = {")
    )
    lookahead = []
    for name in lookahead_names:
        values = list(map(int, re.findall(r"-?\d+", body(tables, f"{name}[70] = {{"))))
        assert len(values) == 70
        lookahead.append([values[i : i + 3] for i in range(0, 69, 3)])
    wheels = json.loads((ROOT / "generated/simulation/initial.json").read_text())["values"][
        "simd_player"
    ]["wheel_coords"]
    header = [
        "/* Local original Stunts model data, generated by prepare_track.py. */",
        '#include "engine/geometry.h"',
        '#define ASSET __attribute__((section(".assets")))',
    ]
    for name, model in models.items():
        header.extend(converter.model_declarations(name, model))
    header.append(
        "static const Mesh *const track_meshes[] ASSET={"
        + ",".join("&mesh_" + n for n in registry)
        + "};"
    )
    header.append(
        "static const u16 track_radii[] ASSET={"
        + ",".join(str(models[n]["radius"]) for n in registry)
        + "};"
    )
    sine = [round(math.sin(i * math.tau / 1024) * 16384) for i in range(1024)]
    header.append("#ifndef STUNTS_SHARED_RENDER_SINE\nconst s16 scene_sine[1024]={" + ",".join(map(str, sine)) + "};\n#endif")
    cram = [
        round(r * 7 / 255) * 2 + round(g * 7 / 255) * 32 + round(b * 7 / 255) * 512
        for r, g, b in converter.PALETTE
    ]
    header.append(
        "static const u16 scene_palette[16]={" + ",".join(map(str, cram)) + "};"
    )
    (BUILD / "models.h").write_text("\n".join(header) + "\n")
    # Match original shape3d_init_car_wheel_vertices, preserving source order
    # rather than primitive 3's reversed pair of control triples.
    source_vertices = source_high["vertices"]
    centers = []
    for first in [8, 14]:
        centers.append(
            [
                (
                    (source_vertices[first][0] + source_vertices[first + 3][0] + 32768)
                    % 65536
                    - 32768
                )
                >> 1,
                0,
                source_vertices[first][2],
            ]
        )
    bases = []
    for i in range(24):
        v = source_vertices[8 + i]
        bases.append(
            [centers[i // 6][0] - v[0], v[1], centers[i // 6][2] - v[2]]
            if i < 12
            else v.copy()
        )
    math_source = (SOURCE / "math/math.c").read_text()
    quarter = list(
        map(
            int,
            re.findall(
                r"-?\d+",
                math_source.split("legacy_s16 sintab[] = {", 1)[1].split("};", 1)[0],
            ),
        )
    )
    assert len(quarter) == 257
    rig_header = [
        '#include "engine/wheel_pose.h"',
        "#ifdef STUNTS_SHARED_RENDER_SINE\nextern const s16 original_wheel_sine[257];\n#else",
        "static const s16 original_wheel_sine[257] ASSET={"
        + ",".join(map(str, quarter))
        + "};",
        "#endif",
    ]
    rigs = {}
    dram = 0xDD80
    for label, model in [("high", source_high), ("chase", chase)]:
        mapping = {}
        for f in model["faces"]:
            if f.get("count") == 12:
                own = f["source_primitive"]
                mapping.update(
                    zip(source_high["source_primitives"][own]["indices"], f["vertices"])
                )
        indices = [mapping[i] for i in range(8, 32)]
        if label == "chase":
            assert not any(
                set(f["vertices"]) & set(indices)
                for f in model["faces"]
                if f.get("count") != 12
            )
        vecs = (
            lambda values: "{"
            + ",".join("{" + ",".join(map(str, v)) + "}" for v in values)
            + "}"
        )
        rig_header.append(
            f'#define TRACK_{label.upper()}_VERTEX_COUNT {len(model["vertices"])}'
        )
        rig_header.append(
            "static const WheelRig track_"
            + label
            + "_rig ASSET={"
            + vecs(centers)
            + ","
            + vecs(bases)
            + ",{"
            + ",".join(map(str, indices))
            + "},original_wheel_sine,"
            + str(dram)
            + "};"
        )
        rigs[label] = {
            "index": indices,
            "dram": dram,
            "vertices": len(model["vertices"]),
            "centers": centers,
            "base": bases,
        }
        dram += len(model["vertices"]) * 3
    assert dram <= 0xE000, "Mutable car sources overlap transformed vertex output"
    (BUILD / "wheel_rig.h").write_text("\n".join(rig_header) + "\n")
    (BUILD / "wheel_rig.json").write_text(
        json.dumps({"rigs": rigs, "sine_quarter": quarter, "dram_end": dram}, indent=2)
        + "\n"
    )
    data = [
        "/* Recovered original track mappings and oracle poses; generated locally. */",
        "typedef struct {u16 high,low,high_alt,low_alt,yaw;u8 multi,overlay,flags;} TrackType;",
        "typedef struct {u16 mesh,yaw,height,flags;} TerrainType;",
        '#include "engine/wheel_pose.h"',
        "typedef struct {Vec3 position,angles;u16 speed;u8 gear,crash;u16 fraction_x,fraction_z,surface;WheelPose wheels;} TrackPose;",
    ]
    data += perimeter_fence.declarations(fence)
    data.append("static const TrackType track_types[215] ASSET={")
    for t in output_types:
        data.append(
            "{"
            + ",".join(
                map(
                    str,
                    [
                        t["high_id"],
                        t["low_id"],
                        t["high_alt"],
                        t["low_alt"],
                        t["yaw"],
                        t["multi"],
                        t["overlay"],
                        t["unsorted"],
                    ],
                )
            )
            + "},"
        )
    data.append("};")
    from lod_assets import declarations as lod_declarations
    data += lod_declarations(registry, models,
        [pair for t in output_types for pair in
         [(t["high_id"], t["low_id"]), (t["high_alt"], t["low_alt"])]] + (fence["mesh_ids"] if fence else []))
    data.append("static const TerrainType terrain_types[19] ASSET={")
    for t in terrain_output:
        data.append(
            "{"
            + ",".join(map(str, [t["model_id"], t["yaw"], t["height"], t["unsorted"]]))
            + "},"
        )
    data.append("};")
    data += hill_fill_assets.declarations(hill_fills)
    data.append(
        "static const u8 track_elements[900] ASSET={"
        + ",".join(map(str, resolved))
        + "};"
    )
    data.append(
        "static const u8 track_terrain[900] ASSET={"
        + ",".join(
            str(terrain_bytes[(29 - r) * 30 + c]) for r in range(30) for c in range(30)
        )
        + "};"
    )

    def pose_c(p):
        return (
            "{{"
            + ",".join(map(str, p["position"]))
            + "},{"
            + ",".join(map(str, p["angles"]))
            + "},"
            + ",".join(
                str(p[k])
                for k in [
                    "speed",
                    "gear",
                    "crash",
                    "fraction_x",
                    "fraction_z",
                    "surface",
                ]
            )
            + ",{"
            + str(p["steering"])
            + ",{"
            + ",".join(map(str, p["suspension"]))
            + "}}}"
        )

    data.append(
        "static const TrackPose track_initial_pose ASSET=" + pose_c(initial_pose) + ";"
    )
    data.append("static const TrackPose track_poses[960] ASSET={")
    # Diagnostic-only poses; LIVE_SIMULATION never reads recorded poses.
    ordering_poses = [
        pose(s, 959 + i)
        for i, s in enumerate(
            windmill_states(original[2 + 39 * 1120 : 2 + 40 * 1120]).values()
        )
    ]
    for p in poses + ordering_poses:
        data.append(pose_c(p) + ",")
    data.append("};")
    data.append(
        "static const s8 track_lookahead[8][23][3] ASSET="
        + "{"
        + ",".join(
            "{" + ",".join("{" + ",".join(map(str, t)) + "}" for t in sector) + "}"
            for sector in lookahead
        )
        + "};"
    )
    data.append(
        "static const Vec3 track_wheel_coords[4] ASSET={"
        + ",".join(
            "{" + ",".join(str(w[k]) for k in ["x", "y", "z"]) + "}" for w in wheels
        )
        + "};"
    )
    data.append(
        f"#define TRACK_CAR_HIGH {car_high}\n#define TRACK_CAR_LOW {car_low}\n#define TRACK_CAR_CHASE {car_chase}"
    )
    initial_state = json.loads((ROOT / "generated/simulation/initial.json").read_text())[
        "values"
    ]["state"]
    data.append(
        f'#define TRACK_START_COLUMN {initial_state["game_startcol"]}\n#define TRACK_START_ROW {29-initial_state["game_startrow"]}'
    )
    (BUILD / "track.h").write_text("\n".join(data) + "\n")
    (BUILD / "models.json").write_text(
        json.dumps({"models": models, "palette": converter.PALETTE}, indent=2) + "\n"
    )
    (BUILD / "track.json").write_text(
        json.dumps(
            {
                "types": output_types,
                "perimeter_fence": fence,
                "terrain_types": terrain_output,
                "elements": resolved,
                "terrain": [
                    terrain_bytes[(29 - r) * 30 + c]
                    for r in range(30)
                    for c in range(30)
                ],
                "poses": poses,
                "ordering_poses": ordering_poses,
                "lookahead": lookahead,
            },
            indent=2,
        )
        + "\n"
    )
    report = {
        "passed": True,
        "replay_sha256": hashlib.sha256(replay).hexdigest(),
        "original_state_dump_sha256": hashlib.sha256(original).hexdigest(),
        "oracle_ticks": count,
        "required_track_types": sorted(required),
        "models": [
            {k: m[k] for k in ["container", "resource", "source_sha256", "radius"]}
            | {"vertices": len(m["vertices"]), "faces": len(m["faces"])}
            for m in models.values()
        ],
        "unsupported_unused_shape_indices": sorted(set(missing)),
        "placement_rules": [
            "Track-file row increases along world +Z; terrain rows are reversed",
            "Multi-column origins use (column+1)*1024; multi-row origins use row*1024",
            "Terrain 6 raises the road by 450 units",
            "Hill-road substitution follows the recovered four-by-six source tables",
            "Continuation cells are not independently instanced",
        ],
        "sample_ticks": [1, 80, 160, 240, 320, 400, 480, 560, 640, 720, 959, 960],
    }
    (ROOT / "docs/implementation/track-conversion.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
