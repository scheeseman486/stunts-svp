"""Specialize clipped span addresses and masks without changing coverage."""


def single_masks():
    """Inclusive first/last nibble masks for a span in one packed word."""
    return [(0xffff >> (first*4)) & ((0xffff << ((3-last)*4)) & 0xffff)
            for first in range(4) for last in range(4)]


def source(text):
    # R6 is free between edge initialization and advancement. A span count
    # fits its eight-bit pointer register, avoiding RAM count reloads. Raw
    # span commands enter the same writer and establish the same register.
    assert text.count("    ld B[04], a\n") == 2
    text = text.replace("    ld B[04], a\n", "    ld r6, a\n")
    # Raw packets carry a 16-bit count. Validate it before narrowing to R6;
    # otherwise an invalid count such as 257 would alias a one-word span.
    raw = "    ld a, ext1\n    ld r6, a\n    ld x, ext1\n"
    assert text.count(raw) == 1
    text = text.replace(raw, """    ld a, ext1
    cmpi 01
    bra n=1, @error
    cmpi 41
    bra n=0, @error
    ld r6, a
    ld x, ext1
""", 1)
    old = "write_span:\n    ld ext4, x\n    ld r4, 04\n    ld a, (r4)\n"
    assert text.count(old) == 1
    text = text.replace(old,"write_span:\n    ld ext4, x\n    ld a, r6\n",1)
    start,end=text.index("    # Two row words"),text.index("advance_edges:\n")
    old=text[start:end]
    assert "ld B[51], a" in old and "ld B[05], a" in old
    # Y retains the row paint through address/mask setup and the writer.
    # X first holds the column address, then the first masked word. R5
    # retains the left word index until the count has been computed.
    setup="""    ld r4, 40
    ld a, (r4)
    andi 01
    addi 5b
    ld r4, a
    ld y, (r4)
    ld r4, 53
    ld a, (r4)
    mod always, shr
    mod always, shr
    ld r5, a
    addi a, a100
    ld a, (a)
    ld x, a
    ld r4, 40
    ld a, (r4)
    addi a, a000
    ld a, (a)
    add a, x
    ld r4, 01
    add a, (r4)
    ld ext6, a
    ld ext6, 4418
    ld ext4, -
    ld x, r5
    ld r4, 54
    ld a, (r4)
    subi 01
    ld B[52], a
    mod always, shr
    mod always, shr
    # Clear the fractional accumulator bits before the full-width Z test.
    andi a, 003f
    sub a, x
    addi 01
    ld r6, a
    subi 01
    bra z=0, @span_many
    # One-word spans need a single combined mask and one masked write.
    ld r4, 53
    ld a, (r4)
    andi 03
    mod always, shl
    mod always, shl
    ld x, a
    ld r4, 52
    ld a, (r4)
    andi 03
    add a, x
    addi a, a400
    ld a, (a)
    and a, y
    ld ext4, a
    bra always, @advance_edges
span_many:
    ld r4, 53
    ld a, (r4)
    andi 03
    addi a, a200
    ld a, (a)
    and a, y
    ld x, a
    ld r4, 52
    ld a, (r4)
    andi 03
    addi a, a204
    ld a, (a)
    and a, y
    ld B[05], a
trap_multi:
    call always, @write_span
"""
    return text[:start]+setup+text[end:]
