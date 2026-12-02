#!/usr/bin/env python3
"""Compile the pinned recovered classic simulation for a bare 68000."""
from pathlib import Path
import os, re, subprocess, json, concurrent.futures, argparse, struct, hashlib
from project_paths import SIMULATION, assert_disposable_build
from build_resources import apply as limit_build, COMPILE_WORKERS

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "third_party/restunts-bb11/src/restunts/c"
BUILD = ROOT / "build/simulation"
STRICT_ALIGNMENT = False
PREFIX = os.environ.get("M68K_PREFIX", str(ROOT / "third_party/m68k-elf-7.1.0-Linux-x86_64/bin/m68k-elf-"))


def main():
    limit_build()
    global BUILD
    assert_disposable_build()
    parser = argparse.ArgumentParser()
    parser.add_argument("--bootstrap", action="store_true")
    parser.add_argument("--elf-only", action="store_true")
    parser.add_argument("--fast-divide", action="store_true")
    parser.add_argument("--fast-math", action="store_true")
    parser.add_argument("--half-rate-particles", action="store_true")
    parser.add_argument("--rom-track-tables", action="store_true")
    parser.add_argument("--matrix-vector-reference", action="store_true")
    parser.add_argument("--collision-corner-reference", action="store_true")
    parser.add_argument("--collision-search-fast", action="store_true")
    parser.add_argument("--completion-service", action="store_true")
    parser.add_argument("--cpu-work", action="store_true")
    parser.add_argument("--cpu-hot-o3", action="store_true")
    parser.add_argument("--vector-contact-settings", type=Path)
    parser.add_argument("--query-scene-settings", type=Path)
    parser.add_argument("--physics-fallback-settings", type=Path)
    parser.add_argument("--matrix-vector-source", type=Path)
    parser.add_argument("--opponent-half-rate", action="store_true")
    parser.add_argument("--int16", action="store_true")
    parser.add_argument("--opt", choices=["s", "2", "3"], default="s")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--initial-header", type=Path)
    args = parser.parse_args()
    if args.cpu_hot_o3 and not args.collision_search_fast:
        parser.error("Hot physics optimization requires shared physics")
    if args.collision_search_fast and not args.fast_math:
        parser.error("Shared physics optimization requires --fast-math")
    if args.vector_contact_settings and not args.cpu_work:
        parser.error("Vector/contact transforms require the selected CPU source tree")
    if args.query_scene_settings and not args.cpu_work:
        parser.error("Query/scene transforms require the selected CPU source tree")
    if args.physics_fallback_settings and not args.cpu_work:
        parser.error("Physics/fallback transforms require the selected CPU source tree")
    if args.matrix_vector_source and not (args.fast_math and args.cpu_work):
        parser.error("A selected matrix-vector source requires CPU fast math")
    base = BUILD
    if args.output:
        BUILD = args.output.resolve()
    if BUILD != base and not args.bootstrap:
        BUILD.mkdir(parents=True, exist_ok=True)
        (BUILD / "initial.h").write_bytes(
            (args.initial_header or SIMULATION / "initial.h").read_bytes()
        )
    BUILD.mkdir(parents=True, exist_ok=True)
    cmake = (CORE.parents[2] / "CMakeLists.txt").read_text()
    files = cmake.split("set(common_sources", 1)[1].split(")", 1)[0].split()
    sources = [
        CORE / name
        for name in files
        if not name.startswith(("extended/", "hires/"))
        or name
        in (
            "extended/extended_gamestep.c",
            "extended/extended_trkutil.c",
            "extended/extended_race_route.c",
            "extended/extended_opponent.c",
            "extended/extended_owoot_route.c",
            "extended/extended_owoot_jump.c",
            "extended/extended_owoot_gates.c",
        )
    ] + [
        CORE / "headless/headless.c",
        ROOT / "src/boot.S",
        ROOT / "src/simulation/probe.c",
        ROOT / "src/simulation/runtime.c",
    ]
    if args.collision_search_fast:
        if CORE == ROOT / 'third_party/restunts-bb11/src/restunts/c':
            parser.error('Shared physics optimization requires the generated source overlay')
        from shared_physics_overlay import GROUPS, REMOVED
        sources = [p for p in sources if not p.is_relative_to(CORE) or p.relative_to(CORE).as_posix() not in REMOVED]
        sources += [CORE / name for name in GROUPS]
    if args.fast_divide:
        sources.append(ROOT / "src/simulation/arithmetic.c")
    if args.fast_math:
        sources.append(args.matrix_vector_source.resolve() if args.matrix_vector_source else ROOT / "src/simulation/math_68000.c")
    corner_fast = args.fast_math and not args.matrix_vector_reference and not args.collision_corner_reference and CORE != ROOT / 'third_party/restunts-bb11/src/restunts/c'
    if corner_fast:
        sources.append(ROOT / 'src/simulation/collision_corners_68000.c')
    if args.opponent_half_rate and CORE == ROOT / "third_party/restunts-bb11/src/restunts/c":
        parser.error("Opponent cadence requires the generated timestep overlay")
    if args.half_rate_particles and CORE == ROOT / "third_party/restunts-bb11/src/restunts/c":
        parser.error("Half-rate particles require the generated source overlay")
    flags = [
        "-m68000",
        "-g",
        "-O" + args.opt,
        "-fomit-frame-pointer",
        "-ffreestanding",
        "-fno-builtin",
        "-fwrapv",
        "-fno-strict-aliasing",
        "-ffunction-sections",
        "-fdata-sections",
        "-fno-common",
        "-DRESTUNTS_HEADLESS",
        "-I" + str(CORE),
        "-Isrc/simulation",
        "-I" + str(BUILD),
        "-Wno-pointer-sign",
    ]
    if args.collision_search_fast:
        flags.append("-DSTUNTS_COLLISION_FAST")
    else:
        flags.append("-DMATRIX_VECTOR_SPARSE_DISABLE")
    if args.cpu_work:
        if not args.collision_search_fast:parser.error("CPU work requires shared physics")
        flags.append("-DSTUNTS_CPU_WORK")
    if args.completion_service:
        flags.append("-DSTUNTS_COMPLETION_SERVICE")
    if args.opponent_half_rate:
        flags.append("-DSTUNTS_OPPONENT_HALF_RATE")
    if args.rom_track_tables:
        flags.append("-DSTUNTS_ROM_TRACK_TABLES")
    if args.int16:
        flags.append("-mshort")
    if args.matrix_vector_reference:
        flags.append("-DMATRIX_VECTOR_REFERENCE")
    if not args.bootstrap:
        flags += ["-DSIMULATION_INITIALIZED"]
        if BUILD == base:
            flags += ["-I" + str(SIMULATION)]

    def compile(source):
        obj = BUILD / (source.relative_to(ROOT).as_posix().replace("/", "_") + ".o")
        if args.matrix_vector_source and source == args.matrix_vector_source.resolve():
            # Keep this compilation unit's link position when its generated
            # source moves between catalogs; file naming must not move code.
            obj = BUILD / 'src_simulation_math_68000.c.o'
        hot = args.cpu_hot_o3 and source.is_relative_to(CORE) and source.relative_to(CORE).as_posix() in ["track/shared_collision.c", "stateply/shared_wheels.c"]
        alignment = ["-mstrict-align"] if STRICT_ALIGNMENT and source.suffix == ".c" else []
        command = [PREFIX + "gcc", *alignment, *flags, *(["-O3"] if hot else []), "-c", str(source), "-o", str(obj)]
        if corner_fast and source == CORE / 'physics/physics_collision.c':
            command.insert(1, '-DCOLLISION_CORNER_FAST')
        result = subprocess.run(
            command,
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        if result.returncode:
            raise RuntimeError(str(source) + "\n" + result.stdout)
        subprocess.run(
            [
                PREFIX + "objcopy",
                *[
                    f"--globalize-symbol={n}"
                    for n in (
                        "g_kevinrandom_seed",
                        "math_mat_rot_temp",
                        "math_mat_x_rot",
                        "math_mat_y_rot",
                        "math_mat_z_rot",
                        "wheel_controls",
                    )
                ],
                str(obj),
            ],
            check=True,
        )
        if args.fast_math and source in (
            CORE / "math/math.c",
            CORE / "stateply/stateply_motion.c",
            CORE / "stateply/shared_wheels.c",
        ):
            subprocess.run(
                [
                    PREFIX + "objcopy",
                    *[
                        f"--weaken-symbol={n}"
                        for n in (
                            "position_to_word",
                            "physics_position_to_vector",
                            "mat_mul_vector",
                            "mat_mul_vector2",
                            "mat_multiply",
                        )
                    ],
                    str(obj),
                ],
                check=True,
            )
        return obj

    with concurrent.futures.ThreadPoolExecutor(max_workers=COMPILE_WORKERS) as pool:
        objects = list(pool.map(compile, sources))
    command = [
        PREFIX + "gcc",
        "-m68000",
        "-nostdlib",
        "-Wl,--gc-sections,--build-id=none,-T,src/simulation/probe.ld,-Map="
        + str(BUILD / "simulation.map"),
        *map(str, objects),
        "-lgcc",
        "-o",
        str(BUILD / "simulation.elf"),
    ]
    if args.fast_divide:
        command.insert(
            1, "-Wl,--wrap=legacy_u32_div_or_zero,--wrap=legacy_s32_div_or_zero"
        )
    subprocess.run(command, cwd=ROOT, check=True)
    symbols = subprocess.check_output(
        [PREFIX + "nm", "-S", str(BUILD / "simulation.elf")], text=True
    )
    (BUILD / "symbols.txt").write_text(symbols)
    if args.elf_only:
        return
    subprocess.run(
        [
            PREFIX + "objcopy",
            "-O",
            "binary",
            str(BUILD / "simulation.elf"),
            str(BUILD / "m68k.bin"),
        ],
        check=True,
    )
    sym = {
        p[-1]: int(p[0], 16)
        for line in symbols.splitlines()
        if len(p := line.split()) >= 3
    }
    rom = bytearray(0x200000)
    code = (BUILD / "m68k.bin").read_bytes()
    rom[0x2000 : 0x2000 + len(code)] = code
    struct.pack_into(">II", rom, 0, 0xFFFFFC, sym["_start"])
    for i in range(8, 0x100, 4):
        struct.pack_into(">I", rom, i, sym["_start"])
    for off, size, value in [
        (0x100, 16, "SEGA MEGA DRIVE"),
        (0x120, 48, "STUNTS 68000 SIMULATION ORACLE"),
        (0x150, 48, "Virtua Racing"),
        (0x180, 14, "GM 00000003-00"),
        (0x190, 16, "J"),
        (0x1F0, 16, "JUE"),
    ]:
        rom[off : off + size] = value.encode().ljust(size, b" ")
    struct.pack_into(">IIII", rom, 0x1A0, 0, len(rom) - 1, 0xFF0000, 0xFFFFFF)
    struct.pack_into(">4H", rom, 0x1C8, 0x5356, 0x1001, 0, 0x400)
    struct.pack_into(
        ">H",
        rom,
        0x18E,
        sum(w[0] for w in struct.iter_unpack(">H", rom[0x200:])) & 65535,
    )
    (BUILD / "stunts-svp-simulation.bin").write_bytes(rom)
    report = {
        "shared_physics": "amalgamated-exact" if args.collision_search_fast else "reference",
        "cpu_collision_query": args.cpu_work,
        "vector_contact": json.loads(args.vector_contact_settings.read_text()) if args.vector_contact_settings else None,
        "query_scene": json.loads(args.query_scene_settings.read_text()) if args.query_scene_settings else None,
        "physics_fallback": json.loads(args.physics_fallback_settings.read_text()) if args.physics_fallback_settings else None,
        "matrix_vector_source_sha256": hashlib.sha256((args.matrix_vector_source or ROOT/'src/simulation/math_68000.c').read_bytes()).hexdigest() if args.fast_math else None,
        "hot_shared_units_optimization": "3" if args.cpu_hot_o3 else args.opt,
        "opponent_rate": 10 if args.opponent_half_rate else 20,
        "collision_corners": "68000-six-products" if corner_fast else "reference",
        "rom_sha256": hashlib.sha256(rom).hexdigest(),
        "code_and_resource_span": len(code),
        "main_ram_bytes": sym["__bss_end"] - sym["__data_start"],
        "ram_end": hex(sym["__bss_end"]),
        "initialized": not args.bootstrap,
        "int_bits": 16 if args.int16 else 32,
        "optimization": args.opt,
    }
    (BUILD / "build.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
