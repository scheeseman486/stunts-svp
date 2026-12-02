#!/usr/bin/env python3
"""Generate stock-track/car data from private native initialization snapshots."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import argparse
import ast
import copy
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import zipfile
import convert_models as converter
from inspect_assets import resources
from prepare_track import objects, body, SOURCE
from oracle import CARS, generated, run_dos

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "generated/menu/catalog"
DRIVE = ROOT / "work/menu/drive"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run(command, log, **kwargs):
    with log.open("w") as f:
        subprocess.run(
            list(map(str, command)),
            cwd=ROOT,
            stdout=f,
            stderr=subprocess.STDOUT,
            check=True,
            **kwargs,
        )


def inventory():
    DRIVE.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    tracks = []
    cars = []
    with zipfile.ZipFile(ROOT / "DOS/STUNTS11.zip") as z:
        base = z.read("DEFAULT.RPL")
        tracks.append(
            dict(name="VANCOUVR", data=list(base[26:1828]), source="DEFAULT.RPL")
        )
        for name in sorted(z.namelist()):
            if name.endswith(".TRK"):
                data = z.read(name)
                assert len(data) == 1802
                tracks.append(dict(name=name[:-4], data=list(data), source=name))
            if name.startswith("CAR") and name.endswith(".RES"):
                data = dict(resources(z.read(name)))
                cars.append(
                    dict(
                        id=name[3:7], name=data["gnam"].split(b"\0")[0].decode("ascii")
                    )
                )
        # These are resource copies in a private drive; the supplied archive and
        # all upstream files remain read-only.
        for p in (ROOT / "work/game-presets/drive").iterdir():
            if p.is_file() and p.suffix.upper() not in {
                ".RPL",
                ".BIN",
                ".BNI",
                ".LOG",
                ".BAT",
                ".TIM",
                ".OWO",
            }:
                target = DRIVE / p.name
                if not target.exists():
                    shutil.copy2(p, target)
        for t, track in enumerate(tracks):
            for c, car in enumerate(cars):
                name = f"T{t}C{c:02d}"
                replay = bytearray(
                    generated(
                        base, [1] * 20 + [9] * 20 + [5] * 20 + [2] * 20, car=car["id"]
                    )
                )
                replay[13:22] = track["name"].encode().ljust(9, b"\0")
                replay[26:1828] = bytes(track["data"])
                (DRIVE / (name + ".RPL")).write_bytes(replay)
    assert len(tracks) == 7 and len(cars) == 11
    return tracks, cars


def snapshot(pair):
    t, c = pair
    name = f"T{t}C{c:02d}"
    directory = OUT / name
    directory.mkdir(exist_ok=True)
    path = directory / "initial.json"
    signature = sha(
        (DRIVE / (name + ".RPL")).read_bytes()
        + (ROOT / "generated/simulation/schema.json").read_bytes()
        + (ROOT / "tools/simulation_snapshot_gdb.py").read_bytes()
    )
    stamp = directory / "signature"
    if path.exists() and stamp.exists() and stamp.read_text() == signature:
        return
    env = dict(
        os.environ,
        STUNTS_ROOT=str(ROOT),
        STUNTS_SNAPSHOT=str(path),
        SDL_VIDEODRIVER="restunts-invalid-driver",
        SDL_AUDIODRIVER="restunts-invalid-driver",
    )
    run(
        [
            "gdb",
            "-nx",
            "--batch",
            "-ex",
            "set startup-with-shell off",
            "-ex",
            "set debuginfod enabled off",
            "-ex",
            "break update_gamestate",
            "-ex",
            "run",
            "-ex",
            "source tools/simulation_snapshot_gdb.py",
            "--args",
            ROOT / ".cache/tooling/restunts-debug/repldump",
            "--data-dir",
            DRIVE,
            DRIVE / (name + ".RPL"),
            "1",
        ],
        directory / "snapshot.log",
        env=env,
        timeout=60,
    )
    assert path.exists()
    run(
        [
            ROOT / ".cache/tooling/restunts-debug/repldump",
            "--data-dir",
            DRIVE,
            DRIVE / (name + ".RPL"),
            "1",
        ],
        directory / "native.log",
        env=env,
        timeout=60,
    )
    stamp.write_text(signature)


def initialization(tracks, cars):
    schema = json.loads((ROOT / "generated/simulation/schema.json").read_text())
    lines = [
        '#include "externs.h"',
        '#include "track/track_collision.h"',
        '#include "physics/physics_internal.h"',
        '#include "wheel_transform.h"',
        '#include "residue.h"',
        '#include "menu.h"',
        "extern void *_memcpy(void *,const void *,legacy_u16);",
    ]
    resources_cache = {}
    globals_cache = {}
    rows = []
    for t in range(len(tracks)):
        for c in range(len(cars)):
            snap = json.loads((OUT / f"T{t}C{c:02d}/initial.json").read_text())
            aliases = {}

            def pointer(address):
                if not address:
                    return "0"
                for name, r in snap["resources"].items():
                    offset = address - r["address"]
                    size = r["host_item_bytes"]
                    if 0 <= offset < len(r["values"]) * size and offset % size == 0:
                        return (
                            "0"
                            if name == "replay_input_buffer"
                            else f"&{aliases[name]}[{offset//size}]"
                        )
                raise ValueError(f"Unmapped pointer {address} in {t}/{c}")

            def literal(value, s):
                k = s["kind"]
                if k == "integer":
                    return str(value)
                if k == "pointer":
                    return pointer(value)
                if k == "array":
                    return "{" + ",".join(literal(v, s["item"]) for v in value) + "}"
                return (
                    "{"
                    + ",".join(
                        "." + n + "=" + literal(value[n], child)
                        for n, child in s["fields"].items()
                    )
                    + "}"
                )

            for name, r in snap["resources"].items():
                if name == "replay_input_buffer":
                    continue
                value = literal(r["values"], dict(kind="array", item=r["item"]))
                key = (r["type"], value)
                if key not in resources_cache:
                    ident = "menu_resource_" + str(len(resources_cache))
                    resources_cache[key] = ident
                    lines.append(f'static const {r["type"]} {ident}[]={value};')
                aliases[name] = resources_cache[key]
            row = []
            for name, info in schema.items():
                v = (
                    0
                    if name in ("gameresptr", "cvxptr", "replay_input_buffer")
                    else snap["values"][name]
                )
                value = literal(v, info["schema"])
                key = (name, value)
                if key not in globals_cache:
                    ident = "menu_initial_" + str(len(globals_cache))
                    globals_cache[key] = ident
                    lines.append(f"static const __typeof__({name}) {ident}={value};")
                row.append("&" + globals_cache[key])
            rows.append(row)
    for name, info in schema.items():
        typ = re.match(r"([^\[]+)(.*)", info["type"])
        lines.insert(6, "extern " + typ[1].strip() + " " + name + typ[2] + ";")
    from initialization_pointers import factor, emit
    layout = factor(rows, list(schema), len(tracks), len(cars))
    (OUT / "menu_initial_layout.json").write_text(json.dumps(layout, indent=2) + "\n")
    lines.extend(emit(layout))
    (OUT / "menu_initial.h").write_text("\n".join(lines) + "\n")
    return dict(
        unique_resources=len(resources_cache), unique_globals=len(globals_cache)
    )


def scene(tracks, cars, *, details=False, vehicle_fast=False, masked_visibility=False, clouds=False, cloud_fast=False, cloud_quality='fast',cloud_motion=True,renderer_experiment='reference',debris=False):
    converter.BUILD = OUT
    mapping, _, _ = converter.material_tables()
    strings = (SOURCE / "data/full_strings.c").read_text()
    tokens = re.findall(
        r"'(?:\\.|[^'])'|(?<![A-Za-z])\b0\b", body(strings, "game_shape_names[580] = {")
    )
    names = bytes(0 if t == "0" else ord(ast.literal_eval(t)) for t in tokens)
    names = [names[i : i + 4].decode() for i in range(0, len(names), 5)]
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

    def table(marker):
        return [
            list(map(int, re.findall(r"\d+", row)))
            for row in re.findall(r"\{([^{}]*)\}", body(util, marker))
        ]

    hp = table(
        "hillroad_pieces[HILLROAD_TERRAIN_COUNT][HILLROAD_PIECE_VARIANT_COUNT] = {"
    )
    hs = table("hillroad_shapes[HILLROAD_TERRAIN_COUNT][HILLROAD_SHAPE_COUNT] = {")
    required = set()
    resolved = []
    for track in tracks:
        raw = track["data"]
        elements = []
        terrain = []
        for r in range(30):
            for c in range(30):
                e = raw[r * 30 + c]
                h = raw[901 + (29 - r) * 30 + c]
                if e not in (253, 254, 255) and e and 7 <= h <= 10:
                    e = hs[h - 7][min(3, hp[h - 7].index(e))] if e in hp[h - 7] else 0
                elements.append(e)
                terrain.append(h)
                if 0 < e < 215:
                    required.add(e)
        resolved.append((elements, terrain))
    if details:
        # The editor can place every original piece and hill-road variant.
        # Mesh availability cannot depend on which pieces stock tracks use.
        required.update(range(1,215))
    pending = list(required)
    while pending:
        o = types[pending.pop()]["overlay"]
        if 0 < o < 215 and o not in required:
            required.add(o)
            pending.append(o)
    containers = {
        name: dict(resources((ROOT / "work/assets" / f"{name}.3SH").read_bytes()))
        for name in ["GAME1", "GAME2"] + ["ST" + c["id"] for c in cars]
    }
    models = {}
    cache = {}
    registry = []
    missing = []
    road_names = {
        names[s]
        for t in types
        if t["physical"] < 64
        for s in [t["high"], t["low"]]
        if s < 116
    }

    def ensure(shape, paint=0, container=None, key=None):
        if key is None:
            if shape == 65535:
                return 65535
            if shape >= 116:
                missing.append(shape)
                return 65535
            key = names[shape]
            container = "GAME1" if key in containers["GAME1"] else "GAME2"
        raw = containers[container][key]
        paint %= raw[2]
        identity = (container, key, paint)
        if identity in cache:
            return cache[identity]
        m = converter.convert(raw, paint, mapping)
        m.update(resource=key, container=container)
        if key in road_names and container in ("GAME1", "GAME2"):
            for f in m["faces"]:
                if f["material"] in (22, 23, 24, 34):
                    assert 0 < f["color"] < 16
                    f["color"] <<= 4
                    f["flags"] |= 4
        ident = len(registry)
        name = f"menu_model_{ident:03d}"
        cache[identity] = ident
        models[name] = m
        registry.append(name)
        m["radius"] = math.ceil(
            math.sqrt(max(sum(c * c for c in v) for v in m["vertices"]))
        )
        return ident

    car_models = []
    car_full = []
    rigs = []
    original_controls = []
    quarter = list(
        map(
            int,
            re.findall(
                r"-?\d+",
                (SOURCE / "math/math.c")
                .read_text()
                .split("legacy_s16 sintab[] = {", 1)[1]
                .split("};", 1)[0],
            ),
        )
    )
    for car in cars:
        raw = containers["ST" + car["id"]]
        high = converter.convert(raw["car1"], 0, mapping)
        low = converter.convert(raw["car2"], 0, mapping)
        original_controls.append(high["vertices"][:32])
        chase = dict(
            vertices=[],
            faces=[],
            source_primitives=[],
            resource=car["id"],
            container="ST" + car["id"],
        )
        lookup = {}

        def vertex(v):
            k = tuple(v)
            if k not in lookup:
                lookup[k] = len(chase["vertices"])
                chase["vertices"].append(v.copy())
            return lookup[k]

        body_offset = 1 + max(
            f["source_primitive"] for f in high["faces"] if f.get("count") == 12
        )
        # Compact cars retain the car1 wheels and the car2 body. Keep their
        # original paint lists attached when the two primitive sets are merged.
        chase["car_paint_primitives"] = high["source_primitives"][:body_offset] + low["source_primitives"]
        for src, only, offset in [(high, True, 0), (low, False, body_offset)]:
            for f in src["faces"]:
                if only and f.get("count") != 12:
                    continue
                own = f["source_primitive"]
                parent = f["queue_tag"] >> 8
                if only:
                    first = len(chase["vertices"])
                    chase["vertices"].extend(
                        src["vertices"][i].copy() for i in f["vertices"]
                    )
                    indices = list(range(first, first + 6))
                else:
                    indices = [vertex(src["vertices"][i]) for i in f["vertices"]]
                anchor = vertex(src["vertices"][f["depth_vertex"]])
                chase["faces"].append(
                    {
                        **f,
                        "vertices": indices,
                        "depth_vertex": anchor,
                        "queue_tag": (own + offset)
                        | ((parent + offset if parent != 255 else 255) << 8),
                    }
                )
        chase["radius"] = math.ceil(
            math.sqrt(max(sum(c * c for c in v) for v in chase["vertices"]))
        )
        name = f"menu_model_{len(registry):03d}"
        car_models.append(len(registry))
        models[name] = chase
        registry.append(name)
        index = {}
        for f in chase["faces"]:
            if f.get("count") == 12:
                index.update(
                    zip(
                        high["source_primitives"][f["source_primitive"]]["indices"],
                        f["vertices"],
                    )
                )
        # Jaguar's covered rear wheels have no wheel primitive. Retain all 24
        # original control vertices for the pose cache without inventing faces.
        for i in range(8, 32):
            if i not in index:
                index[i] = len(chase["vertices"])
                chase["vertices"].append(high["vertices"][i].copy())
        indices = [index[i] for i in range(8, 32)]
        v = high["vertices"]
        centers = [[(v[i][0] + v[i + 3][0]) // 2, 0, v[i][2]] for i in [8, 14]]
        bases = [
            (
                [
                    centers[i // 6][0] - v[8 + i][0],
                    v[8 + i][1],
                    centers[i // 6][2] - v[8 + i][2],
                ]
                if i < 12
                else v[8 + i].copy()
            )
            for i in range(24)
        ]
        rigs.append(dict(centers=centers, base=bases, index=indices))
        if details:
            high.update(resource='car1',container='ST'+car['id'])
            high['radius']=math.ceil(math.sqrt(max(sum(c*c for c in v)for v in high['vertices'])))
            car_full.append(len(registry))
            name=f'menu_model_{len(registry):03d}'
            models[name]=high;registry.append(name)
    if details and vehicle_fast:
        import vehicle_render
        vehicle_render.assets(OUT,cars,registry,models,car_models,car_full,rigs)
    else:
        (OUT/'vehicle-render.json').unlink(missing_ok=True)
    typed = []
    for i, t in enumerate(types):
        if i in required:
            ids = [
                ensure(t["high"], max(0, t["paint"])),
                ensure(t["low"], max(0, t["paint"])),
            ]
            alts = (
                [ensure(t["high"], 1), ensure(t["low"], 1)] if t["paint"] < 0 else ids
            )
        else:
            ids = alts = [65535, 65535]
        typed.append(
            "{"
            + ",".join(
                map(
                    str,
                    ids + alts + [t["yaw"], t["multi"], t["overlay"], t["unsorted"]],
                )
            )
            + "}"
        )
    terrain_rows = []
    for t in terrains:
        terrain_rows.append(
            "{"
            + ",".join(
                map(
                    str,
                    [
                        ensure(t["high"]),
                        t["yaw"],
                        t["high"] and t.get("height", 0),
                        t["unsorted"],
                    ],
                )
            )
            + "}"
        )
    # Heights come from the original scene object record, not the physical kind.
    original = json.loads((ROOT / "generated/track/track.json").read_text())[
        "terrain_types"
    ]
    terrain_rows = [
        "{"
        + ",".join(
            map(
                str, [ensure(t["high"]), t["yaw"], original[i]["height"], t["unsorted"]]
            )
        )
        + "}"
        for i, t in enumerate(terrains)
    ]
    # Preview cell meshes rotate by exchanging and signing X/Z.
    assert all(int(row.split(',')[4]) in (0,256,512,768) for row in typed)
    assert all(int(row.split(',')[1]) in (0,256,512,768) for row in terrain_rows)
    import hill_fill_assets
    hill_fills = hill_fill_assets.generate(registry, models, ensure(terrains[6]["high"]), "menu_model_")
    import perimeter_fence
    fence = perimeter_fence.generate(registry, models, ensure, "menu_model_")
    detail_meta=None
    if details:
        import scene_details
        detail_meta=scene_details.assets(OUT,tracks,cars,registry,models,ensure,types,car_models,car_full,rigs)
    cloud_meta = None
    if clouds:
        import cloud_render
        cloud_meta = cloud_render.assets(OUT,registry,models,ensure,optimized=cloud_fast,quality=cloud_quality,panorama_motion=cloud_motion)
    else:
        (OUT/'clouds.json').unlink(missing_ok=True)
    if debris:
        keys = [names[i] for i in range(112, 116)]
        sign_debris = [ensure(i) for i in range(112, 116)]
        car_debris = []
        shared = {}
        for car in cars:
            container = "ST" + car["id"]
            variants = []
            for key in keys:
                raw = containers[container][key]
                if raw not in shared:
                    shared[raw] = ensure(None, container=container, key=key)
                variants.append(shared[raw])
            car_debris.append(variants)
    visibility_meta = None
    if masked_visibility:
        import material_visibility
        visibility_meta = material_visibility.apply(models)
        (OUT/'material-visibility.json').write_text(json.dumps(visibility_meta,indent=2)+'\n')
    else:
        (OUT/'material-visibility.json').unlink(missing_ok=True)
    if renderer_experiment!='reference':
        import renderer_evolution
        renderer_evolution.assets(OUT,registry,models,renderer_experiment)
    else:
        (OUT/'renderer-evolution.json').unlink(missing_ok=True)
    assert len(registry) < 256
    maxverts = max(len(models[registry[i]]["vertices"]) for i in car_models)
    assert maxverts * 3 <= 0xE000 - 0xDD80
    header = [
        '#include "engine/geometry.h"',
        '#include "engine/wheel_pose.h"',
        '#include "menu.h"',
        "typedef struct {Vec3 position,angles;u16 speed;u8 gear,crash;u16 fraction_x,fraction_z,surface;WheelPose wheels;} TrackPose;",
        '#define ASSET __attribute__((section(".assets")))',
    ]
    for name, m in models.items():
        declared=converter.model_declarations(name,m,wide_quads=renderer_experiment!='reference' and renderer_evolution.options(renderer_experiment)['quads'])
        if details and vehicle_fast:declared=vehicle_render.declarations(name,m,declared)
        if renderer_experiment!='reference':declared=renderer_evolution.declarations(name,m,declared)
        header.extend(declared)
    if renderer_experiment!='reference' and renderer_evolution.options(renderer_experiment)['quads']:
        costs=json.loads((OUT/'renderer-evolution.json').read_text())['face_costs']
        header.append('static const u16 evolution_face_costs[] ASSET={'+','.join(map(str,costs))+'};')
    if renderer_experiment!='reference' and renderer_evolution.options(renderer_experiment)['visibility']:
        from visibility_lists import declarations as visibility_declarations
        header.extend(visibility_declarations(json.loads((OUT/'renderer-evolution.json').read_text())['visibility']))
    header += [
        "static const Mesh *const track_meshes[] ASSET={"
        + ",".join("&mesh_" + n for n in registry)
        + "};",
        "static const u16 track_radii[] ASSET={"
        + ",".join(str(models[n]["radius"]) for n in registry)
        + "};",
    ]
    base = (ROOT / "generated/track/models.h").read_text()
    for name in ["scene_sine", "scene_palette"]:
        if name == "scene_sine":
            header.append("#ifndef STUNTS_SHARED_RENDER_SINE")
        header.append(
            next(l for l in base.splitlines() if re.search(r"\b" + name + r"\[", l))
        )
        if name == "scene_sine":
            header.append("#endif")
    header += [
        "typedef struct {u16 high,low,high_alt,low_alt,yaw;u8 multi,overlay,flags;} TrackType;",
        "typedef struct {u16 mesh,yaw,height,flags;} TerrainType;",
        "static const TrackType track_types[215] ASSET={" + ",".join(typed) + "};",
        "static const TerrainType terrain_types[19] ASSET={"
        + ",".join(terrain_rows)
        + "};",
    ]
    from lod_assets import declarations as lod_declarations
    header += hill_fill_assets.declarations(hill_fills)
    lod_pairs = []
    for row in typed:
        high, low, high_alt, low_alt = map(int, row.strip("{}").split(",")[:4])
        lod_pairs += [(high, low), (high_alt, low_alt)]
    header += perimeter_fence.declarations(fence)
    if fence: lod_pairs += fence["mesh_ids"]
    if details:lod_pairs += list(zip(car_full,car_models))
    header += lod_declarations(registry, models, lod_pairs)
    tracks_by_content = {}
    for t, (elements, terrain) in enumerate(resolved):
        for label, values in [("elements", elements), ("terrain", terrain)]:
            name = f"menu_{label}_{t}"
            original = tracks_by_content.setdefault(bytes(values), name)
            if original == name:
                header.append(f"static const u8 {name}[] ASSET={{" + ",".join(map(str, values)) + "};")
            else:
                header.append(f"#define {name} {original}")
    header.append(
        "static const u8 *const menu_elements[] ASSET={"
        + ",".join("menu_elements_" + str(i) for i in range(len(tracks)))
        + "};"
    )
    header.append(
        "static const u8 *const menu_terrain[] ASSET={"
        + ",".join("menu_terrain_" + str(i) for i in range(len(tracks)))
        + "};"
    )
    start = []
    for t in range(len(tracks)):
        s = json.loads((OUT / f"T{t}C00/initial.json").read_text())["values"]["state"]
        start.append([s["game_startcol"], 29 - s["game_startrow"]])
    header.append(
        "static const u16 menu_starts[][2] ASSET="
        + json.dumps(start).replace("[", "{").replace("]", "}")
        + ";"
    )
    look = json.loads((ROOT / "generated/track/track.json").read_text())["lookahead"]
    header.append(
        "static const s8 track_lookahead[8][23][3] ASSET="
        + json.dumps(look).replace("[", "{").replace("]", "}")
        + ";"
    )

    def vecs(v):
        return json.dumps(v, separators=(",", ":")).replace("[", "{").replace("]", "}")

    header.append(
        "#ifdef STUNTS_SHARED_RENDER_SINE\nextern const s16 original_wheel_sine[257];\n#else\n"
        "static const s16 original_wheel_sine[] ASSET={"
        + ",".join(map(str, quarter))
        + "};\n#endif"
    )
    for c, rig in enumerate(rigs):
        header.append(
            f"static const WheelRig menu_rig_{c} ASSET={{"
            + vecs(rig["centers"])
            + ","
            + vecs(rig["base"])
            + ","
            + vecs(rig["index"])
            + (",original_wheel_sine,0xF200};" if details else ",original_wheel_sine,0xDD80};")
        )
    header.append(
        "static const WheelRig *const menu_rigs[] ASSET={"
        + ",".join("&menu_rig_" + str(i) for i in range(len(cars)))
        + "};"
    )
    header.append(
        "static const u16 menu_car_meshes[] ASSET={"
        + ",".join(map(str, car_models))
        + "};"
    )
    header += [
        '#ifdef PLAY_EDITOR',
        '#include "editor_track.h"',
        "#define track_elements (editor_custom_active?editor_scene_elements():menu_elements[menu_track_index])",
        "#define track_terrain (editor_custom_active?editor_scene_terrain():menu_terrain[menu_track_index])",
        "#define TRACK_START_COLUMN (editor_custom_active?editor_start_column:menu_starts[menu_track_index][0])",
        "#define TRACK_START_ROW (editor_custom_active?editor_start_row:menu_starts[menu_track_index][1])",
        '#else',
        "#define track_elements (menu_elements[menu_track_index])",
        "#define track_terrain (menu_terrain[menu_track_index])",
        "#define TRACK_START_COLUMN (menu_starts[menu_track_index][0])",
        "#define TRACK_START_ROW (menu_starts[menu_track_index][1])",
        '#endif',
        "#define TRACK_CAR_HIGH (menu_car_meshes[menu_car_index])",
        "#define TRACK_CAR_LOW TRACK_CAR_HIGH",
        "#define TRACK_CAR_CHASE TRACK_CAR_HIGH",
        "#define track_high_rig (*menu_rigs[menu_car_index])",
        "#define track_chase_rig track_high_rig",
        f"#define TRACK_HIGH_VERTEX_COUNT {maxverts}",
        f"#define TRACK_CHASE_VERTEX_COUNT {maxverts}",
    ]
    if details:header += scene_details.declarations(detail_meta,models,registry,rigs)
    if clouds:header += cloud_render.declarations(cloud_meta)
    if debris:
        header += [
            'static const u8 sign_debris_meshes[4] ASSET=' + vecs(sign_debris) + ';',
            'static const u8 car_debris_meshes[][4] ASSET=' + vecs(car_debris) + ';',
        ]
    (OUT / "menu_scene_assets.h").write_text("\n".join(header) + "\n")
    (OUT / "menu_original_controls.h").write_text(
        "static const Vec3 menu_original_controls[11][32]="
        + vecs(original_controls)
        + ";\n"
    )
    record=dict(models=models,cars=car_models,rigs=rigs,perimeter_fence=fence)
    if details:record['scene_details']=detail_meta
    if masked_visibility:record['material_visibility']=visibility_meta
    (OUT / "models.json").write_text(json.dumps(record,indent=2)+'\n')
    return dict(
        models=len(registry),
        missing_shapes=sorted(set(missing)),
        max_car_vertices=maxverts,
    )


def overlays(*,game_source=None,genesis_source=None):
    text = game_source if game_source is not None else (ROOT / "src/game.c").read_text()
    text = text.replace(
        '#include "genesis.h"', '#include "genesis.h"\n#include "menu.h"', 1
    )
    text = text.replace(
        "    video_init();", "    /* The menu owns initial display setup. */", 1
    )
    text = text.replace(
        "    simulation_initialize();",
        "    menu_choose();\n    previous = pad_read();\n    simulation_initialize();\n    menu_scene_reset();\n    menu_video_start();",
        1,
    )
    text = text.replace(
        "            simulation_initialize();",
        "            menu_choose();\n            previous = pad_read();\n            simulation_initialize();\n            menu_scene_reset();\n            menu_video_start();\n            video_pipeline_start();",
        1,
    )
    text = text.replace("video_pipeline_start();", "menu_pipeline_start();")
    point = "            pressed = 0;\n        }\n        raster_poll();"
    assert text.count(point) == 1
    text = text.replace(
        point,
        "            pressed = 0;\n            seq = FRAME_SEQUENCE_START;\n            draw(seq);\n            continue; /* Read fresh controls after the blocking menu/loading path. */\n        }\n        raster_poll();",
        1,
    )
    (OUT / "menu_game.c").write_text(text)
    text = (ROOT / "src/engine/track_scene.c").read_text()
    start = text.index("#ifdef ROAD_MODELS_HEADER")
    end = text.index("#ifdef SCENE_TRACE")
    text = text[:start] + '#include "menu_scene_assets.h"\n' + text[end:]
    text += "\nvoid menu_scene_reset(void) { scene_invalidate_grid(); posed_meshes[0].vertex_count=posed_meshes[1].vertex_count=0; pose_cache[0].valid=pose_cache[1].valid=0;\n#ifdef PLAY_CAMERA\nscene_first_person=scene_camera_snapshot=0;\n#endif\n}\n"
    (OUT / "menu_scene.c").write_text(text)
    text = (
        (ROOT / "src/simulation/simulation.c")
        .read_text()
        .replace('#include "initial.h"', '''#define simulation_initialize menu_stock_initialize
#include "menu_initial.h"
#undef simulation_initialize
#ifdef PLAY_EDITOR
#include "editor_track.h"
#endif
void simulation_initialize(void) {
    menu_stock_initialize();
#ifdef PLAY_EDITOR
    editor_race_initialize();
#endif
}''')
    )
    (OUT / "menu_simulation.c").write_text(text)
    text = genesis_source if genesis_source is not None else (ROOT / "src/genesis.c").read_text()
    text += """
