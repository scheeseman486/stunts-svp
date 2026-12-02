"""Fixed-count SSP loop specialization; original ROM source remains the oracle."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def near_source(original, hot_domain=True, unroll=True, compact_area=False):
    # All nine bounded camera coordinates must be checked before any clipping.
    start = original.index("    ld x, 0009\nnear_domain:")
    end = original.index("    ld r0, 80\n", start)
    check = original.split("near_domain:\n", 1)[1].split("    ld a, x\n", 1)[0]
    if hot_domain:
        # A direct tail transfer keeps the original caller's stack frame.
        # Success resumes at the fixed B504 continuation; rejection RETs
        # directly to the original caller with class 2.
        text = (
            original[: original.index("    ld r0, 80\n")]
            + "    bra always, 00e3\nnear_domain_continuation:\n"
            + original[end:]
        )
    else:
        text = original[:start] + "near_domain:\n" + check * 9 + original[end:]
    if not unroll:
        return text
    # Each original triangle has exactly three directed edges. r0 walks the
    # input once; the following endpoint is known at each unrolled edge.
    start = text.index("near_edge:\n")
    end = text.index("    bra z=0, @near_edge\n", start) + len(
        "    bra z=0, @near_edge\n"
    )
    body = text[start:end].split("near_edge:\n", 1)[1]
    wrap_start = body.index("    ld a, r0\n")
    wrap_end = body.index("near_next_vertex:\n") + len("near_next_vertex:\n")
    tail = "    ld r4, ce\n    ld a, (r4)\n    subi 01\n    ld (r4), a\n    bra z=0, @near_edge\n"
    assert body.endswith(tail)
    body = body[: -len(tail)]
    edges = []
    for i, following in enumerate([0x83, 0x86, 0x80]):
        edge = body[:wrap_start] + f"    ld r1, {following:02x}\n" + body[wrap_end:]
        edge = edge.replace("near_no_original", f"near_no_original_{i}")
        edges.append(edge)
    text = text[:start] + "near_edge:\n" + "".join(edges) + text[end:]
    # The canonical near-edge swap always exchanges exactly XYZ.
    start = text.index("    ld x, 0003\nnear_swap:")
    end = text.index("    bra always, @near_denominator\n", start)
    swap = "    ld y, (r4)\n    ld a, (r5)\n    ld (r4+), a\n    ld (r5+), y\n"
    text = text[:start] + "near_swap:\n" + swap * 3 + text[end:]
    if not compact_area:
        return text
    # Projection has already consumed X/Y; discard Z with a pointer read
    # rather than moving the pointer through the accumulator.
    step = "    ld a, r0\n    addi 01\n    ld r0, a\n"
    assert text.count(step) == 1
    text = text.replace(step, "    ld -, (r0+)\n")
    # The near polygon has only 3/4 vertices. Append its first XY at the spare
    # output slot, then the area loop can peek ahead without a wrap test on
    # every edge. r2 still points immediately after the projected polygon.
    area = "near_area:\n"
    text = text.replace(
        area,
        area
        + "    ld r0, 40\n    ld a, (r0+)\n    ld (r2+), a\n    ld a, (r0)\n    ld (r2), a\n",
    )
    wrap = """    ld a, r0
    ld r1, a
    ld r4, ee
    ld a, (r4)
    cmpi 01
    bra z=0, @area_next
    ld r1, 40
area_next:
    ld a, (r1+)
    ld B[c5], a
    ld y, (r1)
"""
    assert text.count(wrap) == 1
    text = text.replace(
        wrap, "area_next:\n    ld a, (r0+)\n    ld B[c5], a\n    ld y, (r0-)\n"
    )
    return text


def domain_source():
    return """org 00e3
near_domain_hot:
    ld r0, 80
    ld x, 0009
domain_word:
    ld a, (r0+)
    cmpi a, e001
    bra n=1, @domain_reject
    cmpi a, 2000
    bra n=0, @domain_reject
    ld a, x
    subi 01
    ld x, a
    bra z=0, @domain_word
    bra always, b504
domain_reject:
    ld a, 0002
    ld B[4a], a
    ret
"""


def intersection_sources(helper):
    code = helper.split("intersection:\n", 1)[1].split("# Signed 32/positive", 1)[0]
    old = """    ld r4, c3
    ld x, (r4)
    ld r4, c5
    ld a, (r4)
    ld B[c3], a
    ld a, x
    ld B[c5], a
    ld r4, c4
    ld x, (r4)
    ld r4, c6
    ld a, (r4)
    ld B[c4], a
    ld a, x
    ld B[c6], a
"""
    new = """    ld r4, c3
    ld r5, c5
    ld x, (r4)
    ld a, (r5)
    ld (r4+), a
    ld (r5+), x
    ld x, (r4)
    ld a, (r5)
    ld (r4), a
    ld (r5), x
"""
    assert code.count(old) == 1
    code = code.replace(old, new).replace("call always, b200", "call always, 0300")
    first, second = code.split("ordered:\n", 1)
    first = first.replace("@ordered", "02c9")
    # Only the canonical fall-through needs this extra branch. The reversed
    # edge already branches to ordered. Both halves fit previously loaded gaps.
    return (
        "org 00c6\nintersection:\n" + first + "    bra always, 02c9\n",
        "org 02c9\nordered:\n" + second,
    )


def smc_source(geometry, divider, sites=(0, 0)):
    """Experimental plane specialization. Only two inactive axis-load words
    are patched, before the first edge of each plane, through PM2's write side.
    PM1/PM2/PM3/PM4 read streams and the caller's output streams are preserved.
    The caller assembles twice to resolve and validate the exact patch sites.
    """
    if "near_domain_hot:" in geometry:
        geometry = geometry.replace(domain_source(), "")
    for old, name, operand in [("c3", "axis_first", "c3"), ("c5", "axis_second", "c5")]:
        sequence = f"    ld r4, c0\n    ld a, (r4)\n    addi {old}\n    ld r4, a\n"
        assert divider.count(sequence) == 1
        divider = divider.replace(sequence, f"{name}:\n    ld r4, {operand}\n")
    sequence = "    ld B[c2], a\n    ld r4, ca\n"
    assert divider.count(sequence) == 1
    divider = divider.replace(
        sequence, "    ld B[c2], a\n    call always, 00e3\n    ld r4, ca\n"
    )
    patch = f"""org 00e3
patch_axes:
    ld r4, c0
    ld a, (r4)
    addi a, 1cc3
    ld ext6, {0x8000 + sites[0]:04x}
    ld ext6, 081c
    ld ext2, -
    ld ext2, a
    addi 02
    ld ext6, {0x8000 + sites[1]:04x}
    ld ext6, 081c
    ld ext2, -
    ld ext2, a
    ret
"""
    return geometry.replace("org 0100\n", patch + "\norg 0100\n") + divider
