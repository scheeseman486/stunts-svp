#!/usr/bin/env python3
"""Import the supplied DOS intro into the existing H40 asset formats."""
import ctypes
import hashlib
import itertools
import json
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

import convert_models
from build_resources import command
from capture_policy import require_source
from dos_font import decode as font_decode
from export_cockpits import decode as bitmap_decode, place
from inspect_assets import resources
from main_menu_study import emit_rgb, solve_tile, train
from menu_workshop_assets import FORMAT, compile_project, composite
from portrait_codec import decode, encode, pack
from project_paths import ROOT, ARTIFACTS, GENERATED
from renderer_evolution import source_quads
from track_preview_workshop import Patterns, text

OUT = ARTIFACTS / 'delivery/main-menu/intro'
GEN = GENERATED / 'intro-workshop'


def write_json(path, value):
    path.write_text(json.dumps(value, separators=(',', ':')) + '\n')


def unpack(directory, name, data):
    source, target = directory / name, directory / (name + '.raw')
    source.write_bytes(data)
    subprocess.run(command([ROOT/'third_party/stunpack/src/stunpack', '-q', '-f', 'dsi',
                            source, target]), check=True)
    return dict(resources(target.read_bytes()))


def raster_bitmap(raw):
    shape = bitmap_decode(raw)
    frame = np.zeros((200, 320), np.uint8)
    place(frame, shape['pixels'], shape['x'], shape['y'])
    return frame


def planar(raw):
    stride, height, _, _, x, y = struct.unpack_from('<HHhhhh', raw)
    flags = raw[12:16]
    pixels = np.full((height,stride*8), flags[1]>>4, np.uint8)
    size = stride*height
    for i, flag in enumerate(flags):
        if not flag & 15:
            break
        bitmap = np.frombuffer(raw[16+i*size:16+(i+1)*size], np.uint8)
        columns = not (flags[3]&240) and (flags[2]>>4)&(1<<i)
        bitmap = bitmap.reshape(stride,height).T if columns else bitmap.reshape(height,stride)
        pixels |= np.unpackbits(bitmap, axis=1)*(flag&15)
    return pixels, x, y


def credits_frames(shapes, words, font):
    base = np.zeros((200,320), np.uint8)
    lines = [
        ('ecre',120,0,11,3), ('gds0',60,12,15,8), ('gds1',104,20,15,8),
        ('edes',20,32,12,4), ('gdon',20,44,15,8), ('gkev',20,52,15,8),
        ('gbra',20,60,15,8), ('grob',20,68,15,8), ('gsta',20,76,15,8),
        ('emus',20,92,13,5), ('gmsy',20,104,15,8), ('gkri',20,112,15,8),
        ('gbri',20,120,15,8), ('epro',172,32,9,1), ('gkev',172,44,15,8),
        ('eopr',172,56,9,1), ('gbra',172,64,15,8), ('gric',172,72,15,8),
        ('eart',172,84,10,2), ('gmsm',172,96,15,8), ('gdav',172,104,15,8),
        ('gnic',172,112,15,8), ('gkev',172,120,15,8),
    ]
    for key,x,y,ink,shadow in lines:
        label=words[key].split(b'\0',1)[0].decode('cp437')
        text(base,font,label,x+1,y+1,shadow)
        text(base,font,label,x,y,ink)
    background,bx,by=planar(shapes['arow'])
    frames={'text':base}
    for key in ['arrw', *(f'arw{i}' for i in range(1,9)), 'type']:
        frame=base.copy()
        art,x,y=planar(shapes[key])
        if key=='type':
            frame[by:]=0
            place(frame,background,bx,by)
        place(frame,art,x,y)
        frames[key]=frame
    return frames