/* Reinitializing VSRAM in video_init invalidates the uploader's physical cache.
   Force the first race flip to restore scroll mode and every V-scroll column. */
void menu_pipeline_start(void) { active_detailed=65535; video_pipeline_start(); }
"""
    (OUT / "menu_genesis.c").write_text(text)
    (OUT / "menu_background.h").write_text(
        """#ifndef __ASSEMBLER__
#include "engine/types.h"
const u16 *menu_background_patterns(void);
const u16 *menu_background_names(void);
const u16 *menu_background_common(void);
const u16 *menu_background_banks(void);
const u16 *menu_background_maps(void);
const u16 *menu_background_patches(void);
const u16 *menu_background_counts_data(void);
#define STUNTS_BG_ASSETS_H
#define background_patterns (menu_background_patterns())
#define background_names (menu_background_names())
#define background_common (menu_background_common())
#define background_banks (menu_background_banks())
#define background_maps (menu_background_maps())
#define background_patches (menu_background_patches())
#define background_counts_data (menu_background_counts_data())
#endif
"""
    )
    ref = (
        (ROOT / "tools/scene_reference.c")
        .read_text()
        .replace('#include "track.h"', '#include "menu_reference_track.h"')
    )
    (OUT / "menu_scene_reference.c").write_text(ref)
    wheels = []
    for c in range(MENU_CARS := 11):
        data = json.loads((OUT / f"T0C{c:02d}/initial.json").read_text())["values"][
            "simd_player"
        ]["wheel_coords"]
        wheels.append([[v[k] for k in ("x", "y", "z")] for v in data])
    (OUT / "menu_reference_track.h").write_text(
        '#include "menu.h"\nstatic const Vec3 menu_physics_wheels[11][4]='
        + json.dumps(wheels).replace("[", "{").replace("]", "}")
        + ";\n#define track_wheel_coords (menu_physics_wheels[menu_car_index])\n"
    )
    (OUT / "menu_reference.c").write_text(
        """#include "menu.h"
