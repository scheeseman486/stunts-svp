"""Convert original DOS editor art, proportional fonts and immutable UI tiles.

Only generated/editor is written. No dependency on frozen artwork evidence.
"""
import hashlib,json,struct,subprocess,tempfile,zipfile,re
import numpy as np
from inspect_assets import resources
from prepare_track import objects,SOURCE,body
from project_paths import ROOT,GENERATED
from editor_palette import optimize,ROAD_COLORS

def prepare():
    out=GENERATED/'editor';out.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(ROOT/'DOS/STUNTS11.zip') as z,tempfile.TemporaryDirectory() as temp:
        collections={}
        for name in ['SDTEDIT.PES','TEDIT.PRE','SDMAIN.PVS']+[f'OPP{i}.PRE' for i in range(1,7)]:
            a=__import__('pathlib').Path(temp)/name;b=a.with_suffix('.out');a.write_bytes(z.read(name))
            subprocess.run([ROOT/'third_party/stunpack/src/stunpack','-q','-f','dsi',a,b],check=True)
            raw=b.read_bytes()
            collections[name]=dict(resources(raw))
            if name=='TEDIT.PRE':editor_resources=raw
            if name.startswith('OPP'):
                count=struct.unpack_from('<H',raw,4)[0];ids=[raw[6+i*4:10+i*4] for i in range(count)]
                off=struct.unpack_from('<I',raw,6+count*4+ids.index(b'sped')*4)[0]+6+count*8
                collections[name]['costs']=(raw+bytes(256))[off:off+256]
        tracks=[z.read('DEFAULT.RPL')[26:1828]]+[z.read(n) for n in sorted(z.namelist()) if n.endswith('.TRK')]
        fontdata=[z.read(n+'.FNT') for n in ['FONTDEF','FONTN']]
    shapes={};text=collections['TEDIT.PRE']
    preset_labels=[label.decode('ascii') for label in re.findall(rb'\[([^\[\]]+)\]',text['emen'])]
    assert len(preset_labels)==6 and preset_labels.pop()=='Cancel'
    resource_count=struct.unpack_from('<H',editor_resources,4)[0]
    offsets=struct.unpack_from(f'<{resource_count}I',editor_resources,6+resource_count*4)
    terrain_presets=[]
    for i in range(len(preset_labels)):
        index=list(text).index(f'ter{i}')
        start=6+resource_count*8+offsets[index]
        # DOS copies 901 bytes directly from the resource address. Terrain 3
        # shares its trailing zeroes with the start of the next resource.
        preset=editor_resources[start:start+901]
        assert len(preset)==901 and max(preset[:900])<19 and preset[900]==0
        terrain_presets.append(list(preset))
    for key,d in collections['SDTEDIT.PES'].items():
        if key.startswith('!'):continue
        wb,h=struct.unpack_from('<HH',d);f=list(d[12:16]);p=np.full((h,wb*8),f[1]>>4,np.uint8);at=16
        for i,flag in enumerate(f):
            if not flag&15:break
            a=np.frombuffer(d[at:at+wb*h],np.uint8);at+=wb*h
            a=a.reshape(wb,h).T if not(f[3]&240) and (f[2]>>4)&(1<<i) else a.reshape(h,wb)
            p|=np.unpackbits(a,axis=1)*(flag&15)
        shapes[key]=p
    terrain_names=[s for s in ['flat','lake','lak1','lak2','lak3','lak4','high','goun','gouw','gous','goue','gou1','gou2','gou3','gou4','gou5','gou6','gou7','gou8']]
    sn=[text['snam'][i:i+4].decode() for i in range(0,744,4)]
    mn=[text['mnam'][i:i+4].decode() for i in range(0,744,4)]
    def pad(p,h,w,fill=0):
        a=np.full((h,w),fill,np.uint8);a[:p.shape[0],:p.shape[1]]=p;return a
    def remap(p):return np.where(p==0,3,p).astype(np.uint8)
    terrains=[remap(shapes[n]) for n in terrain_names];foreground=[];variants=[]
    for i in range(186):
        s,m=shapes[sn[i]],shapes[mn[i]];h=(max(s.shape[0],m.shape[0])+15)//16*16;w=(max(s.shape[1],m.shape[1])+15)//16*16
        s,m=pad(s,h,w),pad(m,h,w,15);identity=(m==15)&(s==0)
        if not np.all(identity|((m|s)==s)):
            assert i==84 and h==w==16
            variants=[remap((shapes[n]&m)|s) for n in terrain_names]
            foreground.append(np.zeros((h,w),np.uint8))
        else:foreground.append(np.where(identity,0,remap(s)).astype(np.uint8))
    def pieces(p):
        return [p[y:y+8,x:x+8].tobytes() for y in range(0,p.shape[0],8) for x in range(0,p.shape[1],8)]
    pool={bytes(64)}
    for p in terrains+foreground+variants:pool.update(pieces(p))
    original=[bytes(64)]+sorted(pool-{bytes(64)});assert len(original)==913
    types=objects((SOURCE/'headless/headless_trackdata.c').read_text(),'struct TRACKOBJECT trkObjectList[215] = {',215)
    ordered,lookup,palette_report=optimize(original,foreground,types)
    # Native map and picker tiles can use line 1, but never its cursor inks.
    assert all(not ({2,3} & set(ordered[name&2047]))
               for name in lookup.values() if (name>>13&3)==1)
    def pack(p):
        a=np.frombuffer(p,np.uint8);return ((a[::2]<<4)|a[1::2]).tobytes()
    raw=b''.join(pack(p) for p in ordered)
    widths=[];fontrows=[]
    for data in fontdata:
        from dos_font import decode
        advances,rows=decode(data)
        widths.append(advances);fontrows.append(rows)
    assert max(widths[0][ord(c)] for c in ' ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789')<=9
    canvas=np.zeros((224,320),np.uint8);mask=np.zeros((224,320),bool)
    def fill(x,y,w,h,c):canvas[y:y+h,x:x+w]=c;mask[y:y+h,x:x+w]=True
    def line(x,y,xx,yy,c):fill(min(x,xx),min(y,yy),abs(xx-x)+1,abs(yy-y)+1,c)
    def label(s,x,y,c):
        for ch in s:
            for row,bits in enumerate(fontrows[0][ord(ch)]):
                for col in range(8):
                    if bits&(128>>col):fill(x+col,y+row,1,1,c)
            x+=widths[0][ord(ch)]
    def bevel(x,y,w,h,to=11,ti=9,bo=1,bi=9):
        for j,c in [(0,to),(1,to),(2,ti)]:line(x+j,y+j,x+w-j,y+j,c)
        for j,c in [(0,to),(1,to),(2,ti)]:line(x+j,y+j,x+j,y+h-j,c)
        for j,c in [(0,bo),(1,bo),(2,bi)]:line(x+j,y+h-j,x+w-j,y+h-j,c)
        for j,c in [(0,bo),(1,bo),(2,bi)]:line(x+w-j,y+j,x+w-j,y+h-j,c)
    def button(s,x,y,w,h):
        fill(x,y,w,h,7);bevel(x,y,w,h,15,15,8,8)
        label(s,x+(w-sum(widths[0][ord(c)] for c in s))//2,y+(h-8)//2+1,0)
    button('Track Editor',197,23,102,22);bevel(28,20,164,164);bevel(197,52,102,151)
    for s,x,y,w in [('Horizon',201,160,94),('Load',201,174,46),('New',249,174,46),('Save',201,188,46),('Done',249,188,46)]:button(s,x,y,w,12)
    ui=[];uinames=[];uids={}
    for y in range(28):
        for x in range(40):
            if not mask[y*8:y*8+8,x*8:x*8+8].any():uinames.append(65535);continue
            p=canvas[y*8:y*8+8,x*8:x*8+8].tobytes()
            if p not in uids:uids[p]=len(ui);ui.append(p)
            uinames.append(len(ordered)+uids[p])
    solid_names=[]
    for c in range(16):
        if not c:solid_names.append(0);continue
        p=bytes([c])*64
        if p not in uids:uids[p]=len(ui);ui.append(p)
        solid_names.append((len(ordered)+uids[p])|0x6000)
    assert len(ui)<=128
    rgb6=np.frombuffer(collections['SDMAIN.PVS']['!pal'][16:64],np.uint8).reshape(16,3)
    rgb3=np.rint(rgb6.astype(float)*7/63).astype(int)
    def palette(a):return [int(b<<9|g<<5|r<<1) for r,g,b in a]
    ui_palette=palette(rgb3);rgb3[3]=rgb3[0];art_palettes=[]
    for surface,edge in ROAD_COLORS:
        bank=rgb3.copy();bank[11]=rgb3[surface];bank[13]=rgb3[edge];art_palettes+=palette(bank)
    defs=['/* Generated from original DOS resources by tools/prepare_editor.py. */',
          '#ifndef STUNTS_EDITOR_ASSETS_H','#define STUNTS_EDITOR_ASSETS_H',
          '#include "engine/types.h"',
          'typedef struct { u8 width,height; const u16 *names; } EditorMetatile;']
    data=['#include "editor_assets.h"']
    def array(typ,name,values,dims='',section=''):
        defs.append(f'extern const {typ} {name}[{len(values)}]{dims};')
        data.append(f'const {typ} {name}[{len(values)}]{dims}{section}='+json.dumps(values,separators=(',',':')).replace('[','{').replace(']','}')+';')
    array('u8','editor_terrain_presets',terrain_presets,'[901]')
    array('char *const','editor_terrain_preset_labels',preset_labels)
    from portrait_codec import decode as decode_words, encode as encode_words
    packed_art=encode_words(raw)
    assert raw[:32]==bytes(32) and decode_words(packed_art,len(raw)//2)==raw
    assert len(raw)//2<=0x9000
    for stream in (defs,data):stream.append('#ifdef H40_OPTIONS')
    array('u16','editor_patterns_packed',[w for w, in struct.iter_unpack('>H',packed_art)])
    for stream in (defs,data):stream.append('#else')
    array('u16','editor_patterns',[w for w, in struct.iter_unpack('>H',raw)])
    for stream in (defs,data):stream.append('#endif')
    ui_words=list(struct.unpack('>'+str(len(ui)*16)+'H',b''.join(pack(p) for p in ui)))
    array('u16','editor_ui_patterns',ui_words)
    from ui_prompt_art import prompt_art, prompt_labels
    prompts=prompt_art(fontrows[1],widths[1],15,3)
    prompt_words=[];prompt_offsets=[0]
    for raw_prompt in prompts.values():
        prompt_words.extend(word for word, in struct.iter_unpack('>H',raw_prompt))
        prompt_offsets.append(len(prompt_words))
    assert max(len(raw_prompt) for raw_prompt in prompts.values())<=21*32
    array('u16','editor_prompt_offsets',prompt_offsets)
    array('u16','editor_prompt_words',prompt_words)
    prompt_widths=[sum(widths[1][ord(char)] for char in text) for text in prompt_labels().values()]
    assert max(prompt_widths)<256
    array('u8','editor_prompt_widths',prompt_widths)
    from pause_menu_art import bake as pause_menu_art
    pause_tiles,pause_spans,pause_first,pause_maps,pause_bottoms,pause_heights,pause_groups=pause_menu_art(fontrows,widths)
    for stream in (defs,data):stream.append('#ifdef H40_OPTIONS')
    pause_section=' __attribute__((section(".rom_extra_high.pause")))'
    array('u16','pause_menu_tiles',pause_tiles,section=' __attribute__((section(".rom_extra_high.window_art")))')
    array('u16','pause_menu_spans',pause_spans,'[3]')
    array('u8','pause_menu_first',pause_first)
    array('u16','pause_menu_bottoms',pause_bottoms)
    array('u8','pause_menu_heights',pause_heights)
    defs.append('enum { '+', '.join('WINDOW_'+group for group in pause_groups)+' };')
    pause_name_rows={}
    pause_row_maps=[[pause_name_rows.setdefault(tuple(row),len(pause_name_rows)) for row in page]
                    for page in pause_maps]
    array('u16','pause_menu_rows',pause_row_maps,f'[{len(pause_row_maps[0])}]',pause_section)
    array('u16','pause_menu_names',list(pause_name_rows),f'[{len(pause_maps[0][0])}]',pause_section)
    max_pause_tiles=max(span[2] for span in pause_spans[:4])//32
    defs.append(f'#define PAUSE_MENU_ART_TILES {max_pause_tiles}')
    for stream in (defs,data):stream.append('#endif')


    hashes=[]
    for n in range(len(ui)):
        h=0
        for word in ui_words[n*16:n*16+16]:h=((h*33)^word)&65535
        hashes.append(h^(h>>7)^(h>>13))
    array('u16','editor_ui_hashes',hashes)
    index=[0]*128
    for n,h in enumerate(hashes):
        at=h&127
        while index[at]:at=(at+1)&127
        index[at]=n+1
    array('u8','editor_ui_index',index)
    array('u16','editor_solid_names',solid_names)
    # Prepared UI-colour samples for the compositor. The VDP still uses the
    # same 718 flipped/palette-shared resident patterns; only the uncommon UI
    # patches need these ROM words. Resolve palette and H/V transforms once.
    decoded_index=[[0]*len(ordered) for _ in range(12)];decoded=[];alpha=[];alpha_ids={}
    pixel_rows={}
    for source in original:
        pixels=np.frombuffer(source,np.uint8)
        mask=pack(np.where(pixels,15,0).astype(np.uint8))
        if mask not in alpha_ids:alpha_ids[mask]=len(alpha);alpha.append(list(struct.unpack('>16H',mask)))
        words=list(struct.unpack('>16H',pack(np.where(pixels==3,0,pixels).astype(np.uint8))))
        name=lookup[source];decoded_index[name>>11][name&2047]=len(decoded)
        rows=[left<<16|right for left,right in zip(words[::2],words[1::2])]
        offsets=[pixel_rows.setdefault(row,len(pixel_rows)*4) for row in rows]
        decoded.append('{'+str(alpha_ids[mask])+',{'+','.join(map(str,offsets))+'}}')
    assert len(pixel_rows)*4<0x8000
    array('u32','editor_decoded_rows',list(pixel_rows))
    defs.append('typedef struct {u16 mask,rows[8];} EditorDecoded;')
    defs.append(f'extern const EditorDecoded editor_decoded[{len(decoded)}];')
    data.append('const EditorDecoded editor_decoded[]={'+','.join(decoded)+'};')
    # Almost every resident pattern has one prepared flip/palette variant.
    # Tag the few patterns that require a complete row of variants.
    variant_index, variant_rows = [], []
    assert len(decoded) <= 1024 and len(decoded_index) == 12
    for row in zip(*decoded_index):
        present = [(attribute, value) for attribute, value in enumerate(row) if value]
        if len(present) > 1:
            assert len(variant_rows) < 0x8000
            variant_index.append(0x8000 | len(variant_rows))
            variant_rows.extend(row)
        else:
            attribute, value = present[0] if present else (0, 0)
            variant_index.append((attribute << 10) | value)
    for pattern, entry in enumerate(variant_index):
        for attribute in range(len(decoded_index)):
            value = variant_rows[(entry & 0x7fff) + attribute] if entry & 0x8000 else (
                entry & 1023 if entry >> 10 == attribute else 0)
            assert value == decoded_index[attribute][pattern]
    array('u16','editor_decoded_index',variant_index)
    array('u16','editor_decoded_variants',variant_rows)
    alpha_rows = []
    for mask in alpha:
        coverage = []
        for left, right in zip(mask[::2], mask[1::2]):
            coverage.append(sum(1 << bit for bit in range(8) if ((left << 16) | right) & (15 << (bit*4))))
        alpha_rows.append(coverage)
    expansion = [sum(15 << (bit*4) for bit in range(8) if m & (1 << bit)) for m in range(256)]
    for original, coverage in zip(alpha, alpha_rows):
        restored = [word for mask in coverage for word in (expansion[mask] >> 16, expansion[mask] & 65535)]
        assert restored == original
    array('u8','editor_decoded_masks',alpha_rows,'[8]')
    array('u32','editor_decoded_mask_words',expansion)
    byte_maps=[]
    for surface,edge in ROAD_COLORS:
        remap=[0 if c==3 else surface if c==11 else edge if c==13 else c for c in range(16)]
        byte_maps.append([remap[c>>4]*16+remap[c&15] for c in range(256)])
    array('u8','editor_byte_colours',byte_maps,'[256]')
    array('u8','editor_byte_flip',[(c>>4)|((c&15)<<4) for c in range(256)])
    array('u8','editor_byte_opacity',[(240 if c&240 else 0)|(15 if c&15 else 0) for c in range(256)])
    from editor_ui import bake,budget
    editor_labels=[text['e'+text['tnam'][i*3:i*3+3].decode()].split(b'\0')[0].decode() for i in range(186)]
    baked,pages,bases,name_glyphs,editor_rows,manager_rows=bake(fontrows,widths,len(ordered),ui,canvas,editor_labels,preset_labels)
    slot_rows, slot_ids = [], {}
    name_sets, name_ids = [], {}

    def select(value, pool, index):
        if value not in index:
            index[value] = len(pool)
            pool.append(value)
        return index[value]

    slot_directory = [[[select(tuple(row),slot_rows,slot_ids) for row in states]
                       for states in band] for band in editor_rows]
    manager_directory = [[select(tuple(row),slot_rows,slot_ids) for row in band]
                         for band in manager_rows]
    name_directory = [
        [select(tuple(tuple(glyph) for glyph in context), name_sets, name_ids)
         for context in column] for column in name_glyphs
    ]
    assert all(
        name_sets[index] == tuple(tuple(glyph) for glyph in context)
        for column, directory_column in zip(name_glyphs,name_directory)
        for context, index in zip(column,directory_column)
    )
    array('u16','editor_slot_tilemap_rows',slot_rows,'[26]')
    array('u16','editor_slot_tilemap_index',slot_directory,'[9][3]')
    array('u16','editor_manager_tilemap_index',manager_directory,'[9]')
    array('u16','editor_name_tilemap_sets',name_sets,'[37][8]')
    defs.extend([
        'extern const u16 (*const editor_name_tilemaps[8][4])[8];',
    ])
    name_lines = [
        '{'+','.join(f'editor_name_tilemap_sets[{i}]' for i in column)+'}'
        for column in name_directory
    ]
    data.extend([
        'const u16 (*const editor_name_tilemaps[8][4])[8]={'+','.join(name_lines)+'};',
    ])
    alphabet=' ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
    array('u8','editor_name_index',[alphabet.find(chr(i)) if chr(i) in alphabet else 255 for i in range(256)])
    from editor_ui_budget import prepared_budget
    assert tuple(pages[bases['HELP']][:4])==(6,7,28,16)
    assert tuple(pages[bases['BUTTON']+4][:4])==(24,3,14,3)
    assert all(uinames[y*40+x]!=65535 for y in range(3,6)for x in range(24,38))
    ui_budget={**budget(pages),**prepared_budget(pages,bases,baked,ui,name_glyphs,editor_rows,len(ordered))}
    defs.append(f'#define EDITOR_BAKED_COUNT {len(baked)}')
    defs.append(f'#define EDITOR_UI_MUTABLE_BOUND {ui_budget["mutable_pattern_bound"]}')
    defs.append(f'#define EDITOR_UI_DYNAMIC_BOUND {ui_budget["dynamic_pattern_bound"]}')
    defs.append(f'#define EDITOR_UI_FAMILY_BOUND {ui_budget["prepared_family_bound"]}')
    defs.append(f'#define EDITOR_UI_BACKGROUND_BOUND {ui_budget["background_dynamic_bound"]}')
    baked_words=[list(struct.unpack('>16H',pack(p))) for p in baked]
    from tile_row_codec import encode as pack_tiles,decode as unpack_tiles
    baked_offsets,baked_data=pack_tiles(baked_words)
    assert unpack_tiles(baked_offsets,baked_data)==baked_words
    # At most 15 preceding records of 17 words: byte offsets always fit.
    baked_bases=[baked_offsets[i]for i in range(0,len(baked_offsets),16)]
    baked_relative=[offset-baked_bases[i//16]for i,offset in enumerate(baked_offsets)]
    assert all(0<=n<256 for n in baked_relative)
    assert [baked_bases[i//16]+v for i,v in enumerate(baked_relative)]==baked_offsets
    array('u16','editor_baked_bases',baked_bases)
    array('u8','editor_baked_offsets',baked_relative)
    defs.append('#define EDITOR_BAKED_OFFSET(id) (editor_baked_bases[(id)>>4]+editor_baked_offsets[id])')
    array('u16','editor_baked_data',baked_data)
    # Independent host-test input; never linked into the cartridge.
    (out/'baked-reference.bin').write_bytes(b''.join(struct.pack('>16H',*w) for w in baked_words))
    (out/'baked-packing.json').write_text(json.dumps(dict(tiles=len(baked_words),raw_bytes=len(baked_words)*32,
        directory_bytes=len(baked_relative)+len(baked_bases)*2,payload_bytes=len(baked_data)*2,
        packed_bytes=len(baked_relative)+len(baked_bases)*2+len(baked_data)*2,exact=True),indent=2)+'\n')
    baked_hashes=[]
    for words in baked_words:
        h=0
        for word in words:h=((h*33)^word)&65535
        baked_hashes.append(h^(h>>7)^(h>>13))
    array('u16','editor_baked_hashes',baked_hashes)
    defs.append('typedef struct {u8 x,y,w,h;const u16 *rows;} EditorUiPage;')
    defs.append(f'extern const EditorUiPage editor_ui_pages[{len(pages)}];')
    unique_rows = {tuple(tiles[i:i+w]) for _,_,w,_,tiles in pages
                   for i in range(0,len(tiles),w)}
    row_offsets, page_offsets = {}, {}
    row_pool = bytearray()
    # Longer rows supply exact aligned spans for shorter rows. Matching
    # tails can share the end of the preceding span without runtime work.
    for row in sorted(unique_rows,key=lambda row:(-len(row),row[::-1])):
        row_bytes=struct.pack('>'+'H'*len(row),*row)
        pos=row_pool.find(row_bytes)
        while pos>=0 and pos&1:
            pos=row_pool.find(row_bytes,pos+1)
        if pos<0:
            overlap=next((n for n in range(len(row_bytes)-2,0,-2) if row_pool.endswith(row_bytes[:n])),0)
            pos=len(row_pool)-overlap
            row_pool.extend(row_bytes[overlap:])
        row_offsets[row]=pos//2
    names=[value for value, in struct.iter_unpack('>H',row_pool)]
    directory, descriptors = [], []
    for x,y,w,h,tiles in pages:
        assert len(tiles) == w*h
        offsets=[row_offsets[tuple(tiles[i:i+w])] for i in range(0,len(tiles),w)]
        assert [token for offset in offsets for token in names[offset:offset+w]] == tiles
        layout = tuple(offsets)
        if layout not in page_offsets:
            page_offsets[layout] = len(directory)
            directory.extend(layout)
        descriptors.append('{'+','.join(map(str,(x,y,w,h)))+
                           f',editor_ui_rows+{page_offsets[layout]}'+'}')
    array('u16','editor_ui_names',names)
    # Pre-scale byte offsets for one signed 68000 indexed address add.
    assert len(names)*2 < 0x8000
    array('u16','editor_ui_rows',[offset*2 for offset in directory])
    data.append('const EditorUiPage editor_ui_pages[]={'+','.join(descriptors)+'};')
    defs.extend(f'#define EDITOR_UI_{name} {base}' for name,base in bases.items())
    array('u16','editor_base_names',uinames)
    array('u16','editor_palette',art_palettes+ui_palette)
    defs.append('#include "editor_font.h"')
    glyphs = {}
    font_indices = [
        [glyphs.setdefault(tuple(row), len(glyphs)) for row in font]
        for font in fontrows
    ]
    glyph_rows = list(glyphs)
    assert len(glyph_rows) <= 256
    assert all(glyph_rows[index] == tuple(row)
               for indices, font in zip(font_indices, fontrows)
               for index, row in zip(indices, font))
    array('u8','editor_advances',widths,'[256]')
    array('u8','editor_glyph_index',font_indices,'[256]')
    array('u8','editor_glyph_rows',glyph_rows,'[8]')
    meta_spans = {}
    def metas(name, images):
        defs.append(f'extern const EditorMetatile {name}[{len(images)}];')
        rows = []
        for image in images:
            width, height = image.shape[1]//8, image.shape[0]//8
            names = tuple(lookup[piece] for piece in pieces(image))
            assert len(names) == width*height and len(names) <= 16
            if names not in meta_spans:
                span = f'editor_meta_span_{len(meta_spans)}'
                meta_spans[names] = span
                data.append(f'static const u16 {span}[]={{'+','.join(map(str,names))+'};')
            rows.append(f'{{{width},{height},{meta_spans[names]}}}')
        data.append(f'const EditorMetatile {name}[{len(images)}]={{'+','.join(rows)+'};')
    metas('editor_terrain',terrains);metas('editor_foreground',foreground);metas('editor_pipe',variants)
    pages=[list(text['pbox'][i*36:(i+1)*36]) for i in list(range(1,11))+[0]]
    array('u8','editor_picker',pages,'[36]')
    # Resolve the overlapping large picker pieces once, during conversion.
    # Runtime scrolling then reads two ready-to-use VDP names per 8px cell.
    picker_names=[]
    for page,ids in enumerate(pages):
        names=[]
        for y in range(12):
            for x in range(12):
                terrain=ids[(y//2)*6+x//2] if page==10 else 0
                if terrain>=19:terrain=0
                b=lookup[pieces(terrains[terrain])[(y&1)*2+(x&1)]];a=0
                if page!=10:
                    for row in range(max(0,y//2-1),y//2+1):
                        for col in range(max(0,x//2-1),x//2+1):
                            id=ids[row*6+col]
                            if not 0<id<186:continue
                            image=variants[0] if id==84 else foreground[id]
                            xx,yy=x-col*2,y-row*2
                            if xx<image.shape[1]//8 and yy<image.shape[0]//8:
                                a=lookup[pieces(image)[yy*(image.shape[1]//8)+xx]]
                names.append([a,b])
        picker_names.append(names)
    # The road-piece pages share the same terrain, while the terrain
    # picker has its own map. Keep both planes contiguous for uploads.
    picker_foreground = [[a for a,b in page] for page in picker_names]
    picker_background = [[b for a,b in page] for page in (picker_names[0],picker_names[-1])]
    assert len(picker_names) == 11
    assert all(list(zip(front,picker_background[page == 10])) == [tuple(cell) for cell in names]
               for page,(front,names) in enumerate(zip(picker_foreground,picker_names)))
    array('u16','editor_picker_foreground',picker_foreground,'[144]')
    array('u16','editor_picker_background',picker_background,'[144]')
    array('u8','editor_multi',[t['multi'] for t in types[:186]])
    array('u8','editor_ai_costs',[list(collections[f'OPP{i}.PRE']['costs']) for i in range(1,7)],'[256]')
    util=(SOURCE/'trkutil.c').read_text()
    def table(marker):return [list(map(int,re.findall(r'\d+',row))) for row in re.findall(r'\{([^{}]*)\}',body(util,marker))]
    hp=table('hillroad_pieces[HILLROAD_TERRAIN_COUNT][HILLROAD_PIECE_VARIANT_COUNT] = {')
    hs=table('hillroad_shapes[HILLROAD_TERRAIN_COUNT][HILLROAD_SHAPE_COUNT] = {')
    array('u8','editor_hillroads',[[hs[t][min(3,hp[t].index(i))] if i in hp[t] else 0 for i in range(186)] for t in range(4)],'[186]')
    array('u8','editor_stock_tracks',[list(t) for t in tracks],'[1802]')
    labels=[]
    for i in range(186):
        key='e'+text['tnam'][i*3:i*3+3].decode();labels.append(text.get(key,b' ').split(b'\0')[0].decode())
    defs.append('extern const char *const editor_labels[186];')
    data.append('const char *const editor_labels[186]={'+','.join(json.dumps(s) for s in labels)+'};')
    defs+=[f'#define EDITOR_ART_COUNT {len(ordered)}',f'#define EDITOR_STATIC_COUNT {len(ui)}','#endif']
    (out/'editor_assets.h').write_text('\n'.join(defs)+'\n');(out/'editor_assets.c').write_text('\n'.join(data)+'\n')
    (out/'patterns.bin').write_bytes(raw)
    (out/'palette.bin').write_bytes(struct.pack('>64H',*(art_palettes+ui_palette)))
    (out/'assets.json').write_text(json.dumps({'art_patterns':len(ordered),'compositor_rom_bytes':len(decoded)*18+4*len(pixel_rows)+2*(len(variant_index)+len(variant_rows))+8*len(alpha_rows)+4*len(expansion),'palette_sharing':palette_report,'static_patterns':len(ui),'baked_patterns':len(baked),'ui_budget':ui_budget,'art_sha256':hashlib.sha256(raw).hexdigest(),'source_archive_sha256':hashlib.sha256((ROOT/'DOS/STUNTS11.zip').read_bytes()).hexdigest(),'picker_pages':11,'terrain_page':11,'terrain_count':19,'generator_sha256':hashlib.sha256((ROOT/'tools/prepare_editor.py').read_bytes()).hexdigest()},indent=2)+'\n')
    return out

if __name__=='__main__':print(prepare())