def credits_slide_plan(arrow, arrow_x, static_names):
    # The menu plane is 64 cells wide. At the largest offset, the arrow
    # tail crosses its right edge and would reappear on the left.
    plane_width = static_names.shape[2]*8
    start_x, speed = 330, 2
    offset = start_x-arrow_x
    ys, xs = np.where(arrow.any(axis=2))
    left_columns = max(0, (int(xs.max())+offset-plane_width+8)//8)
    first_row, last_row = int(ys.min())//8, int(ys.max())//8+1
    assert not static_names[0,first_row:last_row,:left_columns].any()
    assert left_columns*8 <= int(xs.min())

    # Prove the wrap guard gives the clipped viewport at every DOS tick.
    plane = np.pad(arrow, ((0,0),(0,plane_width-arrow.shape[1]),(0,0)))
    for shift in range(0,offset+1,speed):
        shown = np.roll(plane,shift,axis=1)[:,:320]
        shown[first_row*8:last_row*8,:left_columns*8] = 0
        clipped = np.zeros_like(arrow)
        clipped[:,shift:] = arrow[:,:320-shift]
        assert np.array_equal(shown,clipped)

    return dict(frame='arrw', start_x=start_x, target_x=arrow_x, pixels_per_tick=speed,
                scroll_plane='B', split_line=first_row*8, initial_scroll=offset,
                wrap_matte=dict(plane='A', tile_rect=[first_row,0,last_row-first_row,left_columns],
                                palette=3, colour=15, clear_at_stop=True))


def pack_credits_animation(project, maps, names, arrow_x):
    # Keep the settled arrow and its poses on Plane B. Its tile rectangle
    # overlaps the last text row, but that row's text lives on Plane A.
    still = composite(project)[0]
    originals = [composite(dict(project, maps=m))[0] for m in maps]
    visible = np.any(np.asarray(originals) != still, axis=-1)
    ys, xs = np.where(visible.any(axis=0))
    row, col = int(ys.min()//8), int(xs.min()//8)
    rows, cols = int(ys.max()//8+1-row), int(xs.max()//8+1-col)
    y0, x0 = row*8, col*8
    layers = np.where(visible[..., None], originals, 0)
    colours = np.unique(layers.reshape(-1, 3), axis=0)
    palette_rgb3 = np.rint(colours.astype(float) * 7/255).astype(int)
    assert len(colours) <= 16 and not colours[0].any()
    assert np.array_equal(np.rint(palette_rgb3 * 255/7).astype(np.uint8), colours)
    for band in project['palette_bands']:
        assert not any(any(colour) for colour in band[48:])
        band[48:48+len(colours)] = palette_rgb3.tolist()

    static_names = np.asarray(project['maps']).reshape(2,32,64)
    assert not static_names[1,row:row+rows,col:col+cols].any()
    text_patterns = max(int((static_names & 2047).max())+1,4)
    project['patterns'] = project['patterns'][:text_patterns]

    atlas = Patterns()
    rectangles = []
    for overlay, original in zip(layers, originals):
        area = overlay[y0:y0+rows*8,x0:x0+cols*8]
        slots = np.zeros(area.shape[:2], np.uint8)
        for i, colour in enumerate(colours[1:],1):
            slots[np.all(area==colour, axis=2)] = i
        rect = np.zeros((rows,cols), np.uint16)
        atlas.image(slots, rect, 3)
        rect[(rect & 2047)==0] = 0
        rectangles.append(rect.ravel().astype(int).tolist())

        # Qualify the packed tile names through the regular workshop compositor.
        rendered_names = static_names.copy()
        reloc = np.where(rect, rect+text_patterns-1, 0)
        rendered_names[1,row:row+rows,col:col+cols] = reloc
        combined = project['patterns'] + [pattern.hex() for pattern in atlas.items[1:]]
        assert np.array_equal(composite(dict(project,patterns=combined,
                                             maps=rendered_names.reshape(2,-1).tolist()))[0], original)

    # Pattern zero is the shared blank. Nonzero name indices are relative
    # to the atlas, with the bank and flip bits already baked in.
    tile_data = b''.join(atlas.items[1:])
    header = [len(atlas.items)-1, row, col, rows, cols, len(rectangles)]
    raw = pack(header) + tile_data + pack([word for rect in rectangles for word in rect])
    encoded = encode(raw)
    assert decode(encoded,len(raw)//2) == raw
    (GEN/'credits-animation.word-codec').write_bytes(encoded)
    slide = credits_slide_plan(layers[0],arrow_x,static_names)
    write_json(OUT/'credits-animation.json',dict(
        format='stunts-credits-tiles-v1', plane='B', bank=3, rect=[row,col,rows,cols],
        palette=palette_rgb3.tolist(), frames=names, maps=rectangles,
        slide=slide,
        animation_ticks=5, decoded_words=len(raw)//2, packed_bytes=len(encoded),
        pattern_count=len(atlas.items)-1, patterns=[p.hex() for p in atlas.items[1:]]))

    # Sample the 100 Hz DOS slide every two ticks for the host preview.
    # The runtime payload stores the slide as motion, not repeated frames.
    preview = [Image.fromarray(still)]
    durations = [1500]
    arrow = layers[0]
    for shift in range(slide['initial_scroll'],0,-2*slide['pixels_per_tick']):
        if shift>=320:
            continue
        frame=still.copy()
        region=frame[:,shift:]
        motion=arrow[:,:320-shift]
        opaque=np.any(motion,axis=2)
        region[opaque]=motion[opaque]
        preview.append(Image.fromarray(frame))
        durations.append(20)
    preview.extend(Image.fromarray(frame) for frame in originals)
    durations.extend([20]+[50]*(len(names)-2)+[1400])
    preview[0].save(OUT/'credits-motion.png',save_all=True,append_images=preview[1:],
                    duration=durations,loop=0)
    return dict(animation_payload_bytes=len(encoded), animation_patterns=len(atlas.items)-1,
                animation_rect_tiles=[cols,rows], animation_states=len(rectangles),
                static_text_patterns=text_patterns-1, animation_palette_colors=len(colours)-1)


def tile_frames(frames, pal6, variant, arrow_x=None):
    names=list(frames)
    rgb=np.array([np.pad(pal6[image], ((12,12),(0,0),(0,0))) for image in frames.values()])
    rgb=np.rint(rgb * (255/63)).astype(np.uint8)
    colours,inverse,weights=np.unique(rgb.reshape(-1,3),axis=0,
                                     return_inverse=True,return_counts=True)
    indices=inverse.reshape(len(rgb),224,320)
    palette,*_=train(colours.astype(float),weights,np.zeros((13,3)),False,False,
                     count=45,use_common=False)
    cost=((colours[:,None,None,:]-emit_rgb(palette)[None,:,:,:])**2).sum(-1)
    pairs=list(itertools.combinations(range(3),2))
    patterns=Patterns()
    maps=[]
    for frame in indices:
        grid=np.zeros((2,32,64),np.uint16)
        for y in range(0,224,8):
            for x in range(0,320,8):
                patch=frame[y:y+8,x:x+8]
                if not colours[patch].any():
                    continue
                choice=solve_tile(cost,patch,pairs,False,False)
                for p,bank in enumerate(choice['pair']):
                    slots=choice['indices']
                    pixels=np.where(slots>>4==bank,slots&15,0)
                    if pixels.any():
                        patterns.image(pixels,grid[p],bank,x,y)
        maps.append(grid.reshape(2,-1).astype(int).tolist())
    while len(patterns.items)<4:
        patterns.items.append(bytes(32))
    project=dict(format=FORMAT,menu_id='intro',variant=variant,width=320,height=224,
                 map_width=64,map_height=32,vscroll=0,shadow_highlight=False,
                 corner_name=0,cursor_name=0,selection=0,operator_mask='0'*71680,
                 maps=maps[0],patterns=[p.hex() for p in patterns.items],
                 palette_bands=[palette.tolist() for _ in range(16)])
    motion = pack_credits_animation(project, maps[1:], names[1:], arrow_x) if arrow_x is not None else {}
    report,_=compile_project(project)
    assert report['valid'],report['errors']
    expected=composite(project)[0]
    Image.fromarray(rgb[0]).save(OUT/(variant+'-dos.png'))
    Image.fromarray(expected).save(OUT/(variant+'.png'))
    write_json(OUT/(variant+'.project.json'),project)
    return dict(smallest_payload_bytes=report['smallest_payload_bytes'],**motion)


def boot_splashes():
    sources = {
        'boot-pal-j': ('pal_and_ntsc_j_bootsplash.png', ['pal','ntsc-j']),
        'boot-ntsc-u': ('ntsc_u_bootsplash.png', ['ntsc-u']),
    }
    pixels = {}
    for variant, (filename, _) in sources.items():
        with Image.open(ROOT/filename) as image:
            rgba = np.asarray(image.convert('RGBA'))
        assert rgba.shape == (224,320,4) and np.all(rgba[:,:,3]==255), filename
        pixels[variant] = rgba[:,:,:3]

    colours = np.unique(np.concatenate([rgb.reshape(-1,3) for rgb in pixels.values()]), axis=0)
    assert len(colours) <= 16 and not colours[0].any()
    palette = np.rint(colours * (7/255)).astype(int)
    assert len(np.unique(palette,axis=0)) == len(colours)
    atlas = Patterns()
    maps = {}
    for variant, rgb in pixels.items():
        slots = np.empty(rgb.shape[:2], np.uint8)
        for index, colour in enumerate(colours):
            slots[np.all(rgb==colour, axis=2)] = index
        names = np.zeros((32,64), np.uint16)
        atlas.image(slots,names,0)
        maps[variant] = names.ravel().astype(int).tolist()

    patterns = [pattern.hex() for pattern in atlas.items]
    report = {}
    for variant, (filename, targets) in sources.items():
        rgb = pixels[variant]
        project = dict(format=FORMAT, menu_id='intro', variant=variant, width=320, height=224,
                       map_width=64, map_height=32, vscroll=0, shadow_highlight=False,
                       corner_name=0, cursor_name=0, selection=0, operator_mask='0'*71680,
                       maps=[maps[variant],[0]*2048], patterns=patterns,
                       palette_bands=[palette.tolist()+[[0,0,0]]*(64-len(palette)) for _ in range(16)],
                       metadata=dict(boot_splash=dict(source=filename, targets=targets,
                                                       hold_seconds=3, music=None)))
        rendered = composite(project)[0]
        expected = np.rint(np.rint(rgb * (7/255)) * (255/7)).astype(np.uint8)
        assert np.array_equal(rendered,expected)
        budget,_ = compile_project(project)
        assert budget['valid'] and budget['pixel_exact'], budget['errors']
        Image.fromarray(rgb).save(OUT/(variant+'-source.png'))
        Image.fromarray(rendered).save(OUT/(variant+'.png'))
        write_json(OUT/(variant+'.project.json'),project)
        report[variant] = dict(source_sha256=hashlib.sha256((ROOT/filename).read_bytes()).hexdigest(),
                               targets=targets, smallest_payload_bytes=budget['smallest_payload_bytes'])

    # One palette and pattern pool with region-specific Plane A name tables.
    # Both name tables use 64x32 stride directly and share the existing word codec.
    cram = [int((b<<9)|(g<<5)|(r<<1)) for r,g,b in palette]
    raw = (pack([len(patterns),len(maps)]) + pack(cram+[0]*(16-len(cram)))
           + b''.join(atlas.items) + pack([name for region in maps.values() for name in region]))
    encoded = encode(raw)
    assert decode(encoded,len(raw)//2) == raw
    (GEN/'boot-splash.word-codec').write_bytes(encoded)
    return dict(stage='before-publisher', hold_seconds=3, music=None, music_starts='publisher',
                variants=report, map_order=list(maps), shared_patterns=len(patterns),
                independent_patterns=sum(len(set(n&2047 for n in names)) for names in maps.values()),
                differing_map_entries=sum(a!=b for a,b in zip(*maps.values())),
                decoded_words=len(raw)//2, packed_bytes=len(encoded))


def studio_assets(directory, models, music):
    convert_models.BUILD=directory
    mapping,*_=convert_models.material_tables()
    header=['/* Native geometry converted from the supplied TITLE.P3S. */',
            '#include "engine/geometry.h"',
            '#define ASSET __attribute__((section(".assets")))']
    records={}
    for name in ('logo','log2'):
        model=convert_models.convert(models[name],0,mapping)
        quads=source_quads(model)
        header.extend(convert_models.model_declarations('intro_'+name,model,wide_quads=True))
        records[name]=dict(sha256=hashlib.sha256(models[name]).hexdigest(),
                           source_vertices=model['source_vertex_count'],
                           native_faces=len(model['faces']),native_quads=quads)
    (GEN/'title-models.h').write_text('\n'.join(header)+'\n')
    # Use the recovered RNG directly with the original power-on seed.
    source=ROOT/'third_party/restunts-bb11/src/restunts/c'
    library=directory/'intro-rng.so'
    subprocess.run(command(['cc','-shared','-fPIC',source/'kevinrnd.c','-o',library]),check=True)
    random=ctypes.CDLL(str(library))
    random.init_kevinrandom.argtypes=[ctypes.c_char_p]
    random.get_kevinrandom.restype=ctypes.c_int16
    random.init_kevinrandom(b'kevin')
    positions=[]
    for _ in range(100):
        x,y,z=(random.get_kevinrandom()*128 for _ in range(3))
        positions.append((x-16384,5000-y,z-16384))
    (GEN/'stars.bin').write_bytes(b''.join(struct.pack('>hhh',*p) for p in positions))
    return dict(meshes=records,car='Existing COUN car0, red paint 1',
                stars=dict(count=len(positions),bytes=600,seed='kevin',
                           status='Derived from DOS boot seed. Confirm against first intro runtime trace.'),
                music=dict(resource='SKIDTITL.KMS',sha256=hashlib.sha256(music).hexdigest(),
                           driver_song='TITL',status='Existing production YM2612 title stream'))


def main():
    require_source('project-renderer')
    OUT.mkdir(parents=True,exist_ok=True)
    GEN.mkdir(parents=True,exist_ok=True)
    archive=ROOT/'DOS/STUNTS11.zip'
    with tempfile.TemporaryDirectory(prefix='stunts-intro-') as temp,zipfile.ZipFile(archive) as dos:
        directory=Path(temp)
        title,credits,studio,main_art=(unpack(directory,name,dos.read(name)) for name in
                                       ('SDTITL.PVS','SDCRED.PES','TITLE.P3S','SDMAIN.PVS'))
        pal6=np.frombuffer(main_art['!pal'][16:],np.uint8).reshape(256,3).astype(float)
        report={'boot':boot_splashes()}
        for ident,key in [('publisher','prod'),('title','titl')]:
            report[ident]=tile_frames({key:raster_bitmap(title[key])},pal6,ident)
        credit_text=dict(resources(dos.read('CRED.RES')))
        report['credits']=tile_frames(credits_frames(credits,credit_text,font_decode(dos.read('FONTDEF.FNT'))),
                                      pal6,'credits',arrow_x=planar(credits['arrw'])[1])
        report['studio']=studio_assets(directory,studio,dos.read('SKIDTITL.KMS'))
    write_json(OUT/'source.json',dict(archive_sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),
                                     report=report))


if __name__=='__main__':
    main()
