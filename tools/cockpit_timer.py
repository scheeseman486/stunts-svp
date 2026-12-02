"""Read the DOS LED font's character directory and monochrome bitmaps."""
import zipfile
from pathlib import Path

def glyphs(root: Path, alphabet: str = '0123456789: '):
    with zipfile.ZipFile(root/'DOS/STUNTS11.zip') as archive:
        font = archive.read('FONTLED.FNT')
    from dos_font import decode
    advances,rows=decode(font)
    assert all(advances[ord(c)]==6 for c in alphabet)
    return [rows[ord(c)] for c in alphabet]
