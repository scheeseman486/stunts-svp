#!/usr/bin/env python3
"""Link the shared H40 frontend onto its real game/editor backing ROM."""
import argparse,json,struct,hashlib,math,re,subprocess
from pathlib import Path
from project_paths import ROOT,BUILD,GENERATED,ARTIFACTS,SSP_ASSEMBLER,source_tree_sha256
from build_resources import apply,command
from build_simulation import PREFIX
from editor_baked_validation import symbols
from rom_layout import sections,BANKS
from menu_paint import PaintCatalog
def run(a,**kw):return subprocess.run(command(list(map(str,a))),cwd=ROOT,check=True,**kw)
def sha(b):return hashlib.sha256(b).hexdigest()
def main():
 apply();p=argparse.ArgumentParser();p.add_argument('--base',type=Path,default=BUILD/'h40-menus/base');p.add_argument('--output',type=Path,default=BUILD/'h40-menus/frontend');p.add_argument('--asset-output',type=Path,default=GENERATED/'h40-menus/frontend');args=p.parse_args();out=args.output;out.mkdir(parents=True,exist_ok=True);gen=args.asset_output;assert not gen.resolve().is_relative_to(BUILD);gen.mkdir(parents=True,exist_ok=True)
 from build_h40_menu_base import adapter_sha256
 base_meta=args.base/'build-play.json';stamp=json.loads(base_meta.read_text()).get('h40_menu_base',{})if base_meta.exists()else{}
 if not(args.base/'live.elf').exists()or stamp.get('adapter_sha256')!=adapter_sha256():run(['python3',ROOT/'tools/build_h40_menu_base.py','--output',args.base])
 elf=args.base/'live.elf';s=symbols(elf);rom=bytearray((args.base/'stunts-svp-play.bin').read_bytes());assert len(rom)==0x200000
 ranges=list(BANKS.values())
 def reserve(l,r):
  nonlocal ranges
  assert any(a<=l<r<=b for a,b in ranges),(hex(l),hex(r))
  ranges=[part for a,b in ranges for part in[(a,min(b,l)),(max(a,r),b)]if part[0]<part[1]]
 for section in sections(elf.read_bytes()):reserve(section['address'],section['address']+section['size'])
 cursor_link=int(re.search(r'#define H40_PAUSE_CURSOR_LINK (0x[0-9a-f]+)',(ROOT/'src/h40_pause.h').read_text())[1],16)
 reserve(cursor_link,cursor_link+18)
 reserve(0x2000,0x3800);reserve(0x4000,0x6080);reserve(0x6200,0x6800);reserve(0x8000,0x10000)
 cpu_bytes=0x12000
 cpu_base=next(a for a,b in ranges if a>=0x20000 and b-a>=cpu_bytes);reserve(cpu_base,cpu_base+cpu_bytes)
 payload=[]
 def put(name,data,banked=False,alignment=2):
  size=(len(data)+1)&~1
  l=next(start for a,b in ranges for start in ([(a+alignment-1)&~(alignment-1)]if not banked else [(a+alignment-1)&~(alignment-1),(a+0x1ffff)&~0x1ffff])if start>=a and start+size<=b and(not banked or start//0x20000==(start+size-1)//0x20000));reserve(l,l+size);assert not any(rom[l:l+size]);rom[l:l+len(data)]=data;payload.append(dict(name=name,address=l,bytes=len(data),allocated_bytes=size,sha256=sha(data)));return l
 from h40_track_preview_assets import install as install_track_preview
 install_track_preview(put,gen)
 paints=PaintCatalog(GENERATED/'h40-menus/paints');paint=paints.install(rom,out/'paint')
 import car_ui_assets as c;c.OUT=gen;assets=c.prepare()
 from h40_menu_assets import prepare,MAIN_CURSOR_INKS
 pages=prepare(gen,assets)
 from h40_results_assets import prepare as result_assets,kernels as result_kernels,RESULTS_CURSOR_WHITE,RESULTS_CURSOR_BLUE
 results=result_assets(gen,put,rom,assets)
 import car_showroom_assets as showroom
 # Reserve an upper-bank run for relocatable immutable showroom geometry.
 start,end=max(ranges,key=lambda x:x[1]-x[0]);showroom.ADDRESS=start
 meshes,extents,models=showroom.prepare(gen,assets['cars'],paints,pack_faces=True);blob=(gen/'showroom.bin').read_bytes();reserve(start,start+len(blob));rom[start:start+len(blob)]=blob;payload.append(dict(name='showroom',address=start,bytes=len(blob),allocated_bytes=len(blob),sha256=sha(blob)))
 from h40_accepted_music import load as load_music
 registers, ports, accepted_streams = load_music(ARTIFACTS)
 from h40_music_dictionary import music_word_dictionary
 songs=('TITL','SLCT','OVER','VICT')
 dictionary, indices = music_word_dictionary([accepted_streams[song,'ntsc'] for song in songs])
 dictionary_address=put('music_word_dictionary',dictionary)
 streams=[];gaps=[];values=[]
 for song, words in zip(songs,indices):
  ntsc,pal=(accepted_streams[song,region] for region in ('ntsc','pal'))
  assert 3584 < len(ntsc)==len(pal)<0xffff
  changes=[i for i,(a,b) in enumerate(zip(ntsc,pal)) if a!=b]
  replacements=bytes(pal[i] for i in changes)
  # The final gap lands on the end of the stream, which every refill
  # treats as an exclusive limit. It cannot be interpreted as a patch.
  stops=[0,*changes,len(ntsc)]
  encoded=bytes(b-a for a,b in zip(stops,stops[1:]))
  check=bytearray(ntsc);index=0
  for gap,value in zip(encoded,replacements):
   index+=gap;check[index]=value
  assert index+encoded[-1]==len(ntsc) and check==pal
  streams.append((put(song+'-word-offsets',struct.pack('>'+'H'*len(words),*words)),len(ntsc)))
  gaps.append(put(song+'-pal-gaps',encoded))
  values.append(put(song+'-pal-values',replacements))
 # Use the accepted score and register IDs with the fade-aware transport.
 (gen/'addresses.h').write_text(
  'static const u8 __at (0x0800) music_registers[256]={'+','.join(map(str,registers))+'};\n'
  'static const u8 __at (0x0900) music_ports[256]={'+','.join(map(str,ports))+'};\n')
 assert all(port in (0,2) for port in ports)
 (gen/'addresses.bin').write_bytes(bytes(v for port,reg in zip(ports,registers) for v in (port//2,reg)))
 from build_music_test import z80
 music_image,_=z80(out/'music-driver',gen,fade=True)
 assert music_image[0x800:0xa00]==registers+ports
 music_image=bytes(music_image[:0x1f00]).rstrip(b'\0')
 assert len(music_image)<=0x1e00
 def music_pointers(name,ctype,addresses):
  return f'static const {ctype} *const {name}[]={{'+','.join(f'(const {ctype}*){a:#x}UL' for a in addresses)+'};'
 header=['#define MUSIC_MENU_RAM '+hex(s['editor_workspace']['address'])+'UL',
         '#define MUSIC_PACKED_STREAMS',
         f'#define music_word_pool ((const u8 *){dictionary_address:#x}UL)',
         f'static const u8 music_image[{len(music_image)}]={{'+','.join(map(str,music_image))+'};',
         music_pointers('music_word_indices','u16',[a for a,_ in streams]),
         music_pointers('music_pal_gaps','u8',gaps),music_pointers('music_pal_values','u8',values),
         'static const u32 music_sizes[]={'+','.join(str(b)+'UL'for a,b in streams)+'};']
 (gen/'music_test_assets.h').write_text('\n'.join(header)+'\n')
 h=[]
 def binary(name,path,ctype='u16'):
  a=put(name,path.read_bytes());h.append('#define '+name+' ((const '+ctype+'*)'+hex(a)+'UL)');return a
 for name,file,ctype in [('room_data','room.wzc','u16'),('common_data','car_common_bitmap.wzc','u16')]:binary(name,gen/file,ctype)
 text=(gen/'car-ui.bin').read_bytes();font=(gen/'svp-font.bin').read_bytes();text+=bytes(len(text)&1);address=put('car_text_and_font',text+font,banked=True);h.extend(['#define car_data ((const u8*)'+hex(address)+'UL)','#define ui_font ((const u16*)'+hex(address+len(text))+'UL)']);assert address//0x20000==(address+len(text)+len(font)-1)//0x20000
 def array(typ,name,values):h.append('static const '+typ+' '+name+'[]={'+','.join(map(str,values))+'};')
 # A linear amplitude ramp expressed in the YM2612's 0.75 dB TL steps.
 array('u8','menu_fade_attenuation',
       [round(-20*math.log10((127-i)/127)/.75) for i in range(127)]+[127])
 for name in ('main','opponent'):
  address=put(name+'_fade_effects',(gen/(name+'-fade.bin')).read_bytes(),banked=True)
  h.append(f'#define {name}_fade_effects ((const u16*){address:#x}UL)')
 pal=assets['palette'][:]
 from convert_models import PALETTE
 for i,(r,g,b)in enumerate(PALETTE):pal[i]=(round(b*7/255)<<9)|(round(g*7/255)<<5)|(round(r*7/255)<<1)
 array('u16','ui_palette',pal);array('u16','car_extent',extents);h.append('static const Mesh *const car_mesh[]={'+','.join('(const Mesh*)'+hex(a)+'UL'for a in meshes)+'};')
 for name,key in [('car_text','offset'),('car_text_size','text_bytes'),('car_graph','graph_offset')]:array('u16',name,[c[key]for c in assets['cars']])
 from menu_selector import corner_pixels
 from main_menu_study import tile
 sprite_address=results['static_sprite_address']
 for i,(name,pixels) in enumerate((('ui_corner',corner_pixels()),('ui_corner_alt',corner_pixels(1)))):
  address=sprite_address+(5+i)*32
  assert rom[address:address+32]==tile(pixels)
  h.append(f'#define {name} ((const u16*){address:#x}UL)')
 chrome=json.loads((ARTIFACTS/'delivery/main-menu/car-selection/vga-coun.project.json').read_text())
 n=chrome['cursor_name']&2047
 cursor=bytes.fromhex(''.join(chrome['patterns'][n:n+4]))
 cursor_palette=chrome['palette_bands'][0][48:64]
 assert set(cursor.hex())=={'0','2','3'} and cursor_palette[2]==[7,7,7]
 r,g,b=cursor_palette[3];cursor_blue=(b<<9)|(g<<5)|(r<<1)
 cursor_address=put('shared_ui_cursor',cursor,banked=True)
 main_cursor=bytes.fromhex(cursor.hex().translate(str.maketrans('23',''.join(format(ink,'x') for ink in MAIN_CURSOR_INKS))))
 main_cursor_address=put('main_menu_cursor',main_cursor,banked=True)
 h.append('#define ui_cursor ((const u16*)'+hex(cursor_address)+'UL)')
 h.append('#define ui_main_cursor ((const u16*)'+hex(main_cursor_address)+'UL)')
 h.append('#define ui_selection_cursor ((const u16*)'+hex(sprite_address+32)+'UL)')
 h.append(f'#define MAIN_CURSOR_WHITE {48+MAIN_CURSOR_INKS[0]}')
 h.append(f'#define MAIN_CURSOR_BLUE {48+MAIN_CURSOR_INKS[1]}')
 h.append(f'#define RESULTS_CURSOR_WHITE {48+RESULTS_CURSOR_WHITE}')
 h.append(f'#define RESULTS_CURSOR_BLUE {48+RESULTS_CURSOR_BLUE}')
 for key,value in dict(UI_MANUAL_WORDS=assets['manual_words'],UI_MANUAL_RECTS=assets['manual_rectangles'],ROOM_PATTERNS=assets['room_patterns'],ROOM_WORDS=assets['room_raw_bytes']//2,UI_RECTANGLES=assets['common_rectangles'],UI_COMMON_WORDS=8960,UI_BLUE=assets['blue']).items():h.append('#define '+key+' '+str(value))
 layout=pages['car_layout'];h.extend('#define '+name+' '+str(layout[key])for name,key in [('CAR_UI_STATIC_TILES','static_tiles'),('CAR_UI_DYNAMIC_BASE','dynamic_base'),('CAR_UI_DYNAMIC_STRIDE','dynamic_stride'),('CAR_PATTERN_BASE','car_pattern_base')]);h.append('static const u16 car_ui_spans[]={'+','.join(str(v)for row in layout['spans']for v in row)+'};');h.append('#define CAR_UI_SPANS '+str(len(layout['spans'])))
 (gen/'car_ui_assets.h').write_text('\n'.join(h)+'\n');h=['typedef struct {const u16 *data;u16 words;} MenuAsset;']
 def asset(name):
  addr=put(name,(gen/(name+'.wzc')).read_bytes());return '{(const u16*)'+hex(addr)+'UL,'+str(pages[name]['words'])+'}'
 warning=pages['race_warning']
 from portrait_codec import decode as decode_words, encode as encode_words
 warning_names=(gen/'race-warning.names').read_bytes()
 main_words=pages['main']['words']
 main_raw=decode_words((gen/'main.wzc').read_bytes(),main_words)
 main_patterns, main_sprites=struct.unpack_from('>HH',main_raw)
 map_start=2*(68+main_sprites*4+main_patterns*16)+warning['row']*128
 warning_map=bytearray(main_raw[map_start:map_start+warning['rows']*128])
 assert len(warning_map)==warning['rows']*128
 columns=warning['columns']*2
 assert len(warning_names)==warning['rows']*columns
 for row in range(warning['rows']):
  start=row*128+warning['column']*2
  warning_map[start:start+columns]=warning_names[row*columns:(row+1)*columns]
 warning_raw=(gen/'race-warning.tiles').read_bytes()+warning_map+(gen/'race-warning-choice.names').read_bytes()
 warning_packed=encode_words(warning_raw)
 assert decode_words(warning_packed,len(warning_raw)//2)==warning_raw
 assert pages['main']['words']<=0x8000 and 0x8000+len(warning_raw)//2<=0x9000
 warning_address=put('race_warning_art',warning_packed)
 h.append(f'#define RACE_WARNING_ART ((const u16*){warning_address:#x}UL)')
 h.append(f'#define RACE_WARNING_ART_WORDS {len(warning_raw)//2}')
 if warning['tail_count']:binary('race_warning_sat',gen/'race-warning.sat')
 array('u16','race_warning_bounds',[v for row in warning['bounds'] for v in row])
 for key in ('row','column','rows','columns','tile_base','tile_bytes','tail_count','choice_row','choice_rows'):
  h.append('#define RACE_WARNING_'+key.upper()+' '+str(warning[key]))
 from h40_intro_assets import install as install_intro
 intro=install_intro(put,gen)
 from h40_intro_studio_assets import install as install_studio
 studio=install_studio(put,gen,paints.mapping)
 from h40_completion_art import install as install_completion
 h.extend(install_completion(put))
 opponent_layout=pages['opponent_layout']
 for key,value in zip(('X','Y','WIDTH','HEIGHT'),opponent_layout['portrait_cells']):
  h.append(f'#define OP_PORTRAIT_{key} {value}')
 corner_width,corner_height=opponent_layout['corner_size']
 corner_art=(gen/'opponent_portrait_corners.bin').read_bytes()
 corner_address=put('opponent_portrait_corners',corner_art,banked=True)
 h.extend([f'#define OP_CORNER_WIDTH {corner_width}',f'#define OP_CORNER_HEIGHT {corner_height}',
           f'#define OP_CORNER_VRAM {opponent_layout["corner_tile_base"]*32:#x}U',
           f'#define OP_CORNER_BYTES {len(corner_art)}',
           f'#define OP_CORNER_ART ((const u16 *){corner_address:#x}UL)'])
 def words(values):return '{'+','.join(map(str,values))+'}'
 corners=','.join('{'+','.join(words(plane) for plane in opponent)+'}' for opponent in opponent_layout['corner_names'])
 h.append('static const u16 opponent_corner_names[6][2][OP_CORNER_WIDTH*OP_CORNER_HEIGHT]={'+corners+'};')
 h.append('static const MenuAsset main_asset='+asset('main')+';');h.append('static const MenuAsset opponent_common='+asset('opponent_common')+';');h.append('static const MenuAsset opponent_history='+asset('opponent_history')+';');h.append('#define OP_COMMON_TILES '+str(pages['opponent_layout']['common_tiles']));h.append('#define OP_DATA_WORD '+str(pages['opponent_layout']['data_word']));h.append('#define OP_HISTORY_WORDS '+str(pages['opponent_layout']['history_words']));h.append('#define OP_BANK_STRIDE '+str(pages['opponent_layout']['bank_stride']));h.append('static const u16 opponent_a_spans[]={'+','.join(str(v)for row in pages['opponent_layout']['a_spans']for v in row)+'};');h.append('#define OP_A_SPANS '+str(len(pages['opponent_layout']['a_spans'])))
 h.append('static const MenuAsset opponent_assets[]={'+','.join(asset('opponent'+str(i))for i in range(7))+'};');h.append('static const MenuAsset portrait_assets[]={'+','.join(asset('portrait'+str(i))for i in range(1,7))+'};');h.append('static const MenuAsset curtain_asset='+asset('curtain')+';');h.append('static const MenuAsset transmission_asset='+asset('transmission')+';');h.append('static const MenuAsset car_static_config='+asset('car_static_config')+';');h.append('static const u16 transmission_names[]={'+','.join(str(v)for row in pages['transmission']['names']for v in row)+'};')
 a=put('oproom',(gen/'oproom.wzc').read_bytes());h.extend(['#define oproom_data ((const u16*)'+hex(a)+'UL)','#define OPROOM_PATTERNS '+str(pages['oproom']['patterns']),'#define OPROOM_WORDS '+str(pages['oproom']['words'])])
 for name,data in [('portrait_sat',pages['portraits'][0]['sprites']),('curtain_sat',pages['curtain']['sat'])]:h.append('static const u16 '+name+'[]={'+','.join(str(v)for row in data for v in row)+'};')
 from menu_layouts import display_buttons,result_buttons
 for name,kind in [('main_bounds','main-menu'),('car_bounds','car-selection')]:h.append('static const u16 '+name+'[]={'+','.join(str(b[k])for b in display_buttons(kind)for k in ['left','right','top','bottom'])+'};')
 for form,name in [(0,'results_bounds'),(1,'result_action_bounds'),(2,'result_trial_bounds')]:h.append('static const u16 '+name+'[]={'+','.join(str(b[k])for b in result_buttons(form)for k in ['left','right','top','bottom'])+'};')
 h.append('static const u16 opponent_bounds[]={'+','.join(str(v)for i in range(5)for v in [21+56*i,75+56*i,190,208])+'};');(gen/'h40_menu_assets.h').write_text('\n'.join(h)+'\n')
 assembly=gen/'car-ui.svp';assembly.write_text((ROOT/'src/svp/car_ui.svp').read_text()+'\nui_helpers_end:\n dw 0000\n'+(ROOT/'src/svp/car_showroom.svp').read_text()+'\nshowroom_helpers_end:\n dw 0000\n'+(ROOT/'src/svp/menu_prepare.svp').read_text());r=run([SSP_ASSEMBLER,assembly,out/'car-ui.bin'],capture_output=True,text=True);assert 'Application error'not in r.stdout;labels={n:int(a,16)for n,a in re.findall(r'(?m)^(\w+) -> ([0-9a-fA-F]+)$',r.stdout)};b=(out/'car-ui.bin').read_bytes();rom[0x2000:labels['ui_helpers_end']*2]=b[0x2000:labels['ui_helpers_end']*2];rom[0x3000:0x3800]=b[:2048];rom[0x4000:labels['showroom_helpers_end']*2]=b[0x4000:labels['showroom_helpers_end']*2];assert labels['menu_prepare_end']*2<=0x6800;rom[0x6200:labels['menu_prepare_end']*2]=b[0x6200:labels['menu_prepare_end']*2]
 patch=gen/'editor-select.svp';patch.write_text('org 0000\n ld a, e800\n ld B[fd], a\n ld a, 0007\n');run([SSP_ASSEMBLER,patch,out/'editor-select.bin'],capture_output=True);needle=(out/'editor-select.bin').read_bytes();at=next(i for i in range(0x800,0x1e00)if rom[i:i+len(needle)]==needle);patch.write_text('org 0000\n call always, 3000\n');run([SSP_ASSEMBLER,patch,out/'overlay-call.bin'],capture_output=True);call=(out/'overlay-call.bin').read_bytes();assert len(call)==4;rom[at+len(needle)-4:at+len(needle)]=call
 kernels=result_kernels(gen,out,rom,results['atlas_address'])
 overlay=gen/'menu-overlay.svp';overlay.write_text((ROOT/'src/svp/menu_overlay.svp').read_text());rr=run([SSP_ASSEMBLER,overlay,out/'menu-overlay.bin'],capture_output=True,text=True);assert 'Application error'not in rr.stdout;overlay_end=int(re.search(r'menu_overlay_end -> ([0-9a-fA-F]+)',rr.stdout)[1],16)*2;assert overlay_end<=0x6080;rom[0x6000:overlay_end]=(out/'menu-overlay.bin').read_bytes()[0x6000:overlay_end];assert not any(rom[0x1e52:0x1e54]);struct.pack_into('>H',rom,0x1e52,1024)
 link=gen/'menu.ld';link.write_text('OUTPUT_ARCH(m68k)\nENTRY(car_ui_menu)\nSECTIONS { .text '+hex(cpu_base)+' : { *(.text*) *(.rodata*) } .results_data '+hex(s['editor_workspace']['address']+10000)+' : AT(LOADADDR(.text)+SIZEOF(.text)) { __results_data_start = .; *results.o(.data*) . = ALIGN(2); __results_data_end = .; } __results_data_load = LOADADDR(.results_data); .results_bss (NOLOAD) : { __results_bss_start = .; *results.o(.bss*) *results.o(COMMON) . = ALIGN(2); __results_bss_end = .; } .data : { *(.data*) } .bss : { *(.bss*) *(COMMON) } /DISCARD/ : { *(.comment*) *(.eh_frame*) } }\nASSERT(SIZEOF(.text)+SIZEOF(.results_data)<='+str(cpu_bytes)+',"Menu CPU allocation exceeded")\nASSERT(__results_bss_end<='+hex(s['editor_workspace']['address']+16384)+',"Results exceed shared workspace")\nASSERT(SIZEOF(.data)==0,"No unowned initialized globals")\nASSERT(SIZEOF(.bss)==0,"Use bounded workspace")\n')
 opts=[PREFIX+'gcc','-m68000','-mshort','-Os','-fwrapv','-ffreestanding','-fno-builtin','-fno-strict-aliasing','-fomit-frame-pointer','-nostdlib','-Wall','-Isrc','-I'+str(gen),'-DH40_MENU_FRONTEND','-DCAR_UI_BAKED=0','-Wl,-T,'+str(link)+',--build-id=none,-Map='+str(out/'menu.map')]
 for name,old in [('original_audio_init','audio_init'),('original_audio_mute','audio_mute'),('original_audio_reset','audio_reset'),('original_audio_submit','audio_submit'),*[(n,n)for n in ['menu_active','menu_track_index','menu_car_index','menu_opponent_index','editor_custom_active','menu_state','editor_run','editor_options_run','editor_race_track_source','results_score_load','results_score_save','editor_name_input','editor_direction_repeat','editor_name_mouse','save_name_valid','editor_directory_begin','editor_directory_prefetch','editor_preview_directory','editor_preview_track','editor_preview_select','editor_preview_best','h40_preview_cell','h40_preview_sky','editor_advances','editor_glyph_index','editor_glyph_rows','h40_opponent_pending','h40_complete_opponent','replay_play_input_irq','replay_record_count','h40_studio_countach','h40_studio_render','menu_fade_run','editor_prompt_widths','editor_decoded_mask_words']]]:opts+=['-Wl,--defsym='+name+'='+hex(s[old]['address'])]
 for name,address in [('car_ui_game_vblank',s['video_vblank']['address']),('menu_irq_cursor',s['editor_workspace']['address']+4096),('menu_irq_remaining',s['editor_workspace']['address']+4100),('menu_mouse_irq_due',s['editor_workspace']['address']+4102)]:opts+=['-Wl,--defsym='+name+'='+hex(address)]
 run([PREFIX+'gcc','-m68000','-mshort','-Os','-fwrapv','-ffreestanding','-fno-builtin','-fno-strict-aliasing','-fomit-frame-pointer','-Wall','-Isrc','-I'+str(gen),'-DH40_RESULTS','-DPORTRAIT_AUTOTEST=0','-c','src/portrait_test.c','-o',out/'results.o'])
 run([*opts,out/'results.o','src/portrait_irq.S','src/car_ui_test.c','src/car_ui_irq.S','src/h40_menu_irq.S','src/h40_results_irq.S','src/mouse_fast.S','src/pad.c','src/mouse.c','src/ui_input.c','src/runtime.c','-lgcc','-o',out/'menu.elf']);run([PREFIX+'objcopy','-O','binary',out/'menu.elf',out/'menu.cpu']);code=(out/'menu.cpu').read_bytes();rom[cpu_base:cpu_base+len(code)]=code;sy=symbols(out/'menu.elf');sy.update({v[2]:dict(address=int(v[0],16),bytes=0)for line in subprocess.check_output([PREFIX+'nm','--defined-only',out/'menu.elf'],text=True).splitlines()if len(v:=line.split())==3 and v[2].startswith('__results_')})
 assert not any(rom[cursor_link:cursor_link+18])
 struct.pack_into('>IIIHI',rom,cursor_link,cursor_address,sy['menu_mouse_poll_cursor']['address'],sy['ui_input_cursor_update']['address'],cursor_blue,s['h40_ui_debug']['address'])
 entry=s['menu_choose']['address']
 assert rom[entry:entry+6]==bytes.fromhex('4afc4afc4afc'), 'H40 menu patch point unavailable'
 rom[entry:entry+6]=bytes.fromhex('4ef9')+struct.pack('>I',sy['car_ui_menu']['address']);struct.pack_into('>I',rom,0x78,sy['car_ui_vblank_isr']['address']);struct.pack_into('>I',rom,0x70,sy['menu_hblank_isr']['address']);rom[0x120:0x150]=b'STUNTS SVP SHARED H40 MENUS'.ljust(48,b' ');struct.pack_into('>H',rom,0x18e,sum(v[0]for v in struct.iter_unpack('>H',rom[0x200:]))&65535);(out/'stunts-svp-h40-menus.bin').write_bytes(rom)
 # Return unused gaps around the fixed low-bank codec kernels.
 for gap_start,gap_end in [(0x8000+kernels['loader']['handler_bytes'],0x9000),(0xa800,0xaa00),(0xaa00+kernels['decode']['handler_bytes'],0xb000),(0xb000+kernels['plan']['handler_bytes'],0xb400),(0xb400+kernels['blocks']['handler_bytes'],0xb800)]:
  if gap_start<gap_end:assert not any(rom[gap_start:gap_end]);ranges.append((gap_start,gap_end))
 # Return reserved slack to the ledger, counting actual helper/code footprints.
 for l,r in [(0x2000+len(b[0x2000:labels['ui_helpers_end']*2]),0x3000),(0x3800,0x3800),(labels['showroom_helpers_end']*2,0x4800),(0x4800+paint['helper_bytes'],0x5000),(0x5000+paint['table_bytes'],0x6000),(overlay_end,0x6080),(labels['menu_prepare_end']*2,0x6800),(0xb800+kernels['prepare']['handler_bytes'],0x10000),(cpu_base+len(code),cpu_base+cpu_bytes)]:
  if l<r:ranges.append((l,r))
 report=dict(format='h40-shared-menus-v1',source_tree_sha256=source_tree_sha256(),rom_sha256=sha(rom),rom_bytes=len(rom),cpu_code_bytes=len(code),menu_prepare_svp_bytes=labels['menu_prepare_end']*2-0x6200,workspace_bytes=struct.unpack_from('>H',code,sy['car_ui_workspace_bytes']['address']-cpu_base)[0],persistent_state_bytes=s['menu_state']['bytes'],cpu_address=cpu_base,results_workspace_end=sy['__results_bss_end']['address']-s['editor_workspace']['address'],results=results,result_kernels=kernels,paint=paint,intro=intro,intro_studio=studio,assets=payload,pages=pages,showroom=models,free_ranges=[dict(start=a,end_exclusive=b,bytes=b-a)for a,b in sorted(ranges)],remaining_linkable_bytes=sum(b-a for a,b in ranges),symbols={n:v['address']for n,v in sy.items()},game_symbols={n:v['address']for n,v in s.items()if n in ['menu_state','editor_workspace','gameconfig','state','editor_custom_active','menu_track_index','menu_car_index','menu_opponent_index','editor_frames','simulation_ticks','z80_sound_image']})
 (out/'build.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:report[k]for k in ['rom_sha256','rom_bytes','cpu_code_bytes','remaining_linkable_bytes','paint']},indent=2))
if __name__=='__main__':main()
