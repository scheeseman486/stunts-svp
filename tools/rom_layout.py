"""Pack live ELF load sections into the fixed 2 MiB SVP cartridge layout."""
import re
import struct
from edge_slopes import TABLE_END

ROM_BYTES = 0x200000
# Byte offsets in the fixed SSP wheel program between its octagon and wheel_next.
HORIZON_START, HORIZON_END = 0x18400, 0x18c00
RAM_START, RAM_END = 0xff0100, 0xffe000
# Fixed SSP programs and tables occupy the excluded gaps. Never clear those.
BANKS = {
    '.rom_extra_low': (0x2000, 0x10000),
    '.rom_extra_mid': (0x20000, 0x40000),
    '.rom_extra_high': (TABLE_END, 0xa0000),
    '.assets': (0xa0000, 0x100000),
    '.text': (0x100000, ROM_BYTES),
}
EXTRA_SECTIONS = '''
 .rom_extra_low : SUBALIGN(2) { *(.rom_extra_low*) } > ROM_LOW
 .rom_extra_mid : SUBALIGN(2) { *(.rom_extra_mid*) } > ROM_MID
 .rom_extra_high : SUBALIGN(2) {
     *(.rom_extra_high.window_art)
     __window_art_end = .;
     *(.rom_extra_high*)
     . = DEFINED(cockpit_dma_0) ? ABSOLUTE(0x65000) : .;
     *(.cockpit_dma0)
     . = DEFINED(cockpit_dma_1) ? ABSOLUTE(0x80000) : .;
     *(.cockpit_dma1)
 } > ROM_HIGH
 ASSERT(__window_art_end <= 0x60000, "Window artwork must fit a single DMA bank")
 ASSERT(DEFINED(cockpit_dma_0) ? cockpit_dma_0 == 0x65000 : 1, "Unexpected cockpit DMA placement")
 ASSERT(DEFINED(cockpit_dma_1) ? cockpit_dma_1 == 0x80000 : 1, "Unexpected cockpit DMA placement")
'''


def svp_program_word(address, size):
    """Translate a cartridge byte range for a direct SSP program-space read."""
    # SSP words $0000..$03ff select IRAM and $fc00..$ffff select internal ROM.
    if address % 2 or size % 2 or size <= 0 or not 0x800 <= address < address + size <= 0x1f800:
        raise ValueError(f'Outside direct SVP cartridge ROM: {address:#x} + {size:#x} bytes')
    return address // 2


def capacity_only_linker_change(reference, current):
    """Allow exactly the new ROM banks; preserve the frozen linker body/RAM."""
    def canonical(text):
        return re.sub(r'\s+', '', re.sub(r'/\*.*?\*/', '', text, flags=re.S))
    def memory(text):
        block = re.search(r'MEMORY\s*\{([^}]+)\}', text)[1]
        return {name: (attrs, int(a, 16), int(n, 16)) for name, attrs, a, n in re.findall(
            r'(\w+)\s*\(([^)]*)\)\s*:\s*ORIGIN\s*=\s*(0x[\da-f]+),\s*LENGTH\s*=\s*(0x[\da-f]+)', block)}
    expected = memory(reference)
    assert expected == {'ROM': ('rx', 0x100000, 0xe0000), 'RAM': ('rw', RAM_START, 0xdf00), 'ASSET': ('r', 0xa0000, 0x60000)}
    expected.update(ROM=('rx', 0x100000, 0x100000), ROM_LOW=('r', 0x2000, 0xe000),
                    ROM_MID=('r', 0x20000, 0x20000), ROM_HIGH=('r', TABLE_END, 0xa0000-TABLE_END))
    assert memory(current) == expected, 'Unexpected linker region change'
    body = lambda text: canonical(re.sub(r'MEMORY\s*\{[^}]+\}', '', text))
    current_body = body(current).replace(canonical(EXTRA_SECTIONS), '', 1)
    current_body = current_body.replace('*(.rodata*)*(.cockpit_static)', '*(.rodata*)', 1)
    assert current_body == body(reference), 'Unexpected linker body change'
    return True


