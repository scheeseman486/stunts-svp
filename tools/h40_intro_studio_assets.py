"""Link the native meshes and a headless sample of the DOS intro motion."""
import hashlib
import os
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path

import convert_models as converter
from build_resources import command
from inspect_assets import resources
from near_view import NEAR
from project_paths import NATIVE_DEBUG, ROOT
from renderer_evolution import source_quads

SOURCE = ROOT / 'third_party/restunts-bb11/src/restunts/c'
ARCHIVE = ROOT / 'DOS/STUNTS11.zip'
RATE, TICKS = 20, 460
CAR_TICK, LOGO_TICK = 120, 221


def compile_trace(executable):
    # The normal simulation toolchain builds the pinned headless objects.
    subprocess.run(command(['cmake', '--build', NATIVE_DEBUG, '--target', 'repldump', '-j1']),
                   check=True)
    objects = sorted((NATIVE_DEBUG/'CMakeFiles/repldump.dir').rglob('*.o'))
    objects = [p for p in objects if p.name != 'repldump.c.o']
    assert objects
    subprocess.run(command(['cc', '-DRESTUNTS_HEADLESS', '-I'+str(SOURCE),
                            '-ffunction-sections', '-fdata-sections', '-fsigned-char', '-Wno-pointer-sign',
                            '-Wl,--gc-sections', ROOT/'tools/intro_studio_trace.c',
                            *objects, '-lSDL3', '-lm', '-o', executable]), check=True)


def extract_trace(archive):
    from project_paths import TOOLING
    with tempfile.TemporaryDirectory(prefix='stunts-intro-trace-') as directory:
        output = Path(directory)
        name = 'intro-studio-trace.exe' if os.name == 'nt' else 'intro-studio-trace'
        executable = TOOLING / 'rom-builder' / name
        if not executable.is_file():
            if os.name == 'nt':
                raise FileNotFoundError(f'Missing bundled intro trace tool: {executable}')
            executable = output/'intro-studio-trace'
            compile_trace(executable)
        (output/'CARCOUN.RES').write_bytes(archive.read('CARCOUN.RES'))
        trace = subprocess.check_output([executable, '--data-dir', output], text=True)
    stars, poses = [], []
    for line in trace.splitlines():
        kind, *fields = line.split()
        assert kind in ('star','view') and len(fields)==(3 if kind=='star' else 11)
        (stars if kind=='star' else poses).append(tuple(map(int, fields)))
    assert len(stars)==100 and len(poses)==TICKS
    return stars, poses


def motion(poses):
    # Each tick has nine signed words. The hidden car follows the camera in
    # the first phase, so its pose is needed only when it becomes visible.
    packed = bytearray()
    previous = [0]*9
    for i, pose in enumerate(poses):
        assert pose[9:] == (int(i>=CAR_TICK), int(i>=LOGO_TICK))
        count = 4 if i < CAR_TICK else 9
        fields = list(pose[:count])
        for index in (3,4,8):
            if index<count:
                fields[index] = (fields[index]+512)%1024-512
        for j, value in enumerate(fields):
            delta = value - previous[j]
            if -127 <= delta <= 127:
                packed.append(delta & 255)
            else:
                packed.extend(b'\x80'+struct.pack('>h',value))
            previous[j] = value
    return bytes(packed)


def install(put, output, mapping):
    header = [f'#define STUDIO_{name} {value}' for name,value in
              [('RATE',RATE),('TICKS',TICKS),('CAR_TICK',CAR_TICK),
               ('LOGO_TICK',LOGO_TICK),('NEAR_Z',NEAR)]]
    records = {}

    def blob(name, data, ctype):
        address = put('intro_studio_'+name, data)
        records[name] = dict(bytes=len(data), address=address,
                             sha256=hashlib.sha256(data).hexdigest())
        return f'((const {ctype}*){address:#x}UL)'

    with zipfile.ZipFile(ARCHIVE) as archive:
        stars, poses = extract_trace(archive)
        packed = output/'TITLE.P3S'
        unpacked = output/'TITLE.3SH'
        packed.write_bytes(archive.read(packed.name))
        subprocess.run(command([ROOT/'third_party/stunpack/src/stunpack','-q',packed,unpacked]),
                       check=True)
    shapes = dict(resources(unpacked.read_bytes()))
    for name in ('log2','logo'):
        source = shapes[name]
        model = converter.convert(source, 0, mapping)
        quads = source_quads(model)
        vertices = blob(name+'_vertices', b''.join(struct.pack('>hhh',*v)
                        for v in model['vertices']), 'Vec3')
        fallback, native = bytearray(), bytearray()
        for f in model['faces']:
            v = f['vertices'] + [0]*(6-len(f['vertices']))
            count = len(f['vertices'])
            assert 2 <= count <= 4 and v[3]<256
            fallback.extend(struct.pack('>6H4B3H', *v, count, f['flags'], f['color'],
                                       f['material'], f['depth_vertex'], f['queue_tag'], 0))
            native.extend(struct.pack('>8H', count, f['flags']|(v[3]<<8),
                          converter.pattern_word(f['color'],f['flags']),
                          *(index*6 for index in v[:3]), f['depth_vertex']*6, f['queue_tag']))
        faces = blob(name+'_faces', fallback, 'Face')
        descriptors = blob(name+'_native', native, 'u16')
        header.append(f'static const Mesh studio_{name}={{'
                      f'{vertices},{faces},{len(model["vertices"])},{len(model["faces"])},'
                      f'{descriptors},0}};')
        records[name] = dict(source_sha256=hashlib.sha256(source).hexdigest(),
                             vertices=len(model['vertices']), faces=len(model['faces']),
                             quads=quads)
    star_data = b''.join(struct.pack('>hhh',*v) for v in stars)
    header.append('#define studio_stars '+blob('stars',star_data,'Vec3'))
    header.append('#define studio_motion '+blob('motion',motion(poses),'u8'))
    # Original stars cycle the first 15 DOS inks. Fit them to the same bank
    # already used by the logo and Countach.
    raw_palette = (output/'SDMAIN.VSH').read_bytes()
    dos = dict(resources(raw_palette))['!pal'][19:64]
    inks = [min(range(16),key=lambda j:sum(
                (converter.PALETTE[j][c]*63-dos[i+c]*255)**2 for c in range(3)))
            for i in range(0,len(dos),3)]
    assert len(inks)==15
    header.append('static const u8 studio_star_inks[]={'+','.join(map(str,inks))+'};')
    (output/'h40_intro_studio_assets.h').write_text('\n'.join(header)+'\n')
    records.update(ticks=len(poses),rate=RATE,swap_tick=LOGO_TICK,car_visible_tick=CAR_TICK,
                   countach='Existing race car0 mesh, DOS red paint 1',star_inks=inks,
                   source='TITLE.P3S, CARCOUN.RES and recovered intro_render.c')
    return records
