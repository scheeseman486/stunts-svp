#!/usr/bin/env python3
"""Build an original 2 MiB Genesis/SVP diagnostic, without any commercial ROM."""
from pathlib import Path
import hashlib
import json
import os
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / 'build/smoke'

def run(args):
    subprocess.run([str(x) for x in args], cwd=ROOT, check=True)

def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    prefix = os.environ.get('M68K_PREFIX', str(ROOT / 'third_party/m68k-elf-7.1.0-Linux-x86_64/bin/m68k-elf-'))
    asm = ROOT / '.cache/tooling/ssp16asm/release/ssp16asm'
    run([asm, ROOT / 'src/mailbox.svp', BUILD / 'svp.bin'])
    run([prefix + 'gcc', '-m68000', '-Os', '-Wall', '-Wextra', '-Werror',
         '-ffreestanding', '-fno-builtin', '-fomit-frame-pointer', '-nostdlib',
         '-Wl,-Ttext=0x1000,-e,_start,--build-id=none,-Map=' + str(BUILD / 'smoke.map'),
         ROOT / 'src/start.S', ROOT / 'src/smoke.c', '-o', BUILD / 'smoke.elf'])
    run([prefix + 'objcopy', '-O', 'binary', BUILD / 'smoke.elf', BUILD / 'm68k.bin'])
    symbols = subprocess.check_output([prefix + 'nm', str(BUILD / 'smoke.elf')], text=True).splitlines()
    entry = next(int(line.split()[0], 16) for line in symbols if line.split()[-1] == '_start')
    m68k, svp = (BUILD / 'm68k.bin').read_bytes(), (BUILD / 'svp.bin').read_bytes()
    if not (0x800 < len(svp) <= 0x1000 and len(m68k) < 0xf000):
        raise SystemExit('Overlapping or invalid CPU code regions')
    rom = bytearray(0x200000)
    rom[0x800:len(svp)] = svp[0x800:]
    rom[0x1000:0x1000 + len(m68k)] = m68k
    # SSP code must not overlap the 68000 vectors or the standard ROM header.
    struct.pack_into('>II', rom, 0, 0x00fffffc, entry)
    for offset in range(8, 0x100, 4):
        struct.pack_into('>I', rom, offset, entry)
    def field(offset, length, value):
        if len(value.encode('ascii')) > length:
            raise ValueError('ROM header field is too long')
        rom[offset:offset + length] = value.encode('ascii').ljust(length, b' ')
    field(0x100, 16, 'SEGA MEGA DRIVE')
    field(0x110, 16, '(C)STUNTS-SVP 26')
    field(0x120, 48, 'STUNTS SVP DIAGNOSTIC')
    # ares currently chooses the cartridge board from this exact normalized name.
    field(0x150, 48, 'Virtua Racing')
    field(0x180, 14, 'GM 00000000-00')
    field(0x190, 16, 'J')
    struct.pack_into('>IIII', rom, 0x1a0, 0, len(rom) - 1, 0xff0000, 0xffffff)
    # Hardware IROM signature, configuration, reserved word, SSP entry point.
    struct.pack_into('>4H', rom, 0x1c8, 0x5356, 0x1001, 0, 0x0400)
    field(0x1f0, 16, 'JUE')
    checksum = sum(struct.unpack('>' + 'H' * ((len(rom) - 0x200) // 2), rom[0x200:])) & 0xffff
    struct.pack_into('>H', rom, 0x18e, checksum)
    output = BUILD / 'stunts-svp-smoke.bin'
    output.write_bytes(rom)
    info = {'rom': str(output.relative_to(ROOT)), 'bytes': len(rom),
            'sha256': hashlib.sha256(rom).hexdigest(), 'checksum': f'{checksum:04x}',
            'm68k_bytes': len(m68k), 'm68k_entry': entry, 'svp_bytes': len(svp) - 0x800,
            'svp_entry_word': '0400', 'expected_reply': '1235',
            'expected_ram_signature': '53565021',
            'header_note': 'International name is an ares board-selection compatibility field.'}
    (BUILD / 'build.json').write_text(json.dumps(info, indent=2) + '\n')
    print(json.dumps(info, indent=2))

if __name__ == '__main__':
    main()
