"""Pack the accepted workshop's fixed track-preview chrome for the H40 ROM."""
import json
import struct
import re

from portrait_codec import encode, pack
from project_paths import ARTIFACTS, GENERATED, ROOT

WORKSHOP = ARTIFACTS / 'delivery/main-menu/track-preview'


def install(put, generated):
    page = json.loads((WORKSHOP/'default.project.json').read_text())
    dialog = json.loads((WORKSHOP/'load-track.project.json').read_text())
    layout = json.loads((WORKSHOP/'comparison.json').read_text())
    pool = [bytes(32)]
    buttons = []
    for y in range(23, 27):
        for x in range(40):
            name = page['maps'][0][y*64+x]
            raw = bytes.fromhex(page['patterns'][name&2047])
            if name>>13&3==2:
                assert not set(raw.hex()) & {'2','3'}, 'Track cursor inks used by the buttons'
            if raw not in pool:
                pool.append(raw)
            buttons.append((name&0xf800) | (0x4b0+pool.index(raw)))
    assert len(pool)<=80
    palette = [tuple(rgb) for rgb in page['palette_bands'][0]]
    # The row inks are private to this screen. Keep the shared sprite colors
    # and all fixed chrome colors identical in both the normal and focus banks.
    row_inks = {6:(0,0,0), 7:(7,7,7), 9:(0,0,0), 10:(7,7,7)}
    for i in row_inks:
        assert all(format(i,'x') not in raw.hex() for raw in pool)
        palette[48+i] = row_inks[i]
    palette[32:48] = palette[48:64]
    colors = pack([r<<1 | g<<5 | b<<9 for r,g,b in palette])
    raw = b''.join(pool)+pack(buttons)+colors
    chrome = put('track_preview_chrome', encode(raw), banked=True)
    x,y,w,h = layout['picker']['rect']
    # Expand flips in the modal's tile-major canvas so live fields can overwrite it.
    from main_menu_study import tile, untile, flip
    pixels = bytearray()
    for row in range(y//8,(y+h)//8):
        for col in range(x//8,(x+w)//8):
            name = dialog['maps'][0][row*64+col]
            pixels.extend(tile(flip(untile(bytes.fromhex(dialog['patterns'][name&2047])),name&0x1800)))
    assert all(format(i,'x') not in pixels.hex() for i in row_inks)
    # Build the two-bank popup layout from the same workshop pixels. Titles,
    # row paper, and slot numbers are fixed, so opening only paints names.
    import numpy as np
    from dos_font import decode
    from track_preview_workshop import text, text_width
    cols, rows = w//8, h//8
    canvas = np.empty((h,w),np.uint8)
    for i in range(rows*cols):
        row,col=divmod(i,cols)
        canvas[row*8:row*8+8,col*8:col*8+8]=untile(pixels[i*32:i*32+32])
    # Keep the list strips at their original tile alignment. The taller
    # dialog fits another row above the single-line footer.
    spacing = {key:int(value) for key,value in re.findall(
        r'^#define UI_OPTIONS_(\w+) (\d+)$',(ROOT/'src/ui_options_layout.h').read_text(),re.M)}
    extra=16
    canvas=np.concatenate((canvas[:-8],np.full((extra,w),14,np.uint8),canvas[-8:]))
    canvas[h-8:h+extra-8,4]=13
    canvas[h-8:h+extra-8,w-4]=13
    y-=extra
    h+=extra
    rows=h//8
    font=decode((ROOT/'DOS/STUNTS11/FONTDEF.FNT').read_bytes())
    canvas[8:17,10:w-10]=14
    text(canvas,font,'Select Track',12,8,2)
    picker=dict(layout['picker'])
    picker['list_top']-=extra
    picker['rows']+=1
    # Keep all five scrollbar pixels in one tile column for the VBlank upload.
    picker['scroll_x']-=1
    footer_y=h-spacing['FOOTER_INSET']
    footer_x=(12,12+spacing['FOOTER_SECOND_X'])
    narrow=decode((ROOT/'DOS/STUNTS11/FONTN.FNT').read_bytes())
    footer_labels=('A: Load','B: Cancel')
    for start,label in zip(footer_x,footer_labels):
        text(canvas,narrow,label,start,footer_y,2)
    count,pitch=picker['rows'],picker['pitch']
    top,left,right=picker['list_top']-y,picker['list_left']-x,picker['list_right']-x
    # Match the inset divider in the editor's Load Track and Save Track dialogs.
    divider=top-6
    canvas[divider,5:10]=14
    canvas[divider,w-10:w-4]=14
    bar_left=picker['scroll_x']-x
    bar_end=bar_left+picker['scroll_width']
    first_label,end_label=(top+2)//8,(top+(count-1)*pitch+17)//8
    for row in range(count):
        canvas[top+row*pitch:top+(row+1)*pitch,left:right]=9 if row&1 else 6
    # Only these focus-strip tiles use line 2. The header, footer and
    # scrollbar keep line 3, including its original white and black.
    focus = canvas[top//8*8:(top+count*pitch+7)//8*8,left//8*8:(right+7)//8*8]
    assert not np.isin(focus,(2,3)).any(), 'Track cursor inks used by the focus strip'
    def cell(row,col,source=canvas):
        return tile(source[row*8:row*8+8,col*8:col*8+8])
    mutable=[]
    fixed=[]
    for row in range(rows):
        for col in range(cols):
            changing=((top//8<=row<(top+count*pitch+7)//8 and bar_left//8<=col<(bar_end+7)//8)
                       or (first_label<=row<end_label and (left+4)//8<=col<(left+4)//8+9))
            (mutable if changing else fixed).append((row,col))
    patterns=[cell(row,col) for row,col in mutable]
    names=[0]*(rows*cols)
    for i,(row,col) in enumerate(mutable):
        names[row*cols+col]=i
    fixed_tiles={}
    for row,col in fixed:
        raw=cell(row,col)
        if raw not in fixed_tiles:
            fixed_tiles[raw]=len(patterns)+len(mutable)
            patterns.append(raw)
        names[row*cols+col]=fixed_tiles[raw]
    start,label=footer_x[1],footer_labels[1]
    highlight=canvas.copy()
    right_edge=start+text_width(narrow,label)
    highlight[footer_y:footer_y+8,start:right_edge]=2
    text(highlight,narrow,label,start,footer_y,14)
    cancel_col=start//8
    cancel_names=[]
    for col in range(cancel_col,(right_edge+7)//8):
        normal=names[(footer_y//8)*cols+col]
        inverse=len(patterns)+len(mutable)
        patterns.append(cell(footer_y//8,col,highlight))
        cancel_names.append((normal,inverse))
    # The upload plan has one full static transfer followed by a tail.
    # Deduplication keeps the added footer inside the fixed transfer budget.
    patterns.extend([bytes(32)]*max(0,2*len(mutable)+1-len(patterns)))
    slot_tile=len(patterns)+len(mutable)
    slot_left=right-48
    for slot in range(8):
        labels=canvas.copy()
        for row in range(2):
            gx=slot_left
            for ch in f'Slot {slot+1}':
                for dy,bits in enumerate(font[1][ord(ch)]):
                    for dx in range(8):
                        if bits&(0x80>>dx):
                            labels[top+row*pitch+2+dy,gx+dx]=10 if row else 7
                gx+=font[0][ord(ch)]
        for col in range(4 if slot else 0,6):
            for phase in range(3):
                patterns.append(cell(first_label+phase,slot_left//8+col,labels))
    assert len(patterns)+len(mutable)<=600
    # Keep the stock-only decoder bound short enough to skip the slot atlas.
    static_count=slot_tile-2*len(mutable)
    popup = put('track_preview_dialog', encode(b''.join(patterns[:len(mutable)+static_count])), banked=True)
    slot_atlas=put('track_preview_slot_labels',b''.join(patterns[len(mutable)+static_count:]),banked=True)
    popup_names=put('track_preview_popup_names',pack(names))
    list_maps=[]
    for course_bank in range(2):
        for list_bank in range(2):
            window=[]
            for row in range(top//8,(top+count*pitch+7)//8):
                for col in range(64):
                    rel=col-x//8
                    if 0<=rel<cols:
                        name=names[row*cols+rel]
                        if name<len(mutable):name+=list_bank*len(mutable)
                        window.append(0x6000 | (course_bank*600+name))
                    else:window.append(0x4b0)
            list_maps.append(put('track_list_map',pack(window)))
    b = layout['buttons']
    bounds = ','.join(str(row[key]) for row in b for key in ('left','right','top','bottom'))
    definitions = [f'#define TP_{key.upper()} {picker[key]}' for key in
                   ('rows','pitch','list_left','list_top','list_right','scroll_x','scroll_width')]
    # Index the existing untilted gameplay dictionary. Keep five small name
    # patches around the horizon and avoid retaining another copy of its art.
    from svp_horizon_source import generate
    horizon = []
    initial_skies = []
    initial_tiles = []
    for theme in ('DESERT','TROPICAL','ALPINE','CITY','COUNTRY'):
        folder=GENERATED/'opponent-play/catalog'/('background-'+theme)
        canonical,_=generate(folder)
        count=struct.unpack_from('>H',canonical,4)[0]
        native=(folder/'patterns.bin').read_bytes()
        maps=struct.unpack('>2048H',(folder/'map.bin').read_bytes())
        indexes={canonical[16+i*32:48+i*32]:i for i in range(count)}
        crop=[indexes[native[t*32:(t+1)*32]]
              for y in range(4,12) for x in range(40)
              for t in (maps[y*64+x]-0x740,)]
        assert not any(crop[:160])
        horizon.extend(crop[160:])
        unique={}
        names=[]
        for row in range(32):
            for col in range(64):
                name=0x4b0
                if row<28 and col<40:
                    source=0 if row<4 else crop[row*40+col] if row<8 else 1
                    name=0xb000//32+unique.setdefault(source,len(unique))
                names.append(name)
        initial_skies.append(put('track_initial_sky_'+theme,encode(pack(names)),banked=True))
        initial_tiles.append(list(unique))
    horizon_address=put('track_preview_sky_indexes',bytes(horizon))
    definitions.append(f'#define track_sky_tiles ((const u8 (*)[160]){horizon_address:#x}UL)')
    definitions.append('static const u16 *const tp_initial_names[]={'+
                       ','.join(f'(const u16*){address:#x}UL' for address in initial_skies)+'};')
    tile_lists=[]
    for i,tiles in enumerate(initial_tiles):
        address=put(f'track_preview_initial_tiles_{i}',bytes([len(tiles),*tiles]))
        tile_lists.append(f'(const u8*){address:#x}UL')
    definitions.append('static const u8 *const tp_initial_tiles[]={'+','.join(tile_lists)+'};')
    definitions += [f'#define TP_DLG_{key} {v}' for key,v in zip(('X','Y','W','H'),(x,y,w,h))]
    definitions += [f'#define TP_CHROME_TILES {len(pool)}',
                    f'static const u16 *const track_preview_chrome=(const u16*){hex(chrome)}UL;',
                    f'static const u16 *const track_preview_dialog=(const u16*){hex(popup)}UL;',
                    f'#define TP_BAKED_MUTABLE_TILES {len(mutable)}',
                    f'#define TP_BAKED_STATIC_TILES {static_count}',
                    f'#define TP_BAKED_SLOT_TILE {slot_tile}',
                    f'#define TP_SLOT_ART ((const u16*){hex(slot_atlas)}UL)',
                    f'#define tp_baked_names ((const u16*){popup_names:#x}UL)',
                    'static const u16 *const tp_baked_list_maps[]={'+
                        ','.join(f'(const u16*){address:#x}UL' for address in list_maps)+'};',
                    f'static const u16 track_preview_bounds[]={{ {bounds} }};']
    definitions.append(f'#define TP_FOOTER_Y {y+footer_y}')
    definitions.append(f'#define TP_CANCEL_COL {x//8+cancel_col}')
    definitions.append('static const u16 tp_cancel_names[][2]={'+
                       ','.join('{%d,%d}'%pair for pair in cancel_names)+'};')
    from editor_ui import dialog_outline
    waiting = np.full((32,128),14,np.uint8)
    dialog_outline(waiting,4,4,121,25,13)
    font = decode((ROOT/'DOS/STUNTS11/FONTDEF.FNT').read_bytes())
    label = 'Loading Track'
    text(waiting,font,label,(128-text_width(font,label))//2,12,2)
    spinner = []
    arr = []
    for y in range(0,32,8):
        for x in range(0,128,8):
            raw = tile(waiting[y:y+8,x:x+8])
            if raw not in spinner:
                spinner.append(raw)
            arr.append(0x6000 | (0xbc00//32+spinner.index(raw)))
    assert len(spinner)<=32
    waiting_address=put('track_preview_waiting',b''.join(spinner))
    definitions.extend([f'#define TP_WAIT_TILES {len(spinner)}',
                        f'#define TP_WAIT_ART ((const u16*){hex(waiting_address)}UL)',
                        'static const u16 track_wait_names[]={'+','.join(map(str,arr))+'};'])
    (generated/'track_preview_assets.h').write_text('\n'.join(definitions)+'\n')
