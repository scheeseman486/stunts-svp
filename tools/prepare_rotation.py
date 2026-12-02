#!/usr/bin/env python3
"""Expand the pinned original quarter-wave sine table without approximating it."""
from pathlib import Path
import argparse, re

ROOT = Path(__file__).resolve().parents[1]


def sine_values():
    source = (ROOT / "third_party/restunts-bb11/src/restunts/c/math/math.c").read_text()
    block = source.split("legacy_s16 sintab[] = {", 1)[1].split("};", 1)[0]
    quarter = [int(x) for x in re.findall(r"-?\d+", block)]
    assert len(quarter) == 257
    sine = []
    for angle in range(1024):
        quadrant, index = divmod(angle, 256)
        sine.append(
            [
                quarter[index],
                quarter[256 - index],
                -quarter[index],
                -quarter[256 - index],
            ][quadrant]
        )
    return sine


def prepare(output, shared_rom=False):
    sine = sine_values()
    output.mkdir(parents=True, exist_ok=True)
    if shared_rom:
        (output / "rotation_sine.h").write_text(
            "/* Linked to the byte-exact fixed SVP sine table. */\n"
            "extern const legacy_s16 scene_sine[1024];\n"
            "#define rotation_sine scene_sine\n"
        )
        return
    (output / "rotation_sine.h").write_text(
        "/* Generated exactly from the pinned original quarter-wave table. */\nstatic const legacy_s16 rotation_sine[1024]={"
        + ",".join(map(str, sine))
        + "};\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    prepare(parser.parse_args().output)
