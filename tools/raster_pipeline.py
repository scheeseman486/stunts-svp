"""Specialize bounded viewport edge stepping; keep the original source oracle."""
from span_setup import source as span_setup_source


def source(original):
    start = original.index("advance_edges:\n")
    end = original.index("    ld r4, 40\n", start)
    steps = "advance_edges:\n    ld y, 0001\n"
    for pos in [0x43, 0x47]:
        steps += f"""    ld r4, {pos:02x}
    ld a, (r4+)
    ld ext7, (r4+)
    mod always, shl
    add a, (r4+)
    ld x, (r4)
    add a, p
    mod always, shr
    ld r4, {pos:02x}
    ld (r4+), a
    ld (r4), ext7
"""
    # Word comparisons elsewhere assume a zero accumulator low half.
    steps += "    ld ext7, 0000\n"
    text = original[:start] + steps + original[end:]
    text = text.replace(
        "    call always, @init_pattern\ntrap_row:",
        """    call always, @init_pattern
    ld r6, 46
    call always, @step_prepare
    ld r6, 4a
    call always, @step_prepare
trap_row:""",
        1,
    )
    old = "    ld (r6), a\n    ret\n\nline:"
    assert text.count(old) == 1
    text = text.replace(
        old,
        """    ld (r6), a
    call always, @step_prepare
    ret

# r6 points at the fractional delta (46/4A). Replace the integer delta
# immediately before it with the doubled, corrected delta. The hot loop
# can then stream coordinate, fraction, integer delta and fractional delta
# through one pointer. Each edge initialization supplies fresh original deltas.
# Precompute the doubled
# integer delta, corrected for the signed 16x16 product's fractional operand.
# Viewport-clipped edges and their next rows stay within -16384..16383,
# so doubling cannot discard a significant sign bit. Arithmetic SHR restores
# the original 16.16 coordinate, including every fractional carry.
step_prepare:
    ld ext7, 0000
    ld a, r6
    subi 01
    ld r5, a
    ld a, r6
    subi 01
    ld r4, a
    ld a, (r4+)
    mod always, shl
    ld (r5), a
    ld a, (r4)
    cmpi 00
    bra n=0, @step_ready
    ld a, (r5)
    addi 02
    ld (r5), a
step_ready:
    ret

line:""",
        1,
    )
    # Convex polygon edges change only at vertex scanlines. Run each interval
    # as a trapezoid instead of checking both edge endpoints on every row.
    # B[41] counts the current interval; B[74] retains the polygon's bottom.
    old = """    bra z=1, @next
    ld r4, 79
    ld a, (r4)
    cmpi 00
    bra z=1, @trap_row
    bra always, @polygon_edges
"""
    assert text.count(old) == 1
    text = text.replace(old, """    bra z=1, @segment_done
    bra always, @trap_row
segment_done:
    ld r4, 79
    ld a, (r4)
    cmpi 00
    bra z=1, @next
    ld r4, 40
    ld a, (r4)
    ld r4, 74
    cmp a, (r4)
    bra z=1, @next
    bra always, @polygon_edges
""", 1)
    start = text.index("    ld B[78], a\n    bra always, @trap_row\npolygon_edges:")
    end = text.index("edge_init:\n", start)
    section = text[start:end].replace("@trap_row", "@polygon_segment")
    section += """polygon_segment:
    ld r4, 77
    ld a, (r4)
    ld r4, 78
    cmp a, (r4)
    bra n=1, @segment_min
    ld a, (r4)
segment_min:
    ld r4, 40
    sub a, (r4)
    ld B[41], a
    bra always, @trap_row
"""
    text = text[:start] + section + text[end:]
    return scenery_rows(span_setup_source(text))


def scenery_rows(text):
    """Keep polygon setup and checker-phase selection out of each span."""
    # Both paint words sit in an aligned two-word circular buffer. R2 walks
    # it with RPL=1 during an interval, consuming exactly one paint per row,
    # including zero-width rows. Ordinary pointer streams use +! there.
    # R2 addresses RAM0; wheel scratch occupies only RAM0[00..2F].
    text = text.replace("ld B[5c], a", "ld A[5d], a")
    text = text.replace("ld B[5b], a", "ld A[5c], a")
    text = text.replace("    addi 5b\n", "    addi 5c\n")
    paint = """    ld r4, 40
    ld a, (r4)
    andi 01
    addi 5c
    ld r4, a
    ld y, (r4)
"""
    assert text.count(paint) == 1
    text = text.replace(paint, "", 1)
    line_paint = "    addi 5c\n    ld r4, a\n    ld a, (r4)\n    and a, y\n"
    assert text.count(line_paint) == 1
    text = text.replace(line_paint, "    addi 5c\n    ld r0, a\n    ld a, (r0)\n    and a, y\n", 1)
    text = text.replace("trap_row:\n", "trap_row:\n    ld y, (r2+)\n", 1)
    start = "    ld r6, 4a\n    call always, @step_prepare\ntrap_row:\n"
    assert text.count(start) == 1
    text = text.replace(start, """    ld r6, 4a
    call always, @step_prepare
    ld r4, 40
    ld a, (r4)
    andi 01
    addi 5c
    ld r2, a
    ld st, 0021
trap_row:
""", 1)
    start = text.index("advance_edges:\n")
    end = text.index("segment_done:\n", start)
    text = text[:start] + text[start:end].replace("(r4+)", "(r4+!)") + text[end:]
    text = text.replace("segment_done:\n", "segment_done:\n    ld st, 0020\n", 1)
    top = "    ld B[40], a\n    ld x, a\n"
    assert text.count(top) == 1
    text = text.replace(top, top + "    andi 01\n    addi 5c\n    ld r2, a\n", 1)
    segment = "    ld B[41], a\n    bra always, @trap_row\nedge_init:\n"
    assert text.count(segment) == 1
    text = text.replace(segment, "    ld B[41], a\n    ld st, 0021\n    bra always, @trap_row\nedge_init:\n", 1)
    # Keep the current Y while comparing both extrema, and skip the next X
    # with one pointer load rather than reloading Y and incrementing by hand.
    text = text.replace("find_top:\n    ld a, (r5+)\n", "find_top:\n    ld a, (r5+)\n    ld y, a\n", 1)
    start, end = text.index("not_top:\n"), text.index("    ld r4, 74\n", text.index("not_top:\n"))
    text = text[:start] + "not_top:\n    ld a, y\n" + text[end:]
    skip = "not_bottom:\n    ld a, r5\n    addi 01\n    ld r5, a\n"
    assert text.count(skip) == 1
    text = text.replace(skip, "not_bottom:\n    ld -, (r5+)\n", 1)
    # Order the two integer endpoints and reject empty rows with the same
    # comparison. The common direction falls straight into span setup.
    start = text.index("trap_row:\n")
    end = text.index("    bra z=1, @advance_edges\n", start) + len("    bra z=1, @advance_edges\n")
    text = text[:start] + """trap_row:
    ld y, (r2+)
    ld r4, 43
    ld a, (r4)
    ld x, a
    ld r4, 47
    ld a, (r4)
    cmp a, x
    bra n=1, @row_reversed
    bra z=1, @advance_edges
    ld B[54], a
    ld a, x
    ld B[53], a
row_ordered:
""" + text[end:]
    marker = "step_ready:\n    ret\n"
    assert text.count(marker) == 1
    text = text.replace(marker, marker + """row_reversed:
    ld B[53], a
    ld a, x
    ld B[54], a
    bra always, @row_ordered
""", 1)
    return text
