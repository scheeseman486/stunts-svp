"""Read the accepted H40 music data without requiring a reference ROM at runtime."""
import hashlib
import json


ACCEPTED_ROM_SHA256 = '7c23896ef4e3e44da839fc8a674b959e80790348f3a3f4079d293308fb16297c'


def from_reference(directory):
    metadata = json.loads((directory / 'build.json').read_text())
    music = (directory / 'stunts-svp-h40-music.bin').read_bytes()
    if hashlib.sha256(music).hexdigest() != metadata['rom_sha256'] or metadata['rom_sha256'] != ACCEPTED_ROM_SHA256:
        raise ValueError('Accepted H40 music reference failed its SHA-256 check')
    image_at = next(i for i in range(0x8000, 0xb600)
                    if music[i:i + 4] == bytes.fromhex('f331ff1f') and
                    music[i + 7936:i + 8192] == bytes([0xa5]) * 256)
    streams = {(entry['song'], entry['region']): music[entry['address']:entry['address'] + entry['bytes']]
               for entry in metadata['streams']}
    return music[image_at + 0x800:image_at + 0x900], music[image_at + 0x900:image_at + 0xa00], streams


def write(directory, registers, ports, streams):
    directory.mkdir(parents=True)
    (directory / 'registers.bin').write_bytes(registers)
    (directory / 'ports.bin').write_bytes(ports)
    hashes = {}
    for (song, region), data in streams.items():
        name = f'{song}-{region}.stream'
        (directory / name).write_bytes(data)
        hashes[name] = hashlib.sha256(data).hexdigest()
    for name in ('registers.bin', 'ports.bin'):
        hashes[name] = hashlib.sha256((directory / name).read_bytes()).hexdigest()
    (directory / 'manifest.json').write_text(json.dumps(hashes, sort_keys=True) + '\n')


def load(artifacts):
    directory = artifacts / 'delivery/h40-accepted-music'
    if not directory.is_dir():
        return from_reference(artifacts / 'delivery/h40-music-test')
    hashes = json.loads((directory / 'manifest.json').read_text())
    files = {name: (directory / name).read_bytes() for name in hashes}
    if any(hashlib.sha256(data).hexdigest() != hashes[name] for name, data in files.items()):
        raise ValueError('Accepted H40 music inputs failed their SHA-256 check')
    streams = {(song, region): files[f'{song}-{region}.stream']
               for song in ('TITL', 'SLCT', 'OVER', 'VICT') for region in ('ntsc', 'pal')}
    return files['registers.bin'], files['ports.bin'], streams
