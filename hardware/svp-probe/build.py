"""Build PM2/PM3 comparison cartridges using the project's smoke ROM header."""
import argparse
import os
from pathlib import Path
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from build_resources import apply


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--smoke-rom', type=Path, required=True)
    parser.add_argument('--assembler', type=Path, required=True)
    args = parser.parse_args()
    apply()
    prefix = os.environ.get('M68K_PREFIX', str(ROOT / 'third_party/m68k-elf-7.1.0-Linux-x86_64/bin/m68k-elf-'))
    out = ROOT / 'build/svp-port-probe'
    out.mkdir(parents=True, exist_ok=True)
    template = args.smoke_rom.read_bytes()
    if len(template) != 0x200000 or template[0x120:0x150].rstrip() != b'STUNTS SVP DIAGNOSTIC':
        parser.error('build the project smoke diagnostic and supply its ROM')
    svp = out / 'ports.bin'
    subprocess.run([args.assembler, HERE / 'ports.svp', svp], check=True)
    kernel = svp.read_bytes()[0x800:]
    if not 0 < len(kernel) <= 0x800:
        raise ValueError('unexpected SSP program size')
    for mode in (0x20, 0x60):
        elf = out / f'pm{mode:02x}.elf'
        code = elf.with_suffix('.68k')
        subprocess.run([prefix + 'gcc', '-m68000', '-Os', '-ffreestanding', '-nostdlib',
                        '-Wl,-Ttext=0x1000,-e,_start,--build-id=none', f'-DPORT_MODE={mode}',
                        ROOT / 'src/start.S', HERE / 'ports.c', '-o', elf], check=True)
        subprocess.run([prefix + 'objcopy', '-O', 'binary', elf, code], check=True)
        symbols = subprocess.check_output([prefix + 'nm', elf], text=True)
        entry = next(int(row.split()[0], 16) for row in symbols.splitlines() if row.endswith(' _start'))
        rom = bytearray(len(template))
        rom[:0x200] = template[:0x200]
        for offset in range(4, 0x100, 4):
            struct.pack_into('>I', rom, offset, entry)
        # Exercise stock MiSTer's SVP logic independently of Stunts detection.
        rom[0x183:0x18b] = b'MK-1229 '
        rom[0x800:0x800 + len(kernel)] = kernel
        host = code.read_bytes()
        rom[0x1000:0x1000 + len(host)] = host
        checksum = sum(word for word, in struct.iter_unpack('>H', memoryview(rom)[0x200:]))
        struct.pack_into('>H', rom, 0x18e, checksum & 0xffff)
        elf.with_suffix('.bin').write_bytes(rom)


if __name__ == '__main__':
    main()