def sections(elf):
    """Read only allocated file-backed ELF32/m68k sections and their load addresses."""
    if elf[:6] != b'\x7fELF\x01\x02' or struct.unpack_from('>H', elf, 18)[0] != 4:
        raise ValueError('Expected big-endian ELF32 for m68k')
    phoff, shoff = struct.unpack_from('>II', elf, 28)
    phsize, phcount, shsize, shcount, names_index = struct.unpack_from('>5H', elf, 42)
    headers = [struct.unpack_from('>10I', elf, shoff + i * shsize) for i in range(shcount)]
    strings = headers[names_index]
    names = elf[strings[4]:strings[4] + strings[5]]
    loads = [struct.unpack_from('>8I', elf, phoff + i * phsize) for i in range(phcount)]
    result = []
    for h in headers:
        if not h[2] & 2 or not h[5]:
            continue
        name = names[h[0]:names.index(0, h[0])].decode()
        if h[1] == 8:
            if name != '.bss' or not RAM_START <= h[3] <= h[3] + h[5] <= RAM_END:
                raise ValueError('Unexpected RAM section: ' + name)
            continue
        if name not in BANKS and name != '.data':
            raise ValueError('Unexpected allocated section: ' + name)
        if name != '.data' and h[2] & 1:
            raise ValueError('Writable data in a read-only ROM bank: ' + name)
        if name == '.data' and not RAM_START <= h[3] <= h[3] + h[5] <= RAM_END:
            raise ValueError('Initialized RAM exceeds stack reservation')
        addresses = [p[3] + h[3] - p[2] for p in loads if p[0] == 1
                     and p[2] <= h[3] and h[3] + h[5] <= p[2] + p[4]
                     and p[1] + h[3] - p[2] == h[4]]
        if len(addresses) != 1:
            raise ValueError('Ambiguous ELF load address: ' + name)
        address = addresses[0]
        start, end = BANKS['.text' if name == '.data' else name]
        if not start <= address <= address + h[5] <= end:
            raise ValueError('ROM section outside its bank: ' + name)
        payload = elf[h[4]:h[4] + h[5]]
        if len(payload) != h[5]:
            raise ValueError('Truncated ELF section: ' + name)
        result.append(dict(name=name, address=address, size=h[5], data=payload))
    ordered = sorted(result, key=lambda s: s['address'])
    if any(a['address'] + a['size'] > b['address'] for a, b in zip(ordered, ordered[1:])):
        raise ValueError('Overlapping ROM sections')
    return result


def pack(template, elf):
    if len(template) != ROM_BYTES:
        raise ValueError('Cartridge must remain exactly 2 MiB')
    payloads = sections(elf)
    rom = bytearray(template)
    for start, end in BANKS.values():
        rom[start:end] = bytes(end - start)
    for s in payloads:
        rom[s['address']:s['address'] + s['size']] = s['data']
    return rom


def check_renderer_template(template, dispatcher_bytes):
    """Detect future fixed SSP code/table growth into newly assigned banks.

    The low bank intentionally contains the disposable diagnostic's old CPU
    program. Mid/high banks must be empty in the base renderer, unlike a live
    ROM used as a diagnostic variant template, which may already use them.
    """
    if len(template) != ROM_BYTES or not 0x800 <= dispatcher_bytes <= 0x2000:
        raise ValueError('Invalid renderer size or dispatcher overlaps CPU bank')
    for name in ['.rom_extra_mid', '.rom_extra_high']:
        start, end = BANKS[name]
        if any(template[start:end]):
            raise ValueError('Fixed renderer data overlaps ' + name)


def usage(elf):
    payloads = sections(elf)
    return {name: dict(start=start, end_exclusive=end, capacity_bytes=end - start,
                      allocated_bytes=sum(s['size'] for s in payloads if s['name'] == name or (name == '.text' and s['name'] == '.data')))
            for name, (start, end) in BANKS.items()}
