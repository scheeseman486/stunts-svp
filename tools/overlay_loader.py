"""Generate the bounded, length-selected copy suffix used by the ROM dispatcher."""

from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[1]
LENGTH_TABLE_WORD = 0xF20
OVERLAYS = ("geometry", "span_renderer", "sort", "matrix")


def dispatcher_source(source=None):
    if source is None:
        source = (ROOT / "src/svp/dispatcher.svp").read_text()
    return (
        source
        + "\norg 0700\ncopy_run:\n"
        + ("    ld a, ((r0))\n    ld ext4, a\n" * 1024)
        + """copy_done:
    bra always, @enter
org 0f20
overlay_lengths:
    dw 0000
    dw 0000
    dw 0000
    dw 0000
    dw 0000
    dw 0000
    dw 0000
    dw 0000
"""
    )


def install_lengths(rom, lengths):
    assert len(lengths) in [4, 5]
    assert all(isinstance(n, int) and 1 <= n <= 1024 for n in lengths), lengths
    struct.pack_into(
        ">" + str(len(lengths)) + "H", rom, LENGTH_TABLE_WORD * 2 + 2, *lengths
    )
