"""Link accepted workshop artwork with the existing SVP word codec."""
import json

from menu_workshop_assets import compile_project, validate
from portrait_codec import decode, encode, pack
from project_paths import ROOT, ARTIFACTS

INTRO = ARTIFACTS / 'delivery/main-menu/intro'


def project(name):
    folder = ROOT/'assets/intro' if name == 'title' else INTRO
    p = validate(json.loads((folder/(name+'.project.json')).read_text()))
    assert p['vscroll']==0 and not p['shadow_highlight']
    assert not int(p['operator_mask'],16)
    assert all(band==p['palette_bands'][0] for band in p['palette_bands'])
    return p


def install(put, output):
    records = []
    header = []

    def asset(name, raw):
        data = encode(raw)
        assert decode(data,len(raw)//2)==raw
        address = put('intro_'+name,data)
        header.append(f'static const MenuAsset intro_{name}={{(const u16*){address:#x}UL,{len(raw)//2}}};')
        records.append(dict(name=name,packed_bytes=len(data),decoded_words=len(raw)//2))

    def picture(name, patterns, palette, maps):
        assert len(patterns)//32 <= 1536
        assert all(len(plane)==4096 for plane in maps)
        colours = [(b<<9)|(g<<5)|(r<<1) for r,g,b in palette]
        asset(name, pack([len(patterns)//32,*colours])+patterns+b''.join(maps))

    boot = project('boot-ntsc-u')
    pal = project('boot-pal-j')
    assert boot['patterns']==pal['patterns'] and boot['palette_bands']==pal['palette_bands']
    assert not any(boot['maps'][1]) and not any(pal['maps'][1])
    picture('boot', bytes.fromhex(''.join(boot['patterns'])), boot['palette_bands'][0],
            [pack(boot['maps'][0]), bytes(4096), pack(pal['maps'][0])])

    for name in ('publisher','title','credits'):
        p = project(name)
        report, files = compile_project(p)
        assert report['valid'] and report['pixel_exact'], report['errors']
        picture(name, files['patterns.bin'], p['palette_bands'][0],
                [files['plane-a.map'],files['plane-b.map']])
        if name=='credits':
            base_patterns = len(files['patterns.bin'])//32

    motion = json.loads((INTRO/'credits-animation.json').read_text())
    assert motion['format']=='stunts-credits-tiles-v1' and motion['plane']=='B' and motion['bank']==3
    row,col,rows,cols = motion['rect']
    frames = motion['maps']
    atlas = motion['patterns']
    assert len(atlas)==motion['pattern_count'] and len(set(atlas))==len(atlas)
    assert base_patterns+len(atlas)+1 <= 1536
    assert len(frames)==10 and all(len(frame)==rows*cols for frame in frames)
    assert all(0<n&0x7ff<=len(atlas) and n>>13==3 for frame in frames for n in frame if n)
    assert p['palette_bands'][0][48:48+len(motion['palette'])]==motion['palette']
    # Relocation is fixed at link time. Zero remains the global blank tile.
    words = [n+base_patterns-1 if n else 0 for frame in frames for n in frame]
    asset('credits_motion',bytes.fromhex(''.join(atlas))+pack(words))

    slide = motion['slide']
    matte = slide['wrap_matte']
    matte_row,matte_col,matte_rows,matte_cols = matte['tile_rect']
    assert matte['plane']=='A' and matte['clear_at_stop'] and slide['scroll_plane']=='B'
    assert matte_col==0 and slide['split_line']==matte_row*8
    assert p['palette_bands'][0][16*matte['palette']+matte['colour']]==[0,0,0]
    for key,value in dict(patterns=len(atlas),base=base_patterns,row=row,col=col,rows=rows,cols=cols,
                          frames=len(frames),offset=slide['initial_scroll'],speed=slide['pixels_per_tick'],
                          ticks=motion['animation_ticks'],matte_row=matte_row,matte_rows=matte_rows,
                          matte_cols=matte_cols,matte_ink=matte['colour'],
                          matte_name=(matte['palette']<<13)|0x8000|(base_patterns+len(atlas)),
                          split=slide['split_line']).items():
        header.append(f'#define INTRO_{key.upper()} {value}')
    (output/'h40_intro_assets.h').write_text('\n'.join(header)+'\n')
    return records
