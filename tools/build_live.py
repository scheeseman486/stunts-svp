#!/usr/bin/env python3
"""Link the validated original simulation and SVP renderer in one Genesis ROM."""
from pathlib import Path
import os
import concurrent.futures, hashlib, json, re, struct, subprocess, sys, argparse
import build_simulation as sim
from prepare_rotation import prepare as prepare_rotation

from check_build_layout import check as check_layout
from rate_policy import PHYSICS_HZ
from build_resources import apply as limit_build, COMPILE_WORKERS

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build/live"
# The H40 frontend and its IRQ routines use fixed telemetry at $FF0100.
# Keep its 64-word window below initialized game data and BSS.
H40_TELEMETRY_RAM_END = 0xff0180


def run(command):
    return subprocess.run(list(map(str, command)), cwd=ROOT, check=True)


def main():
    limit_build()
    check_layout()
    global BUILD
    parser = argparse.ArgumentParser()
    parser.add_argument("--play", action="store_true")
    parser.add_argument("--rate", type=int, choices=[PHYSICS_HZ], default=PHYSICS_HZ)
    parser.add_argument("--sequence-start", type=int, default=1)
    parser.add_argument("--baseline-physics", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--no-fast-rotation", action="store_true")
    parser.add_argument("--matrix-vector-reference", action="store_true")
    parser.add_argument("--collision-corner-reference", action="store_true")
    parser.add_argument("--delay-upload", action="store_true")
    parser.add_argument("--no-pipeline-prepare", action="store_true")
    parser.add_argument("--no-grid-cache", action="store_true")
    parser.add_argument("--no-geometry-overlap", action="store_true")
    parser.add_argument("--road-detail", choices=["low", "near", "all"], default="low")
    parser.add_argument("--menu-catalog", type=Path)
    parser.add_argument("--h40-replay-layout", action="store_true")
    parser.add_argument(
        "--road-stipple",
        action="store_true",
        help="Experimental 50%% coverage for authored masked road paints",
    )
    parser.add_argument("--opponent-full-rate-reference", action="store_true",
                        help="Qualification control: retain the original 20 Hz opponent")
    parser.add_argument("--collision-search-reference", action="store_true",
                        help="Qualification control: preceding shared physics implementation")
    parser.add_argument("--scene-cpu-reference", action="store_true")
    parser.add_argument("--no-completion-service", action="store_true")
    parser.add_argument("--no-scene-cpu-lto", action="store_true")
    recovery = parser.add_mutually_exclusive_group()
    recovery.add_argument("--collision-recovery", dest="collision_recovery", action="store_true",
                          help="Release stalled negative collision offsets (playable default)")
    recovery.add_argument("--collision-recovery-reference", dest="collision_recovery", action="store_false",
                          help="Qualification control: reproduce original collision damping")
    parser.set_defaults(collision_recovery=True)
    parser.add_argument("--background-row-reference", action="store_true",
                        help="Qualification control: retain the original fourteen-row background patches")
    parser.add_argument("--initial-pointer-reference", action="store_true",
                        help="Qualification control: original full initialization pointer matrix")
    parser.add_argument("--perimeter-fence-reference", action="store_true", help="Qualification control: preceding scene without perimeter fences")
    args = parser.parse_args()
    os.environ["PERIMETER_FENCE_REFERENCE"] = "1" if args.perimeter_fence_reference else "0"
    shared_fast = not (args.collision_search_reference or args.opponent_full_rate_reference
                       or args.matrix_vector_reference or args.collision_corner_reference or args.baseline_physics)
    scene_fast = shared_fast and not args.scene_cpu_reference
    completion_service = scene_fast and args.play and not args.no_completion_service
    scene_lto = scene_fast and not args.no_scene_cpu_lto
    cpu_work_meta=json.loads((args.menu_catalog/'cpu-work.json').read_text()) if args.menu_catalog and (args.menu_catalog/'cpu-work.json').is_file() else None
    cpu_work_fast=bool(shared_fast and cpu_work_meta and cpu_work_meta.get('rotation_single_axis'))
    vector_contact_meta=json.loads((args.menu_catalog/'vector-contact.json').read_text()) if shared_fast and args.menu_catalog and (args.menu_catalog/'vector-contact.json').is_file() else None
    if vector_contact_meta and vector_contact_meta.get('format')!='stunts-vector-contact-v1':
        raise RuntimeError('Unknown vector/contact source selection')
    query_scene_meta=json.loads((args.menu_catalog/'query-scene.json').read_text()) if shared_fast and args.menu_catalog and (args.menu_catalog/'query-scene.json').is_file() else None
    if query_scene_meta and query_scene_meta.get('format')!='stunts-query-scene-v1':raise RuntimeError('Unknown query/scene selection')
    physics_fallback_meta=json.loads((args.menu_catalog/'physics-fallback.json').read_text()) if shared_fast and args.menu_catalog and (args.menu_catalog/'physics-fallback.json').is_file() else None
    if physics_fallback_meta and physics_fallback_meta.get('format')!='stunts-physics-fallback-v1':raise RuntimeError('Unknown physics/fallback selection')
    collision_recovery = args.play and args.collision_recovery
    opponent_half_rate = not (args.opponent_full_rate_reference or args.matrix_vector_reference
                              or args.collision_corner_reference or args.baseline_physics)
    if not 1 <= args.sequence_start <= 4094:
        parser.error("Sequence must be 1..4094")
    from prepare_game_inputs import prepare as prepare_inputs
    prepare_inputs()
    if not args.menu_catalog:
        # Direct replay/probe builds also need the selected asset format;
        # a preceding menu/reference build may have generated the other one.
        run(["python3", "tools/prepare_track.py"])
    else:
        info = json.loads((args.menu_catalog / 'models.json').read_text()).get('perimeter_fence')
        if bool(info) == args.perimeter_fence_reference:
            raise RuntimeError('Perimeter asset format mismatch: regenerate the catalog for this build')
    if args.output:
        BUILD = args.output.resolve()
    BUILD.mkdir(parents=True, exist_ok=True)
    for stale in BUILD.glob("*.o"):
        stale.unlink()
    # Reuse freshly built simulation objects; exclude its observer entry point.
    run(
        [
            "python3",
            (
                "tools/build_simulation.py"
                if args.baseline_physics
                else "tools/build_aligned_simulation.py"
            ),
            "--int16",
            "--opt",
            "2",
            "--fast-divide",
            "--fast-math",
            *(["--half-rate-particles"] if args.h40_replay_layout and not args.baseline_physics else []),
            *(["--rom-track-tables"] if args.h40_replay_layout and not args.baseline_physics else []),
            *(["--matrix-vector-reference"] if args.matrix_vector_reference else []),
            *(["--collision-corner-reference"] if args.collision_corner_reference else []),
            *(["--opponent-half-rate"] if opponent_half_rate else []),
            *(["--collision-search-fast"] if shared_fast else []),
            *(["--completion-service"] if completion_service else []),
            *(["--cpu-work"] if shared_fast and cpu_work_meta and cpu_work_meta.get("collision_query") else []),
            *(["--cpu-hot-o3"] if shared_fast and cpu_work_meta and cpu_work_meta.get("hot_units_o3") else []),
            *(["--vector-contact-settings",args.menu_catalog/'vector-contact.json'] if vector_contact_meta else []),
            *(["--query-scene-settings",args.menu_catalog/'query-scene.json'] if query_scene_meta else []),
            *(["--physics-fallback-settings",args.menu_catalog/'physics-fallback.json'] if physics_fallback_meta else []),
            *(["--matrix-vector-source",args.menu_catalog/'vector_math_68000.c'] if vector_contact_meta and vector_contact_meta.get('matrix_axes') else []),
            "--output",
            BUILD,
            "--initial-header",
            ROOT / "generated/simulation-presets/D20/initial.h",
        ]
    )
    if not args.baseline_physics:
        sim.CORE = ROOT / "generated/aligned-source/src/restunts/c"
    source_snapshot = ROOT / "generated/simulation-presets/D20/initial.json"
    initial = json.loads(source_snapshot.read_text())["values"]["state"]
    schema = json.loads((ROOT / "generated/simulation/schema.json").read_text())["state"][
        "schema"
    ]

    def serialize(value, kind):
        if kind["kind"] == "integer":
            return (value & ((1 << (kind["bytes"] * 8)) - 1)).to_bytes(
                kind["bytes"], "little"
            )
        if kind["kind"] == "array":
            return b"".join(serialize(v, kind["item"]) for v in value)
        return b"".join(
            serialize(value[name], field) for name, field in kind["fields"].items()
        )

    state = serialize(initial, schema)
    assert len(state) == 1120
    (BUILD / "initial-state.bin").write_bytes(state)
    if args.play:
        header = BUILD / "initial.h"
        text = header.read_text()
        text, removed = re.subn(
            r"^static const legacy_s8 resource_replay_input_buffer\[\]=\{[^\n]*\};\n",
            "",
            text,
            flags=re.M,
        )
        assert removed == 1, "Recorded input resource was not identified"
        text, replaced = re.subn(
            r"(initial_replay_input_buffer=)&resource_replay_input_buffer\[0\]",
            r"\g<1>0",
            text,
        )
        assert replaced == 1
        header.write_text(text)
    objects = [
        p
        for p in sorted(BUILD.glob("*.o"))
        if p.name not in ("src_simulation_probe.c.o",)
        and not p.name.startswith("live_")
    ]
    editor_core_sources = []
    sources = [
        ROOT / p
        for p in [
            "src/genesis.c",
            "src/svp_geometry.c",
            "src/game.c" if args.play else "src/scene_demo.c",
            "src/engine/geometry.c",
            "src/engine/track_scene.c",
            "src/simulation/simulation.c",
        ]
    ]
    if args.menu_catalog:
        catalog = args.menu_catalog.resolve()
        if args.play:
            from build_z80_audio import build as build_audio
            build_audio(BUILD / "z80")
            sources.append(ROOT / "src/audio_z80.c")
        replacements = {
            "game.c": "menu_game.c",
            "track_scene.c": "menu_scene.c",
            "simulation.c": "menu_simulation.c",
            "genesis.c": "menu_genesis.c",
        }
        if (catalog/'cockpit-runtime.json').is_file():replacements['geometry.c']='cockpit_geometry.c'
        if (catalog/'vehicle-render.json').is_file():replacements['svp_geometry.c']='vehicle/svp_geometry.c'
        sources = [
            catalog / replacements[p.name] if p.name in replacements else p
            for p in sources
        ]
        sources += [ROOT / "src/menu.c", catalog / "menu_background.c"]
    if not args.no_fast_rotation:
        prepare_rotation(BUILD, shared_rom=True)
        sources.append(args.menu_catalog/'cpu_rotation_68000.c' if cpu_work_fast else ROOT / "src/rotation_68000.c")
        run(
            [
                sim.PREFIX + "objcopy",
                *[
                    "--weaken-symbol=" + n
                    for n in (
                        "sin_fast",
                        "cos_fast",
                        "mat_rot_x",
                        "mat_rot_y",
                        "mat_rot_z",
                        "mat_rot_zxy",
                    )
                ],
                next(BUILD.glob("*_c_math_math.c.o")),
            ]
        )
    if args.play:
        sources.append(ROOT / "src/pad.c")
        if args.menu_catalog:
            from prepare_ui_pointer import prepare as prepare_pointer
            prepare_pointer()
            sources += [ROOT / ('src/' + name + '.c') for name in ('mouse', 'ui_input', 'ui_pointer')]
            from prepare_editor import prepare as prepare_editor
            editor_assets = prepare_editor()
            sources += [ROOT / ('src/' + name + '.c') for name in
                        ('editor', 'editor_model', 'editor_render', 'editor_track', 'save_store', 'cartridge_save')]
            sources.append(editor_assets/'editor_assets.c')
            from editor_runtime_overlay import prepare as prepare_editor_runtime
            editor_core_sources = prepare_editor_runtime(sim.CORE)
            sources += editor_core_sources
            objects = [p for p in objects if not p.name.endswith(('_track_track_setup.c.o','_c_replinit.c.o'))]
        sources.append(ROOT / "src/platform_debug.c")
        sources.append(ROOT / "src/faults.S")
    if collision_recovery:
        from collision_recovery import prepare as prepare_collision_recovery
        sources.append(prepare_collision_recovery())
    flags = [
        "-m68000",
        "-mshort",
        "-mstrict-align",
        "-O2",
        "-fomit-frame-pointer",
        "-fno-common",
        "-ffreestanding",
        "-fno-builtin",
        "-fwrapv",
        "-fno-strict-aliasing",
        "-ffunction-sections",
        "-fdata-sections",
        "-DLIVE_SIMULATION",
        "-DSVP_GEOMETRY",
        "-DGEOMETRY_PROFILE",
        "-DSTUNTS_SHARED_RENDER_SINE",
        "-Isrc",
        "-Igenerated/track",
        "-Igenerated/ui",
        "-Igenerated/editor",
        "-I" + str(BUILD),
        "-I" + str(sim.CORE),
    ]
    if not scene_fast:
        flags.append("-DSCENE_CPU_REFERENCE")
    if completion_service:
        flags.append("-DSTUNTS_COMPLETION_SERVICE")

    if args.perimeter_fence_reference:
        flags.append("-DPERIMETER_FENCE_REFERENCE")
    if args.initial_pointer_reference:
        flags.append("-DINITIAL_POINTER_REFERENCE")
    if args.background_row_reference:
        flags.append("-DBACKGROUND_PATCH_REFERENCE")

    if scene_fast and cpu_work_meta and cpu_work_meta.get("wheel_pose"):
        flags.append("-DSTUNTS_CPU_WORK_SCENE")
    flags.append("-DFRAME_SEQUENCE_START=" + str(args.sequence_start))
    if args.no_grid_cache:
        flags.append("-DSCENE_NO_GRID_CACHE")
    if args.no_geometry_overlap:
        flags.append("-DNO_GEOMETRY_OVERLAP")
    if args.menu_catalog:
        flags += [
            *(["-DPLAY_AUDIO", "-I" + str(BUILD / "z80")] if args.play else []),
            "-DPLAY_CAMERA",
            "-I" + str(catalog),
            "-Isrc/engine",
            "-Isrc/simulation",
            "-include",
            str(catalog / "menu_background.h"),
        ]
        if (catalog/'cockpit-runtime.json').is_file():
            flags += ['-DPLAY_COCKPIT','-include',str(catalog/'cockpit_background.h')]
    if args.road_detail != "low":
        flags.append(
            "-DNEAR_ROAD_DETAIL=" + str(1 if args.road_detail == "near" else 2)
        )
    if args.road_stipple and not args.menu_catalog:
        from road_assets import prepare

        header = prepare(BUILD)
        flags.append('-DROAD_MODELS_HEADER="' + str(header) + '"')
    if args.play and not args.no_pipeline_prepare:
        flags.append("-DPIPELINE_PREPARE")
    if args.play and args.menu_catalog:
        flags.append('-DPLAY_EDITOR')
    if args.delay_upload:
        flags.append("-DTEST_LATE_VINT")
    if args.play:
        flags.append("-DLIVE_INPUT")
        run(
            [
                sim.PREFIX + "objcopy",
                "--weaken-symbol=extended_gamestep_input",
                next(BUILD.glob("*_c_extended_extended_gamestep.c.o")),
            ]
        )

    def compile(source):
        obj = BUILD / ("live_" + source.stem + ".o")
        lto = scene_lto and source.name in ['geometry.c','cockpit_geometry.c','track_scene.c','menu_scene.c','game.c','menu_game.c','svp_geometry.c']
        run([sim.PREFIX + "gcc", *flags, *(['-DRESTUNTS_HEADLESS'] if source in editor_core_sources else []), *(['-flto=1'] if lto else []), "-c", source, "-o", obj])
        return obj

    with concurrent.futures.ThreadPoolExecutor(max_workers=COMPILE_WORKERS) as pool:
        objects += list(pool.map(compile, sources))
    run(
        [
            sim.PREFIX + "gcc",
            "-m68000",
            "-mshort",
            "-nostdlib",
            "-Wl,--defsym=scene_sine=0x1c000",
            "-Wl,--defsym=original_wheel_sine=0x1c000",
            *([f"-Wl,--section-start=.data={H40_TELEMETRY_RAM_END:#x}"] if args.h40_replay_layout else []),
            *(["-Wl,--wrap=damp_collision_angle"] if collision_recovery else []),
            *(['-flto=1'] if scene_lto else []),
            *(["-Wl,--undefined=fault_bus"] if args.play else []),
            "-Wl,--wrap=legacy_u32_div_or_zero,--wrap=legacy_s32_div_or_zero,--gc-sections,--build-id=none,-T,src/simulation/live.ld,-Map="
            + str(BUILD / "live.map"),
            *objects,
            "-lgcc",
            "-o",
            BUILD / "live.elf",
        ]
    )
    lines = subprocess.check_output(
        [sim.PREFIX + "nm", "-S", BUILD / "live.elf"], text=True
    ).splitlines()
    sym = {p[-1]: int(p[0], 16) for l in lines if len(p := l.split()) >= 3}
    if args.h40_replay_layout:
        assert sym["__data_start"] >= H40_TELEMETRY_RAM_END, "H40 menu telemetry overlaps game data"
    assert (
        "track_poses" not in sym and "track_initial_pose" not in sym
    ), "Recorded pose arrays leaked into live ROM"
    if args.play:
        assert (
            "resource_replay_input_buffer" not in sym
        ), "Recorded controls leaked into playable ROM"
    from rom_layout import pack, sections, usage, check_renderer_template
    from background_row_policy import validate_linked_patches
    horizon_meta=None
    if args.menu_catalog and (catalog/'horizon-runtime.json').is_file():
        from horizon_runtime import validate_linked as validate_horizon
        horizon_meta=validate_horizon(BUILD/'live.elf',catalog)
        patch_layout=dict(format=horizon_meta['format'],source_bytes=horizon_meta['source_bytes'],expanded_tables=0)
    else:
        patch_layout = validate_linked_patches(BUILD / 'live.elf', reference=args.background_row_reference,
                                               menu=bool(args.menu_catalog))
    initial_layout = None
    if args.menu_catalog:
        from initialization_pointers import validate_linked
        initial_layout = validate_linked(BUILD / "live.elf", args.menu_catalog, args.initial_pointer_reference)
    from perimeter_fence import validate_linked as validate_fences
    fence_mode = validate_fences(BUILD / "live.elf", not args.perimeter_fence_reference, args.menu_catalog)
    elf = (BUILD / "live.elf").read_bytes()
    # Preserve only fixed SSP programs/tables. The shared packer clears every
    # CPU/data bank and checks ELF load addresses, section bounds and overlap.
    template = (ROOT / "build/track/stunts-svp-track.bin").read_bytes()
    check_renderer_template(template, (ROOT / "build/track/dispatcher.bin").stat().st_size)
    from prepare_rotation import sine_values
    expected_sine = struct.pack('>1024h', *sine_values())
    assert sym['scene_sine'] == 0x1c000, 'Shared rendering sine address changed'
    assert sym['original_wheel_sine'] == 0x1c000, 'Shared wheel sine address changed'
    assert template[0x1c000:0x1c800] == expected_sine, 'Renderer and original rotation sine values differ'
    rom = pack(template, elf)
    for section in sections(elf):
        (BUILD / (section["name"][1:] + ".bin")).write_bytes(section["data"])
    struct.pack_into(">II", rom, 0, 0xFFFFFC, sym["_start"])
    for off in range(8, 0x100, 4):
        struct.pack_into(">I", rom, off, sym["_start"])
    struct.pack_into(">I", rom, 0x78, sym["vblank_isr"])
    if args.play:
        for vector, name in enumerate(
            [
                "bus",
                "address",
                "illegal",
                "divide",
                "check",
                "overflow",
                "privilege",
                "trace",
                "line_a",
                "line_f",
            ],
            2,
        ):
            struct.pack_into(">I", rom, vector * 4, sym["fault_" + name])
    cockpit_meta=None
    if args.menu_catalog and (catalog/'cockpit-runtime.json').is_file():
        from viewport_raster import install
        cockpit_meta=json.loads((catalog/'cockpit-runtime.json').read_text())
        cockpit_meta['kernels']=install(rom,BUILD/'viewport-kernels',playable=True,
            vehicle=(catalog/'vehicle-render.json').is_file(), replay=args.h40_replay_layout)
    vehicle_meta=None
    if args.menu_catalog and (catalog/'vehicle-render.json').is_file():
        from vehicle_render import install as install_vehicle
        vehicle_meta=json.loads((catalog/'vehicle-render.json').read_text())
        vehicle_meta['kernels']=install_vehicle(rom,BUILD/'vehicle-kernels',
            cockpit_meta['kernels']['iram_symbols'],crash_fire=args.h40_replay_layout)
    cpu_meta=None
    if args.menu_catalog and (catalog/'cpu-render.json').is_file():
        from cpu_render import install as install_cpu
        cpu_meta=json.loads((catalog/'cpu-render.json').read_text())
        cpu_meta['kernels']=install_cpu(rom,BUILD/'cpu-kernels')
    cloud_meta=None
    if args.menu_catalog and (catalog/'clouds.json').is_file():
        from cloud_cache import install as install_clouds
        cloud_meta=install_clouds(rom,BUILD/'cloud-kernels')
    recovery_meta=None
    if args.menu_catalog and (catalog/'render-recovery.json').is_file():
        from render_recovery import install as install_recovery
        recovery_meta=json.loads((catalog/'render-recovery.json').read_text())
        recovery_meta['kernels']=install_recovery(rom,BUILD/'recovery-kernels',
            spinning_fast=args.h40_replay_layout)
    evolution_meta=None
    if args.menu_catalog and (catalog/'renderer-evolution.json').is_file():
        from renderer_evolution import install as install_evolution
        evolution_meta=json.loads((catalog/'renderer-evolution.json').read_text())
        evolution_meta['kernels']=install_evolution(rom,BUILD/'evolution-kernels',catalog)
    if horizon_meta:
        from horizon_runtime import install as install_horizon
        horizon_meta['kernels']=install_horizon(rom,BUILD)
    rom[0x120:0x150] = b"STUNTS LIVE ORIGINAL SIMULATION AND SVP".ljust(48, b" ")
    if args.menu_catalog:
        rom[0x190:0x1a0] = b"JM".ljust(16, b" ")  # Pad plus optional menu mouse.
        if args.play:
            rom[0x1b0:0x1b4] = b'RA\xf8\x20'
            struct.pack_into('>II',rom,0x1b4,0x200001,0x20ffff)
    struct.pack_into(
        ">H",
        rom,
        0x18E,
        sum(w[0] for w in struct.iter_unpack(">H", rom[0x200:])) & 65535,
    )
    (
        BUILD / ("stunts-svp-play.bin" if args.play else "stunts-svp-live.bin")
    ).write_bytes(rom)
    report = {
        "perimeter_fence": fence_mode,
        "initialization_pointer_layout": initial_layout,
        "background_patch_first_row": 31 if args.background_row_reference else 40,
        "background_patch_rows": 14 if args.background_row_reference else 5,
        "background_patch_bytes": 1792 if args.background_row_reference else 640,
        "background_patch_layout": patch_layout,
        "collision_recovery": "release-negative-fixed-points" if collision_recovery else "dos-reference",
        "scene_cpu": "optimized-exact" if scene_fast else "reference",
        "completion_service": completion_service,
        "scene_cpu_lto": scene_lto,
        "cpu_work": cpu_work_meta,
        "vector_contact": vector_contact_meta,
        "query_scene": query_scene_meta,
        "physics_fallback": physics_fallback_meta,
        "shared_physics": "amalgamated-exact" if shared_fast else "reference",
        "opponent_rate": 10 if opponent_half_rate else 20,
        "opponent_timestep": "dos-actor-local" if opponent_half_rate else "original-global",
        "collision_corners": "reference" if args.matrix_vector_reference or args.collision_corner_reference or args.baseline_physics else "68000-six-products",
        "matrix_vector": "c-reference" if args.matrix_vector_reference else "68000-exact",
        "horizon_runtime": horizon_meta,
        "rom_regions": usage(elf),
        "rom_sha256": hashlib.sha256(rom).hexdigest(),
        "cockpit_runtime": cockpit_meta,
        "vehicle_render": vehicle_meta,
        "cpu_render": cpu_meta,
        "cloud_kernels": cloud_meta,
        **({'render_recovery':recovery_meta}if recovery_meta else{}),
        **({'renderer_evolution':evolution_meta}if evolution_meta else{}),
        "main_ram_bytes": sym["__bss_end"] - sym["__data_start"],
        **({"ram_start": hex(sym["__data_start"])} if args.h40_replay_layout else {}),
        "ram_end": hex(sym["__bss_end"]),
        "future_replay_pose_arrays": 0,
        "sound_effects": bool(args.play and args.menu_catalog),
        "music": False,
        "audio_processor": "Z80" if args.play and args.menu_catalog else None,
        "audio_sequencer_hz": 100 if args.play and args.menu_catalog else 0,
        "recorded_input_bytes": 0 if args.play else 1916,
        "clipping_divider": json.loads(
            (ROOT / "build/track/build.json").read_text()
        ).get("clipping_divider", "rom"),
        "entry": sym["_start"],
        "interactive": args.play,
        "forced_late_vint": args.delay_upload,
        "fast_rotation": not args.no_fast_rotation,
        "native_record_alignment": 1 if args.baseline_physics else 2,
        "simulation_rate": args.rate,
        "initial_sequence": args.sequence_start,
        "initialization_sha256": hashlib.sha256(
            (BUILD / "initial.h").read_bytes()
        ).hexdigest(),
        "test_only_unsafe_upload": False,
        "scene_preparation_overlap": args.play and not args.no_pipeline_prepare,
        "grid_instance_cache": not args.no_grid_cache,
        "geometry_simulation_overlap": args.play and not args.no_geometry_overlap,
        "road_detail": args.road_detail,
        "road_stipple": args.road_stipple,
        "menu_catalog": str(args.menu_catalog) if args.menu_catalog else None,
    }
    (BUILD / ("build-play.json" if args.play else "build-live.json")).write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
