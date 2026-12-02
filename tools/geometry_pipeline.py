"""Conservative fixed-RAM addressing for the geometry SSP overlays.

The assembler's direct-load symbol sizing is unreliable before another LD,
and it lacks the direct ALU spelling. Emit those one-word opcodes explicitly;
direct stores already have correct symbol sizing.
Only a straight-line pointer lifetime ending in an overwrite is rewritten.
Labels, control transfers, calls and unsupported pointer uses are barriers.
"""
import re

ALU = {"sub": 0x2600, "cmp": 0x6600, "add": 0x8600,
       "and": 0xa600, "or": 0xc600, "eor": 0xe600}


def triangles(source):
    """Specialize fixed counts, keeping the original source as the oracle."""
    zero = """    ld r4, 20
    ld x, 0008
face_clear:
    ld a, 0000
    ld (r4+), a
    ld a, x
    subi 01
    ld x, a
    bra z=0, @face_clear
"""
    assert source.count(zero) == 1
    source = source.replace(zero, "    ld r4, 20\n    ld a, 0000\nface_clear:\n" + "    ld (r4+), a\n"*8, 1)
    source = source.replace("    ld B[48], a\n", "", 1)  # Never read.
    source = source.replace("    ld a, 0003\n    ld B[49], a\n", "", 1)
    counter = """    ld r4, 49
    ld a, (r4)
    subi 01
    ld (r4), a
    bra z=0, @face_vertex
"""
    assert source.count(counter) == 1
    source = source.replace(counter, "    ld a, r5\n    cmpi 46\n    bra z=0, @face_vertex\n", 1)
    start = source.index("    ld x, 0006\ncopy_polygon:\n")
    end = source.index("    ld a, 0003\n", start)
    source = source[:start] + "copy_polygon:\n" + "    ld a, (r4+)\n    ld (r0+), a\n"*6 + source[end:]
    start = source.index("emit_polygon:\n")
    end = source.index("emit_record:\n", start)
    source = source[:start] + """    # The clipped triangle/quad protocol is bounded at eight vertices.
    # Each XY-coordinate copy is two instruction words. Enter the suffix
    # matching the exact 2*n coordinate count; preserve every output word.
    ld a, @emit_record
    sub a, x
    sub a, x
    ld pc, a
emit_polygon:
""" + "    ld a, (r0+)\n    ld ext3, a\n"*16 + source[end:]
    return source


def vertices(source):
    """Retain screen coordinates and clip bits in registers after projection."""
    start = source.index("    ld ext7, 0000\n    ld a, 0000\n    ld B[35], a\n")
    end = source.index("vertex_near:\n", start)
    source = source[:start] + """    ld y, a
    ld ext7, 0000
    ld r6, 00
    ld r4, 33
    ld a, (r4)
    ld x, a
    cmpi a, 0000
    bra n=0, @clip_not_left
    ld r6, 01
clip_not_left:
    ld a, x
    cmpi a, 0101
    bra n=1, @clip_not_right
    ld r6, 02
clip_not_right:
    ld a, y
    cmpi a, 0000
    bra n=0, @clip_not_top
    ld a, r6
    ori 04
    ld r6, a
clip_not_top:
    ld a, y
    cmpi a, 00a1
    bra n=1, @clip_not_bottom
    ld a, r6
    ori 08
    ld r6, a
clip_not_bottom:
    ld a, r6
    ld B[35], a
    ld ext2, a
    bra always, @vertexdone
""" + source[end:]
    start = source.index("    ld r4, 10\n    ld x, 0011\nconfig:\n")
    end = source.index("    ld r4, 11\n", start)
    source = (source[:start] + "    ld r4, 10\n    ld x, 0004\nconfig:\n"
              + "    ld a, ext1\n    ld (r4+), a\n"*4
              + "    ld a, x\n    subi 01\n    ld x, a\n    bra z=0, @config\n"
              + "    ld a, ext1\n    ld (r4+), a\n" + source[end:])
    return source


def direct_ram(source):
    def overwrites(instruction):
        match = re.match(r"ld r4, (.*)", instruction)
        return match is not None and "r4" not in match[1]

    lines = source.splitlines(keepends=True)
    output, removed = [], 0
    i = 0
    while i < len(lines):
        match = re.fullmatch(r"\s*ld r4, ([0-9a-f]{2})\s*", lines[i].split("#", 1)[0])
        if not match:
            output.append(lines[i]); i += 1; continue
        address = int(match[1], 16)
        replacements, j = [], i + 1
        while j < len(lines):
            instruction = lines[j].split("#", 1)[0].strip()
            if re.match(r"ld r4, ", instruction):
                break  # The old pointer value is now dead.
            if (":" in instruction or re.match(r"(?:org|bra|call|ret)\b", instruction)
                    or re.match(r"ld (?:pc|stack),", instruction)):
                break
            if "r4" in instruction:
                if instruction == "ld a, (r4)":
                    replacements.append(f"    dw {0x700 | address:04x} # ld a, B[{address:02x}]\n")
                elif instruction == "ld (r4), a":
                    replacements.append(f"    ld B[{address:02x}], a\n")
                elif (op := re.fullmatch(r"(sub|cmp|add|and|or|eor) a, \(r4\)", instruction)):
                    replacements.append(f"    dw {ALU[op[1]] | 0x100 | address:04x} # {op[1]} a, B[{address:02x}]\n")
                else:
                    break
            else:
                replacements.append(lines[j])
            j += 1
        if j < len(lines) and overwrites(lines[j].split("#", 1)[0].strip()):
            output.extend(replacements)
            removed += 1
            i = j
        else:
            output.append(lines[i]); i += 1
    return "".join(output), removed
