"""Exact OR reduction for cached transparent tiles; canonical packing unchanged."""


def source(original):
    text = original.replace(
        "    ld B[04], a\n", "    ld B[04], a\n    ld B[0d], a\n", 1
    )
    old = "    ld r0, 90\n# Exact last-tile cache:"
    assert text.count(old) == 1
    text = text.replace(
        old,
        """    ld r4, 0d
    ld a, (r4)
    cmpi 00
    bra z=1, @previous_general
    ld a, ext4
"""
        + "    or a, ext4\n" * 15
        + """    cmpi 00
    bra z=0, @load_tile
    bra always, @previous_match
previous_general:
    ld r0, 90
# Exact last-tile cache:""",
        1,
    )
    old = "    ld r4, 0a\n    ld a, (r4)\n    ld B[07], a\n"
    assert text.count(old) == 1
    text = text.replace(old, "previous_match:\n" + old, 1)
    old = "    ld B[08], a\n    ld r0, a\n"
    assert text.count(old) == 1
    text = text.replace(
        old,
        """    ld B[08], a
    ld x, a
    ld a, 0000
    ld B[0d], a
    ld a, x
    cmpi 00
    bra z=0, @hash_ready
    ld r0, 90
    ld a, (r0+)
"""
        + "    or a, (r0+)\n" * 15
        + """    cmpi 00
    bra z=0, @hash_ready
    ld a, 0001
    ld B[0d], a
hash_ready:
    ld r4, 08
    ld a, (r4)
    ld r0, a
""",
        1,
    )
    return text


def editor_source(text):
    from project_paths import ROOT
    return text+'\neditor_pack_end:\n    ld a, a\n'+(ROOT/'src/svp/editor_ui.svp').read_text()
