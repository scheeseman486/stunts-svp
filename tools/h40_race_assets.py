"""Convert the original DOS carrier, race-start caption and crash fire."""
import json
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

import convert_models
from dos_font import decode
from export_cockpits import decode as decode_shape
from inspect_assets import resources
from project_paths import ROOT
from renderer_evolution import declarations as renderer_declarations


def unpack_resource(archive, name):
    with tempfile.TemporaryDirectory() as temporary:
        source = Path(temporary)/name
        target = source.with_suffix('.RES')
        source.write_bytes(archive.read(name))
        subprocess.run([ROOT/'third_party/stunpack/src/stunpack', '-q', source, target],
                       check=True)
        return dict(resources(target.read_bytes()))


def install_caption(directory):
    with zipfile.ZipFile(ROOT/'DOS/STUNTS11.zip') as archive:
        caption = unpack_resource(archive, 'GAME.PRE')['epre'].split(b'\0', 1)[0]
        advances, glyphs = decode(archive.read('FONTDEF.FNT'))

    def patterns(rows, width):
        # Preserve the HUD's offset one-pixel shadow.
        words = []
        for tile in range((width+7)//8):
            for y, row in enumerate(rows):
                shade = rows[y-1] >> 1 if y else 0
                for x in range(tile*8, tile*8+8, 4):
                    word = 0
                    for pixel in range(x, x+4):
                        bit = 1 << (width-1-pixel) if pixel < width else 0
                        word = (word << 4) | (4 if row & bit else 1 if shade & bit else 0)
                    words.append(word)
        return words

    width = sum(advances[code] for code in caption)+1
    rows = [0]*8
    x = 0
    for code in caption:
        for y, bits in enumerate(glyphs[code]):
            for bit in range(min(advances[code], 8)):
                if bits & (0x80 >> bit):
                    rows[y] |= 1 << (width-1-x-bit)
        x += advances[code]
    tiles = patterns(rows, width)
    assert 20 < len(tiles)//16 <= 24

    alphabet = 'ACDEFGKLNOPRSTUWY'
    letters = [word for char in alphabet for word in patterns(glyphs[ord(char)], 8)]
    definitions = [f'/* GAME.PRE, pre: {caption.decode("ascii")} */',
                   f'enum {{ RACE_PRE_WIDTH = {width}, RACE_PRE_TILES = {len(tiles)//16} }};',
                   f'static const char race_alphabet[] = "{alphabet}";']
    for name, words in (('race_start_patterns', tiles), ('race_letter_patterns', letters)):
        definitions.append(f'static const u16 {name}[] = {{')
        for i in range(0, len(words), 16):
            definitions.append('    '+','.join(f'0x{word:04x}' for word in words[i:i+16])+',')
        definitions.append('};')
    (directory/'race_caption_assets.h').write_text('\n'.join(definitions)+'\n')


def install_fire(directory):
    with zipfile.ZipFile(ROOT/'DOS/STUNTS11.zip') as archive:
        shapes = unpack_resource(archive, 'SDGAME2.PVS')
    originals = [decode_shape(shapes[name]) for name in ('ex01', 'ex02', 'ex03')]
    # Map the DOS VGA colours into the existing world palette.
    indices = {255: 0, 0: 1, 4: 6, 7: 3, 8: 2, 12: 5, 14: 14, 15: 4}
    widths = (8, 12, 16, 20, 24, 28, 32, 36, 40, 48, 56, 64, 80)
    lines = ['/* DOS SDGAME2.PVS, ex01 through ex03. */',
             'typedef struct {',
             '    const u16 *patterns;',
             '    const u16 *rows;',
             '    u8 anchor_x, anchor_y, height;',
             '} RaceFireFrame;']
    frames = []
    for width in widths:
        stride = width // 4
        scale = width * 8
        step = 65536 // scale
        start = (step >> 9) << 8
        samples = [(start + x * step) >> 8 for x in range(width)]
        unique = {}
        frame_names = []
        for i, shape in enumerate(originals):
            assert shape['width'] == 32
            height = shape['height'] * scale >> 8
            rows = []
            for y in range(height):
                row = shape['pixels'][(start + y * step) >> 8]
                pixels = [indices[row[x]] for x in samples]
                words = tuple(sum(pixels[x+j] << (12-4*j) for j in range(4))
                              for x in range(0, width, 4))
                rows.append(unique.setdefault(words, len(unique)) * stride)
            name = f'fire_rows_{width}_{i}'
            assert len(unique) <= 256
            lines.append(f'static const u16 {name}[] '
                         '__attribute__((section(".rom_extra_high.fire"))) = {'
                         +','.join(map(str, rows))+'};')
            ax = shape['anchor_x'] * scale >> 8
            ay = shape['anchor_y'] * scale >> 8
            frame_names.append(f'{{fire_pixels_{width},{name},{ax},{ay},{height}}}')
        lines.append(f'static const u16 fire_pixels_{width}[] '
                     '__attribute__((section(".rom_extra_high.fire"))) = {')
        for words in unique:
            assert len(words) == stride
            lines.append('    '+','.join(f'0x{word:04x}' for word in words)+',')
        lines.append('};')
        frames.append('    {'+','.join(frame_names)+'},')
    lines += ['static const u8 fire_widths[] = {'+','.join(map(str, widths))+'};',
              'static const RaceFireFrame race_fire_frames[][3] = {', *frames, '};']

    # Use only the points the production car renderer projects, leaving the
    # orientation-only depth anchors out of the local bounding boxes.
    models = json.loads((directory/'models.json').read_text())['models']
    cases = json.loads((directory/'vehicle-render.json').read_text())['cases']
    lines.append('static const Vec3 fire_car_bounds[][2] = {')
    for expected, case in enumerate(sorted(cases, key=lambda case: case['mesh'])):
        assert case['mesh'] == expected
        mesh = models[f'menu_model_{expected:03d}']
        axes = list(zip(*mesh['vertices'][:case['projected_vertices']]))
        vectors = ['{'+','.join(str(fn(axis)) for axis in axes)+'}' for fn in (min, max)]
        lines.append('    {'+','.join(vectors)+'},')
    lines.append('};')
    (directory/'race_fire_assets.h').write_text('\n'.join(lines)+'\n')


def install(directory):
    install_caption(directory)
    install_fire(directory)
    path=directory/'menu_scene_assets.h'
    source=path.read_text()
    mesh_list=re.search(r'static const Mesh \*const track_meshes\[\] ASSET=\{(.*?)\};',
                        source,re.S)
    first=len(re.findall(r'&mesh_',mesh_list[1]))
    raw=dict(resources((ROOT/'work/assets/GAME2.3SH').read_bytes()))['truk']
    assert raw[2]==4 and first+raw[2]<=256
    convert_models.BUILD=directory
    mapping,_,_=convert_models.material_tables()
    models=[convert_models.convert(raw,paint,mapping) for paint in range(raw[2])]
    assert all(model['vertices']==models[0]['vertices'] for model in models)
    count=len(models[0]['vertices'])
    assert count*3<=0xf800-0xf600
    names=[f'race_truck_{i}' for i in range(len(models))]
    artwork=[]
    for i,(name,model) in enumerate(zip(names,models)):
        model['scene_projection']={'projected_vertices':count}
        lines=renderer_declarations(name,model,convert_models.model_declarations(name,model,wide_quads=True))
        artwork_text='\n'.join(lines)
        if i:
            artwork_text=re.sub(rf'static const Vec3 {name}_vertices\[\] ASSET=\{{.*?\}};\n','',artwork_text,flags=re.S)
            artwork_text=artwork_text.replace(f'{name}_vertices,','race_truck_0_vertices,')
        artwork.append(artwork_text.replace(f'{name}_svp_faces+1,0}};',f'{name}_svp_faces+1,0xf600}};'))
    artwork.append(f'enum {{ RACE_CARRIER_MESH={first} }};')
    source=source[:mesh_list.start()]+'\n'.join(artwork)+'\n'+source[mesh_list.start():]

    def append(table,entries):
        nonlocal source
        source,count=re.subn(rf'({table}\[\] ASSET=\{{.*?)\}};',
                             lambda match:match[1].rstrip(',\n')+',\n'+entries+'\n};',
                             source,count=1,flags=re.S)
        assert count==1

    costs=[]
    for model in models:
        sizes=[f.get('count',len(f['vertices'])) for f in model['faces']]
        costs.append((sum(12 if n==12 else 2 if n==4 else 1 for n in sizes),
                      sum(228 if n==12 else 6 if n<3 else 38 if n==4 else 19 for n in sizes),
                      sum(n not in (3,4) for n in sizes)))
    append('track_meshes',','.join('&mesh_'+name for name in names))
    append('track_radii',','.join('202' for _ in models))
    append('evolution_face_costs',','.join(str(faces) for faces,_,_ in costs))
    append('track_lod_cost',','.join(f'{{{first+i},{words},{fallback}}}'
                                   for i,(_,words,fallback) in enumerate(costs)))
    path.write_text(source)
