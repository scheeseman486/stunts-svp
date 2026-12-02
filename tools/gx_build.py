"""Link an observation-only frontend to pinned GX objects."""

from pathlib import Path
import subprocess
from build_resources import command as limited_command

ROOT = Path(__file__).resolve().parents[1]


def link_frontend(source_file, binary):
    source = ROOT / "third_party/genesis-plus-gx"
    database = subprocess.check_output(
        ["make", "-C", str(source), "-f", "Makefile.libretro", "-pn", "HAVE_CHD=0"],
        text=True,
    )
    objects = next(
        line.split(":=", 1)[1].split()
        for line in database.splitlines()
        if line.startswith("OBJECTS :=")
    )
    includes = [
        "core",
        "libretro",
        "libretro/libretro-common/include",
        "core/m68k",
        "core/z80",
        "core/sound",
        "core/input_hw",
        "core/cd_hw",
        "core/cart_hw",
        "core/cart_hw/svp",
        "core/ntsc",
    ]
    command = [
        "gcc",
        "-O2",
        "-DLSB_FIRST",
        "-DBYTE_ORDER=LITTLE_ENDIAN",
        "-DHAVE_ZLIB",
        "-DMAXROMSIZE=33554432",
    ]
    command += ["-I" + str(source / i) for i in includes]
    command += (
        [str(source_file)]
        + [str(source / o) for o in objects]
        + ["-lm", "-o", str(binary)]
    )
    if source_file.name in ["gx_scene.c", "gx_game.c"]:
        command += ["-Wl,--wrap=render_line"]
    subprocess.run(limited_command(command), check=True)