#include "play_camera.h"
#include <stdlib.h>
u16 menu_track_index,menu_car_index,menu_column,menu_active,menu_generation;
#define main scene_reference_main
#include "menu_scene_reference.c"
#undef main
int main(int argc,char **argv) {
 menu_track_index=atoi(getenv("MENU_TRACK"));menu_car_index=atoi(getenv("MENU_CAR"));
#ifdef PLAY_CAMERA
 scene_first_person=getenv("MENU_CAMERA") ? atoi(getenv("MENU_CAMERA")) : 0;
#endif
 return scene_reference_main(argc,argv);
}
"""
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dos", action="store_true")
    args = parser.parse_args()
    tracks, cars = inventory()
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(
            pool.map(
                snapshot, [(t, c) for t in range(len(tracks)) for c in range(len(cars))]
            )
        )
    initial = initialization(tracks, cars)
    meshes = scene(tracks, cars)
    overlays()
    (OUT / "inventory.json").write_text(
        json.dumps(
            dict(tracks=tracks, cars=cars, initialization=initial, scene=meshes),
            indent=2,
        )
        + "\n"
    )
    if args.dos:
        commands = ["@echo off"]
        for t in range(len(tracks)):
            for c in range(len(cars)):
                commands.append(f"REPLDUMO T{t}C{c:02d}.RPL 1 > NUL")
        commands += ["echo PASS > STATUS.TXT", "exit"]
        (DRIVE / "RUN.BAT").write_bytes(("\r\n".join(commands) + "\r\n").encode())
        run_dos(DRIVE, OUT / "dosbox.conf", "original")
        checks = []
        for t in range(len(tracks)):
            for c in range(len(cars)):
                name = f"T{t}C{c:02d}"
                assert (DRIVE / (name + ".BIN")).read_bytes() == (
                    DRIVE / (name + ".BNI")
                ).read_bytes(), name
                checks.append(
                    dict(
                        track=t,
                        car=c,
                        replay_sha256=sha((DRIVE / (name + ".RPL")).read_bytes()),
                        state_sha256=sha((DRIVE / (name + ".BIN")).read_bytes()),
                    )
                )
        (ROOT / "docs/implementation/menu-oracle-validation.json").write_text(
            json.dumps(
                dict(
                    passed=True,
                    cases=checks,
                    ticks=80 * len(checks),
                    archive_sha256=sha((ROOT / "DOS/STUNTS11.zip").read_bytes()),
                ),
                indent=2,
            )
            + "\n"
        )
    print(
        json.dumps(
            dict(tracks=len(tracks), cars=len(cars), **initial, **meshes), indent=2
        )
    )


if __name__ == "__main__":
    main()
