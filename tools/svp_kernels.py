"""Assemble exact helper copies in spare space of their resident overlays.

Original triangle ROM bodies remain the arithmetic reference. Relocated hot
copies retain their arithmetic; convex quads use a bounded companion ROM path.
"""

from pathlib import Path
import re
import subprocess
from clipping_kernels import near_source, intersection_sources, domain_source
from raster_pipeline import source as raster_source
from geometry_pipeline import direct_ram, triangles, vertices

ROOT = Path(__file__).resolve().parents[1]


def sources():
    from edge_slopes import source as slope_source, SELECTED
    helper = (ROOT / "src/svp/geometry_helpers.svp").read_text()
    near = (ROOT / "src/svp/geometry_near.svp").read_text()
    wheel = (ROOT / "src/svp/wheel.svp").read_text()
    divider = (ROOT / "src/svp/divide_fast.svp").read_text()
    clamp = "org 0340\n" + helper.split("org b300\n", 1)[1].split("org b3f0", 1)[0]
    clip = (
        "org 0360\n" + helper.split("org b000\n", 1)[1].split("intersection:\n", 1)[0]
    )
    clip = clip.replace("@intersection", "00c6")
    inside = (
        "org 03e4\nnear_inside:\n"
        + near.split("near_inside:\n", 1)[1].split("near_intersection:\n", 1)[0]
    )
    first, second = intersection_sources(helper)
    geometry = triangles(vertices((ROOT / "src/svp/geometry.svp").read_text()))
    geometry = (
        geometry.replace("org 0100\n", first + domain_source() + "\norg 0100\n")
        + second
    )
    needle="    cmpi 03\n    bra z=0, @fallback\n"
    assert geometry.count(needle)==1
    geometry=geometry.replace(needle,"    cmpi 03\n    bra z=0, a800\n")
    return {
        "geometry_helpers": direct_ram(helper.replace("call always, b200", "call always, 0300"))[0],
        "geometry_near": direct_ram(near_source(near)
        .replace("call always, b200", "call always, 0300")
        .replace("call always, b300", "call always, 0340")
        .replace("call always, @near_inside", "call always, 03e4"))[0],
        "divider": direct_ram(divider + clamp + clip + inside)[0],
        "geometry": direct_ram(geometry.replace("call always, b300", "call always, 0340").replace(
            "call z=0, b000", "call z=0, 0360"
        ))[0],
        "wheel": wheel.replace("call always, cf00", "call always, 0390"),
        # Raster R4 selects RAM1 even during its RAM0 circular-paint intervals.
        # The same conservative dead-pointer rewrite preserves every access.
        "span_renderer": direct_ram(raster_source(slope_source((ROOT / "src/svp/span_renderer.svp").read_text(), SELECTED)))[0]
        + "\norg 0390\n"
        + wheel.split("org cf00\n", 1)[1],
    }


def kernels(directory, negative=False):
    directory.mkdir(parents=True, exist_ok=True)
    generated = sources()
    if negative:
        assert generated["divider"].count("mod z=0, neg") == 1
        generated["divider"] = generated["divider"].replace(
            "mod z=0, neg", "mod always, neg"
        )
    blobs = {}
    layout = {}
    for name, text in generated.items():
        source = directory / (name + "-iram.svp")
        binary = directory / (name + "-iram.bin")
        source.write_text(text)
        result = subprocess.run(
            [str(ROOT / ".cache/tooling/ssp16asm/release/ssp16asm"), str(source), str(binary)],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        assert "Application error" not in result.stdout, result.stdout
        blobs[name] = binary.read_bytes()
        symbols = {
            k: int(v, 16)
            for k, v in re.findall(r"(?m)^(\w+) -> ([0-9A-Fa-f]+)$", result.stdout)
        }
        layout[name] = symbols
        if name == "divider":
            assert symbols["divide"] == 0x300
            assert symbols["divide_zero"] + 1 <= 0x340
            assert symbols["clamp"] == 0x340
            assert symbols["clamp_return"] + 1 <= 0x360
            assert symbols["clip"] == 0x360
            assert symbols["yes"] + 3 <= 0x3E4
            assert symbols["near_inside"] == 0x3E4
        if name == "geometry":
            assert symbols["intersection"] == 0xC6
            assert symbols["vertexdone"] + 10 <= symbols["intersection"]
            assert symbols["near_domain_hot"] == 0xE3
            assert symbols["canonical"] + 3 <= symbols["near_domain_hot"]
            assert symbols["domain_reject"] + 4 <= 0x100
            assert symbols["faces"] == 0x100
            assert symbols["ordered"] == 0x2C9
            assert symbols["report_word"] + 9 <= symbols["ordered"]
            assert symbols["intersection_done"] + 5 <= 0x300
            assert symbols["emit_record"] - symbols["emit_polygon"] == 32
        if name == "geometry_near":
            assert symbols["near_domain_continuation"] == 0xB504
        if name == "span_renderer":
            assert symbols["pattern_ready"] < 0x380
            assert symbols["wheel_begin"] == 0x380
            assert symbols["wheel_resume"] + 9 <= 0x390
            assert symbols["cache_blit"] == 0x390
    assert 0x600 < len(blobs["divider"]) <= 0x800
    assert len(blobs["geometry"]) <= 0x600
    assert 0x714 <= len(blobs["span_renderer"]) <= 0x800
    from quad_geometry import source as quad_source
    text=direct_ram(quad_source((ROOT/"src/svp/geometry_near.svp").read_text(),layout["geometry"]))[0]
    source=directory/"quad-geometry.svp"
    source.write_text(text)
    binary=directory/"quad-geometry.bin"
    result=subprocess.run([str(ROOT/".cache/tooling/ssp16asm/release/ssp16asm"),str(source),str(binary)],
                          cwd=ROOT,check=True,capture_output=True,text=True)
    assert "Application error" not in result.stdout,result.stdout
    blobs["quad_geometry"]=binary.read_bytes()
    assert len(blobs["quad_geometry"])<=0x16000
    layout["quad_geometry"]={k:int(v,16) for k,v in re.findall(r"(?m)^(\w+) -> ([0-9A-Fa-f]+)$",result.stdout)}
    import json

    (directory / "iram-layout.json").write_text(json.dumps(layout, indent=2) + "\n")
    return blobs
