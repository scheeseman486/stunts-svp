#!/usr/bin/env python3
"""Build the original-model SVP rendering slice from local original assets."""
from pathlib import Path
import hashlib, json, os, struct, subprocess, argparse, re
from collections import Counter
from svp_kernels import kernels as clipping_kernels
from matrix_program import source as matrix_program
from overlay_loader import dispatcher_source, install_lengths
from tile_pack_pipeline import source as tile_pack_source,editor_source
from span_setup import single_masks

from check_build_layout import check as check_layout

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build/scene"


def run(args):
    subprocess.run(list(map(str, args)), cwd=ROOT, check=True)


def main():
    check_layout()
    global BUILD
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--scene",
        choices=[
            "showcase",
            "track",
            "primitives",
            "shades",
            "wheels",
            "background",
            "batches",
            "camera",
        ],
        default="showcase",
    )
    parser.add_argument("--cold-divider", action="store_true")
    parser.add_argument("--scene-source", type=Path, help="Diagnostic fixture source override")
    args = parser.parse_args()
    if args.scene != "showcase":
        BUILD = ROOT / ("build/" + args.scene)
    scene_source = ROOT / (
        {
            "track": "src/engine/track_scene.c",
            "primitives": "src/engine/primitive_scene.c",
            "shades": "src/engine/shade_scene.c",
            "wheels": "src/engine/wheel_scene.c",
            "showcase": "src/engine/scene.c",
            "background": "src/engine/background_scene.c",
            "batches": "src/engine/batch_scene.c",
            "camera": "src/engine/camera_scene.c",
        }[args.scene]
    )
    if args.scene_source:
        scene_source = args.scene_source.resolve()
    BUILD.mkdir(parents=True, exist_ok=True)
    run(["python3", "tools/prepare_background.py"])
    run(
        [
            "python3",
            ROOT
            / (
                {
                    "track": "tools/prepare_track.py",
                    "primitives": "tools/prepare_primitives.py",
                    "shades": "tools/prepare_shades.py",
                    "wheels": "tools/prepare_wheels.py",
                    "showcase": "tools/convert_models.py",
                    "background": "tools/convert_models.py",
                    "batches": "tools/convert_models.py",
                    "camera": "tools/convert_models.py",
                }[args.scene]
            ),
            *(
                ["--output", BUILD]
                if args.scene in ["background", "showcase", "batches", "camera"]
                else []
            ),
        ]
    )
    asm = ROOT / ".cache/tooling/ssp16asm/release/ssp16asm"
    from edge_slopes import source as slope_source, install as install_slopes, SELECTED
    blobs = {}
    for name in [
        "dispatcher",
        "geometry",
        "span_renderer",
        "sort",
        "geometry_helpers",
        "geometry_near",
        "wheel",
        "tile_pack",
    ]:
        source = ROOT / ("src/svp/" + name + ".svp")
        if name == "span_renderer":
            generated = BUILD / "span_renderer-selected.svp"
            generated.write_text(slope_source(source.read_text(), SELECTED))
            source = generated
        if name == "tile_pack":
            generated = BUILD / "tile_pack.svp"
            generated.write_text(editor_source(tile_pack_source(source.read_text())))
            source = generated
        if name == "dispatcher":
            source = BUILD / "dispatcher.svp"
            source.write_text(dispatcher_source())
        labels = re.findall(r"(?m)^\s*([A-Za-z_][A-Za-z_0-9]*):", source.read_text())
        duplicates = [label for label, count in Counter(labels).items() if count > 1]
        if duplicates:
            raise ValueError(f"Duplicate SSP labels in {source}: {duplicates}")
        assembled = subprocess.run(
            list(map(str, [asm, source, BUILD / (name + ".bin")])),
            cwd=ROOT,
            check=True,
            text=True,
            capture_output=True,
        )
        print(assembled.stdout, end="")
        if name == "span_renderer":
            symbols = {
                k: int(v, 16)
                for k, v in re.findall(
                    r"(?m)^([A-Za-z_][A-Za-z_0-9]*) -> ([0-9A-Fa-f]+)$",
                    assembled.stdout,
                )
            }
            slope_symbols = symbols
            assert symbols["last"] - symbols["span_interior"] == 62
            assert (
                symbols["pattern_ready"] < symbols["wheel_begin"]
            ), "Raster code overlaps wheel entry"

        blobs[name] = (BUILD / (name + ".bin")).read_bytes()
        if name=='tile_pack':
            pack_words=int(re.search(r'(?m)^editor_pack_end -> ([0-9A-Fa-f]+)$',assembled.stdout)[1],16)
            assert pack_words<=0x280
        if name == "sort":
            symbols = {k: int(v, 16) for k, v in re.findall(
                r"(?m)^(\w+) -> ([0-9A-Fa-f]+)$", assembled.stdout)}
            assert struct.unpack_from(">2H", blobs[name], symbols["depth_lookup"]*2) == (0x1430, 0x0230)
            assert symbols["depth_dram"] < 1024
            assert symbols["flatten_copy_done"] - symbols["flatten_copy"] == 128
            (BUILD / "sort-layout.json").write_text(json.dumps(symbols, indent=2)+"\n")
    matrix_source = BUILD / "matrix.svp"
    matrix_source.write_text(
        (ROOT / "src/svp/matrix.svp").read_text() + "\norg e400\n" + matrix_program()
    )
    matrix_assembly = subprocess.run(
        list(map(str, [asm, matrix_source, BUILD / "matrix.bin"])),
        cwd=ROOT,
        check=True,
        text=True,
        capture_output=True,
    )
    print(matrix_assembly.stdout, end="")
    matrix_bytes = (
        int(
            re.search(r"(?m)^matrix_end -> ([0-9A-Fa-f]+)$", matrix_assembly.stdout)[1],
            16,
        )
        * 2
    )
    assert matrix_bytes <= 2048, "Matrix evaluator exceeds IRAM"

    blobs["matrix"] = (BUILD / "matrix.bin").read_bytes()
    if not args.cold_divider:
        hot = clipping_kernels(BUILD)
        assert (
            len(blobs["geometry"]) <= 0x600
        ), "Reserve IRAM 0300..03FF for the divider"
        blobs["geometry"] = hot["geometry"].ljust(0x600, b"\0") + hot["divider"][0x600:]
        blobs["geometry_helpers"] = hot["geometry_helpers"]
        blobs["geometry_near"] = hot["geometry_near"]
        blobs["wheel"] = hot["wheel"]
        blobs["span_renderer"] = hot["span_renderer"]
        slope_symbols = json.loads((BUILD / 'iram-layout.json').read_text())['span_renderer']
    prefix = os.environ.get(
        "M68K_PREFIX",
        str(ROOT / "third_party/m68k-elf-7.1.0-Linux-x86_64/bin/m68k-elf-"),
    )
    run(
        [
            prefix + "gcc",
            "-m68000",
            "-mshort",
            "-O2",
            "-fomit-frame-pointer",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-Wno-misleading-indentation",
            "-DGEOMETRY_PROFILE",
            "-DSVP_GEOMETRY",
            *(["-DBACKGROUND_MAX_COLUMN_STEP=" + str(int(os.environ["BACKGROUND_PROBE_COLUMN_STEP"]))]
              if "BACKGROUND_PROBE_COLUMN_STEP" in os.environ else []),
            "-ffreestanding",
            "-fno-builtin",
            "-fwrapv",
            "-nostdlib",
            "-Isrc",
            "-I" + str(BUILD),
            *(["-Igenerated/track"] if args.scene == "track" else []),
            "-Wl,-T,src/genesis.ld,--build-id=none,-Map=" + str(BUILD / "scene.map"),
            ROOT / "src/boot.S",
            ROOT / "src/genesis.c",
            ROOT / "src/svp_geometry.c",
            ROOT / "src/runtime.c",
            ROOT / "src/scene_demo.c",
            ROOT / "src/engine/geometry.c",
            scene_source,
            "-lgcc",
            "-o",
            BUILD / "scene.elf",
        ]
    )
    run([prefix + "objcopy", "-O", "binary", BUILD / "scene.elf", BUILD / "m68k.bin"])
    code = (BUILD / "m68k.bin").read_bytes()
    loader = blobs["dispatcher"]
    assert len(loader) <= 0x2000, "Dispatcher overlaps 68000 boot code"
    kernel = blobs["span_renderer"]
    assert all(len(blobs[n]) <= 2048 for n in ["geometry", "span_renderer", "sort"])
    symbols = subprocess.check_output(
        [prefix + "nm", str(BUILD / "scene.elf")], text=True
    ).splitlines()
    sym = {
        line.split()[-1]: int(line.split()[0], 16)
        for line in symbols
        if len(line.split()) == 3
    }
    entry = sym["_start"]
    rom = bytearray(0x200000)
    rom[0x800 : len(loader)] = loader[0x800:]
    assert 0x2000 + len(code) <= len(rom)
    rom[0x2000 : 0x2000 + len(code)] = code
    rom[0x16000 : len(blobs["geometry_helpers"])] = blobs["geometry_helpers"][0x16000:]
    if not args.cold_divider and "quad_geometry" in hot:
        rom[0x15000:len(hot["quad_geometry"])]=hot["quad_geometry"][0x15000:]
    assert (
        len(blobs["geometry_near"]) <= 0x18000
    ), "Near helpers overlap wheel setup ROM"
    rom[0x16A00 : len(blobs["geometry_near"])] = blobs["geometry_near"][0x16A00:]
    assert len(blobs["wheel"]) <= 0x1A000
    rom[0x18000 : len(blobs["wheel"])] = blobs["wheel"][0x18000:]
    for off, name in [
        (0x1A000, "geometry"),
        (0x1A800, "span_renderer"),
        (0x1B000, "sort"),
    ]:
        rom[off : off + 2048] = blobs[name].ljust(2048, b"\0")
    assert len(blobs["matrix"]) < 0x20000
    rom[0x1B800:0x1C000] = blobs["matrix"][:2048].ljust(2048, b"\0")
    rom[0x1C800 : len(blobs["matrix"])] = blobs["matrix"][0x1C800:]
    sine = sym["scene_sine"] - 0x2000
    rom[0x1C000:0x1C800] = code[sine : sine + 2048]
    assert len(blobs["matrix"]) <= 0x1D000
    assert len(blobs["tile_pack"]) <= 2048
    rom[0x1D000:0x1D800] = blobs["tile_pack"].ljust(2048, b"\0")
    overlay_lengths = [
        len(blobs[n]) // 2 for n in ["geometry", "span_renderer", "sort"]
    ] + [matrix_bytes // 2]
    assert all(len(blobs[n]) % 2 == 0 for n in ["geometry", "span_renderer", "sort"])
    install_lengths(rom, overlay_lengths + [pack_words])
    struct.pack_into('>H',rom,0x0f20*2+14,len(blobs['tile_pack'])//2)
    for z in range(8192):
        struct.pack_into(
            ">H", rom, 0x10000 + z * 2, min(32767, (168 * 8192) // max(1, z))
        )
    for y in range(160):
        struct.pack_into(">H", rom, 0x14000 + y * 2, y // 16 * 1024 + y % 16 * 2)
    for x in range(64):
        struct.pack_into(">H", rom, 0x14200 + x * 2, x // 2 * 32 + (x & 1))
    for i, v in enumerate(
        [0xFFFF, 0x0FFF, 0x00FF, 0x000F, 0xF000, 0xFF00, 0xFFF0, 0xFFFF]
    ):
        struct.pack_into(">H", rom, 0x14400 + i * 2, v)
    for color in range(16):
        struct.pack_into(">H", rom, 0x14410 + color * 2, color * 0x1111)
    for i, v in enumerate([0xF000, 0x0F00, 0x00F0, 0x000F]):
        struct.pack_into(">H", rom, 0x14430 + i * 2, v)
    for pair in range(256):
        swapped = ((pair & 15) << 4) | (pair >> 4)
        struct.pack_into(">H", rom, 0x14600 + pair * 2, swapped * 0x0101)
    for i, mask in enumerate(single_masks()):
        struct.pack_into(">H", rom, 0x14800 + i * 2, mask)
    install_slopes(rom, SELECTED, slope_symbols)
    struct.pack_into(">II", rom, 0, 0xFFFFFC, entry)
    for i in range(8, 0x100, 4):
        struct.pack_into(">I", rom, i, entry)
    struct.pack_into(">I", rom, 0x78, sym["vblank_isr"])
    for off, size, value in [
        (0x100, 16, "SEGA MEGA DRIVE"),
        (0x110, 16, "(C)STUNTS-SVP 26"),
        (0x120, 48, "STUNTS ORIGINAL MODEL SLICE"),
        (0x150, 48, "Virtua Racing"),
        (0x180, 14, "GM 00000002-00"),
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
    (
        BUILD
        / (
            "stunts-svp-"
            + ("scene" if args.scene == "showcase" else args.scene)
            + ".bin"
        )
    ).write_bytes(rom)
    section_lines = subprocess.check_output(
        [prefix + "size", "-A", str(BUILD / "scene.elf")], text=True
    ).splitlines()
    sections = {
        line.split()[0]: int(line.split()[1])
        for line in section_lines
        if len(line.split()) >= 3 and line.split()[0].startswith(".")
    }
    report = {
        "scene": args.scene,
        "overlay_words": dict(
            zip(["geometry", "span_renderer", "sort", "matrix"], overlay_lengths)
        ),
        "tile_pack_words": pack_words,
        "editor_ui_words": len(blobs["tile_pack"]) // 2,
        "clipping_divider": "rom" if args.cold_divider else "iram_0300",
        "rom_sha256": hashlib.sha256(rom).hexdigest(),
        "rom_payload_span_bytes": len(code),
        "m68k_text_bytes": sections.get(".text", 0),
        "model_asset_bytes": sections.get(".assets", 0),
        "iram_overlays": {
            **{
                name: len(blobs[name]) for name in ["geometry", "span_renderer", "sort"]
            },
            "matrix": matrix_bytes,
        },
        "entry": entry,
        "iram_bytes": len(kernel),
        "bss_bytes": sym["__bss_end"] - sym["__bss_start"],
        "ram_end": hex(sym["__bss_end"]),
    }
    (BUILD / "build.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
