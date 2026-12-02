"""Select a cartridge region and boot map in the verified, linked ROM."""
import hashlib
import struct

from portrait_codec import decode, encode


REGION_CODES = {'ntsc-u': b'U', 'pal': b'E', 'ntsc-j': b'J'}
REGIONS = ('auto', *REGION_CODES)
MAP_BYTES = 4096


def regional_rom(rom, report, region):
    code = REGION_CODES[region]
    asset, = (entry for entry in report['assets'] if entry['name'] == 'intro_boot')
    boot, = (entry for entry in report['intro'] if entry['name'] == 'boot')
    start = asset['address']
    original = rom[start:start + asset['bytes']]
    if hashlib.sha256(original).hexdigest() != asset['sha256']:
        raise ValueError('Linked boot artwork failed its SHA-256 check')

    raw = decode(original, boot['decoded_words'])
    maps_start = 2 * 65 + 32 * struct.unpack_from('>H', raw)[0]
    if len(raw) != maps_start + 3 * MAP_BYTES:
        raise ValueError('Unexpected linked boot map layout')
    first, second, alternate = (raw[i:i + MAP_BYTES]
                                for i in range(maps_start, len(raw), MAP_BYTES))
    selected = first if region == 'ntsc-u' else alternate
    # The picture loader selects a map using the hardware video standard.
    # Both slots carry the requested logo so emulator region overrides work too.
    expected = raw[:maps_start] + selected + second + selected
    packed = encode(expected)
    end = start + asset['allocated_bytes']
    if len(packed) > end - start or decode(packed, boot['decoded_words']) != expected:
        raise ValueError('Regional boot artwork does not fit the linked ROM')

    result = bytearray(rom)
    result[start:end] = packed.ljust(end - start, b'\0')
    result[0x1f0:0x200] = code.ljust(16, b' ')
    checksum = sum(value for value, in struct.iter_unpack('>H', memoryview(result)[0x200:]))
    struct.pack_into('>H', result, 0x18e, checksum & 0xffff)
    return bytes(result)
