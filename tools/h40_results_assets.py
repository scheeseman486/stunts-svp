"""Link accepted IRQ4 block clips with shared H40 UI colours and live stats."""
import copy,hashlib,json,struct,re,subprocess,zipfile
from collections import Counter
from pathlib import Path
import numpy as np
from PIL import Image
from project_paths import ROOT
from portrait_codec import encode,pack,decode
from tile_row_codec import encode as rows_encode
from main_menu_study import tile,untile,flip,FLIPS
from build_resources import command
from project_paths import SSP_ASSEMBLER
SOURCE=ROOT/'assets/menu/results'
STATS_BASE=0xb400
STATS_TILES=300
RESULTS_CURSOR_WHITE=14
RESULTS_CURSOR_BLUE=15

def prepare(gen,put,rom,car):
 from results_workshop import base_projects,indexed,dialogue,UI
 manifest=json.loads((SOURCE/'manifest.json').read_text())
 for name,digest in manifest['files'].items():
  path=SOURCE/name
  # The release builder reconstructs runtime inputs and omits the old reference
  # UI atlases. Check those atlases as well whenever present in a workshop.
  if path.name in ('sprites.raw','ui.raw','ui.ids') and not path.is_file():continue
  assert hashlib.sha256(path.read_bytes()).hexdigest()==digest,name
 cat=json.loads((SOURCE/'catalog.json').read_text());assert cat['block_profile']=='looser-4x4-mse0.5-peak2';scenes=base_projects(car);texts=dialogue()
 rank=copy.deepcopy(scenes[-1]);rank['id']='ranking';scenes.append(rank)
 components=[indexed(json.loads((UI/('controls-'+form+'.project.json')).read_text()))for form in ['continue','actions','trial']]
 cursor_inks=(RESULTS_CURSOR_WHITE,RESULTS_CURSOR_BLUE)
 assert all(not np.isin(component,cursor_inks).any() for component in components)
 rank_actions=components[1].copy()
 rank_actions[190:206,10:70]=11
 from portrait_study import load,resources
 from oracle import CARS
 collections,_,fonts,_=load();widths,glyphs=fonts['FONTDEF']
 with zipfile.ZipFile(ROOT/'DOS/STUNTS11.zip') as archive:
  names=[dict(resources(archive.read(f'CAR{car}.RES')))for car in CARS]
 for y,line in ((190,'View'),(198,'Eval')):
  x=40-sum(widths[ord(c)]for c in line)//2
  for c in line:
   for row,bits in enumerate(glyphs[ord(c)]):
    for bit in range(8):
     if bits&(128>>bit):rank_actions[y+row,x+bit]=13
   x+=widths[ord(c)]
 sprite_project=json.loads((ROOT/'artifacts/delivery/main-menu/car-selection/vga-coun.project.json').read_text());cursor=sprite_project['cursor_name']&2047
 cursor_patterns=sprite_project['patterns'][cursor:cursor+4]
 assert set(''.join(cursor_patterns))=={'0','2','3'}
 inks=str.maketrans('23',f'{RESULTS_CURSOR_WHITE:x}{RESULTS_CURSOR_BLUE:x}')
 sprite_pool=[bytes(32)]+[bytes.fromhex(pattern.translate(inks)) for pattern in cursor_patterns]
 from menu_selector import corner_pixels
 sprite_pool.extend([tile(corner_pixels()),tile(corner_pixels(1))])
 from ui_prompt_art import prompt_art
 prompt_widths,prompt_glyphs=fonts['FONTN']
 assert len(sprite_pool)==7
 for raw in prompt_art(prompt_glyphs,prompt_widths,2,13,('SAVE','CANCEL')).values():
  sprite_pool.extend(raw[i:i+32] for i in range(0,len(raw),32))
 sprite_lookup={v:i for i,v in enumerate(sprite_pool)}
 atlas=[bytes(32)];lookup={bytes(32):0};freq=Counter();prepared=[]
 for s in scenes:
  p=json.loads((UI/(('neutral' if s['id']=='ranking' else s['id'])+'.project.json')).read_text());background=indexed(p);palette=[int(b<<9|g<<5|r<<1)for r,g,b in p['palette_bands'][0][32:]]
  assert palette[16:]==car['palette'][48:64],'Result UI must retain the shared menu palette'
  assert not np.isin(background,cursor_inks).any(), 'Results must reserve their cursor inks'
  palette[16+RESULTS_CURSOR_WHITE]=palette[18]
  palette[16+RESULTS_CURSOR_BLUE]=palette[19]
  if s['view']:assert not background[s['y']:s['y']+s['h'],s['x']:s['x']+s['w']].any(),'Live portrait area cannot contain baked UI pixels'
  forms=[];edges=[];static=[bytes(32)];local={bytes(32):0};quote_columns=(s['tx']-8)//8 if s['view']or s['id']=='ranking' else 0;quote_tiles=quote_columns*12
  if s['view']:
   for y in range(s['ty'],s['ty']+s['th'],8):
    for x in range(s['tx'],s['tx']+s['tw'],8):
     a=background[y:y+8,x:x+8];raw,flags=min((tile(flip(a,f)),f)for f in FLIPS)
     if not any(raw):continue
     if raw not in sprite_lookup:sprite_lookup[raw]=len(sprite_pool);sprite_pool.append(raw)
     edges.append([128+y,0,sprite_lookup[raw]|flags|0xe000,128+x])
  assert len(edges)+5<=80 and len(sprite_pool)<=57,(s['id'],len(edges),len(sprite_pool))
  for form,component in enumerate(components):
   if form==2 and s['view']:component=components[1]
   pixels=background.copy();pixels[186:210,3:318]=component[186:210,3:318]
   if s['id']=='ranking':
    if form==1:pixels[186:210,3:318]=rank_actions[186:210,3:318]
    # The ranking borrows EGA family colours from palette 2. Preserve the
    # bevel rows but map the interior gray and grayscale steps across.
    greys=np.array([0,1,15,1,15,8,8,8,8,8,8,7,6,1,1,1],np.uint8)
    pixels[16:112,8:312]=greys[pixels[16:112,8:312]]
   quote_raw=b''.join(tile(pixels[y:y+8,x:x+8])for y in range(16,112,8)for x in range(8,s['tx'],8))if quote_tiles else b''
   stats_raw=b''.join(tile(pixels[y:y+8,x:x+8])for y in range(112,192,8)for x in range(40,280,8))
   maps=np.zeros((2,32,64),np.uint16)
   for y in range(28):
    for x in range(40):
     if 14<=y<24 and 5<=x<35 or quote_tiles and 2<=y<14 and 1<=x<1+quote_columns:continue
     if s['view']and s['tx']<=x*8<s['tx']+s['tw']and s['ty']<=y*8<s['ty']+s['th']:continue
     a=pixels[y*8:y*8+8,x*8:x*8+8];raw,flags=min((tile(flip(a,f)),f)for f in FLIPS)
     if raw not in local:local[raw]=len(static);static.append(raw)
     maps[1,y,x]=0x6000|local[raw]|flags
   forms.append(dict(maps=maps,quote=quote_raw,stats=stats_raw))
  assert forms[0]['quote']==forms[1]['quote'] and forms[0]['stats'][:270*32]==forms[1]['stats'][:270*32]
  quote_base=len(static);stats_base=quote_base+quote_tiles;total=stats_base+300;assert total<=1008
  for data in forms:
   for y in range(12):
    for x in range(quote_columns):data['maps'][1,y+2,x+1]=(0x4000 if s['id']=='ranking' else 0x6000)|quote_base+y*quote_columns+x
   for y in range(10):
    for x in range(30):data['maps'][1,y+14,x+5]=0x6000|stats_base+y*30+x
  ids=[]
  for raw in static:
   if raw not in lookup:lookup[raw]=len(atlas);atlas.append(raw)
   ids.append(lookup[raw]);freq[lookup[raw]]+=1
  ids.extend(0x5000+i*16 for i in range(quote_tiles));ids.extend(0xb400+i*16 for i in range(300))
  sat=[0]*20
  for i,row in enumerate(edges):sat.extend([row[0],i+6 if i+1<len(edges)else 0,row[2],row[3]])
  sat += [0]*(320-len(sat))
  for data in forms:data['packed']=encode(data['maps'].astype('>u2').tobytes()+pack(sat))
  s.update(ui_patterns=total,ui_words=total*16+4416,ui_palette=palette,status_sprite=len(edges),stats_local_base=stats_base,quote_local_base=quote_base,quote_columns=quote_columns)
  prepared.append((s,forms,pack(ids)))
 assert len(atlas)<4096 and len(sprite_pool)<=57
 offsets,data=rows_encode([list(struct.unpack('>16H',v))for v in atlas]);atlas_blob=pack([i+len(offsets)for i in offsets]+data)
 atlas_at=put('results_ui_atlas',atlas_blob,banked=True,alignment=0x20000)
 common=sorted(sorted(freq,key=lambda k:(-freq[k],k))[:112]);common.extend([0]*(112-len(common)))
 sprite_count=len(sprite_pool);cache_count=1522+57-sprite_count-((0x8000-0x0c00)-(0x7000-0x6000))//32
 headers=['#define PORTRAIT_SPRITES '+str(sprite_count),'#define PORTRAIT_CACHE '+str(cache_count),'#define PORTRAIT_COMMON 112','#define PORTRAIT_SCENES '+str(len(prepared)),'#define PORTRAIT_OPPONENTS 6'];stored={}
 def plain(name,raw,banked=False):
  key=(bytes(raw),banked)
  if key not in stored:stored[key]=put(name,raw,banked=banked)
  return '(const u16*)'+hex(stored[key])+'UL'
 arrays={}
 def array(typ,name,values):
  key=(typ,tuple(values))
  original=arrays.setdefault(key,name)
  if original==name:headers.append('static const '+typ+' '+name+'[]={'+','.join(map(str,values))+'};')
  else:headers.append('#define '+name+' '+original)
  return name
 for key,label in [('gnam','results_rank_car_names'),('gsna','results_rank_car_short')]:
  headers.append('static const char *const '+label+'[]={'+','.join(json.dumps(car[key].split(b'\0')[0].decode('ascii'))for car in names)+'};')
 headers.append('static const char *const results_rank_opponents[]={'+','.join(json.dumps(collections[f'OPP{i}.PRE']['enam'].split(b'\0')[0].decode('ascii'))for i in range(1,7))+'};')
 # The Window plane holds the alternate results header and first button.
 # The mutable interior already uses the same compressed ranking background.
 rank_bg=indexed(json.loads((UI/'neutral.project.json').read_text()))
 rank_body=greys[rank_bg[16:112,8:312]]
 frame_tiles=[bytes(32)]
 def window_name(raw):
  if raw not in frame_tiles:frame_tiles.append(raw)
  return 0xe000|(0x5c00//32+frame_tiles.index(raw))
 edge_names=[]
 for y in range(14):
  for x in range(40):
   if y>=2 and 1<=x<39:continue
   edge_names.append(window_name(tile(rank_bg[y*8:y*8+8,x*8:x*8+8])))
 array('u16','rank_window_edges',edge_names)
 array('u16','rank_window_button',[window_name(tile(rank_actions[y*8:y*8+8,x*8:x*8+8])) for y in range(23,27) for x in range(10)])
 paper=[tile(rank_body[y:y+8,:8]) for y in (0,88)]
 assert all(tile(rank_body[y:y+8,x:x+8])==paper[y==88] for y in range(0,96,8) for x in range(0,304,8))
 array('u16','rank_window_paper',[(window_name(t)&2047)|0xc000 for t in paper])
 assert len(frame_tiles)<=32
 headers.append('static const u16 *const rank_window_frame='+plain('rank_window_frame',b''.join(frame_tiles),True)+';')
 headers.append('#define RANK_WINDOW_FRAME_BYTES '+str(len(frame_tiles)*32))
 sprites=b''.join(sprite_pool)
 sprite_address=put('results_sprites',sprites,banked=True)
 headers.append(f'static const u16 *const portrait_sprites=(const u16*){sprite_address:#x}UL;')
 headers.append('static const u16 *const portrait_common='+plain('results_common',b''.join(atlas[i]for i in common),True)+',*const portrait_common_ids='+plain('results_common_ids',pack(common),True)+';')
 cache=np.zeros(0xfc10-0xc800,np.uint16);cache[:2048]=65535;cache[0xec10-0xc800:0xf410-0xc800]=64;cache[0xf410-0xc800:]=65535;common_slots=[];free=0
 for phase in range(2):
  for slot in range(sprite_count,2048):
   address=slot*32;fragment=False;usable=address<0x0c00 or 0x6000<=address<0x7000 or 0x9000<=address<0xa000 or 0xb000<=address<0xc000 or 0xd000<=address<0xe000 or 0xf000<=address<0xf800 or 0xfa80<=address<0xfc00 or address>=0xfc20
   if any(lo<=address<lo+4096 for lo in [0x8000,0xa000,0xc000,0xe000]):offset=address&4095;usable=offset>=28*128 or offset&127==96;fragment=offset<28*128
   if usable and fragment==bool(phase):
    if fragment and len(common_slots)<112:cache[slot]=common[len(common_slots)];cache[0xec10-0xc800+slot]=48;common_slots.append(slot)
    else:cache[0xec10-0xc800+slot]=0;free+=1
 assert free==cache_count and len(common_slots)==112
 initial=encode(cache.astype('>u2').tobytes());headers.append('static const u16 *const portrait_cache_initial='+plain('results_cache_initial',initial)+';');headers.append('#define PORTRAIT_CACHE_INITIAL_PACKED '+str(len(initial)//2));array('u16','portrait_common_slots',common_slots)
 # Compact identities leave disjoint domains for UI ROM tiles, canonical
 # portrait tiles, the temporary quote buffer and the retained statistics.
 clip_ids=set()
 for s in cat['scenes']:
  raw=(SOURCE/s['id']/'clip-4.ids').read_bytes();clip_ids.update(struct.unpack('>'+str(len(raw)//2)+'H',raw))
 global_ids={ident:0 if ident==0 else 0x1000+n for n,ident in enumerate(sorted(clip_ids))};assert max(global_ids.values())<0x5000
 rows=[];records=[];control_ptrs=[];control_sizes=[];stats_ptrs=[];stats_sizes=[];alt_ptrs=[];alt_sizes=[];quote_ptrs=[];quote_sizes=[]
 for n,(s,forms,ids)in enumerate(prepared):
  static=plain('results_ui_'+s['id'],forms[0]['packed'])
  strips=[encode(v['maps'][:,23:27,:40].astype('>u2').tobytes())for v in forms]
  control_ptrs.append('{'+','.join(plain('results_controls_'+s['id']+'_'+str(f),raw)for f,raw in enumerate(strips))+'}');control_sizes.append('{'+','.join(str(len(raw)//2)for raw in strips)+'}')
  stats=encode(forms[0]['stats']);alternates=[encode(v['stats'][270*32:])for v in forms[1:]];quote=encode(forms[0]['quote'])if forms[0]['quote']else b''
  stats_ptrs.append(plain('results_stats_'+s['id'],stats));stats_sizes.append(len(stats)//2);alt_ptrs.append('{'+','.join(plain('results_stats_alternate_'+s['id']+'_'+str(f),raw)for f,raw in enumerate(alternates))+'}');alt_sizes.append('{'+','.join(str(len(raw)//2)for raw in alternates)+'}')
  quote_ptrs.append(plain('results_quote_'+s['id'],quote)if quote else'0');quote_sizes.append(len(quote)//2)
  id_ptr=plain('results_ui_ids_'+s['id'],ids,True);upal=array('u16','results_palette_'+str(n),s['ui_palette']);seq=array('u16','results_sequence_'+str(n),s['sequence']);source=SOURCE/s['id'];v=s['variants'][0]
  if s['view']:
   assert 0x5000+v['words']+16<=0xb400
   data_ptr=plain('results_maps_'+s['id'],(source/'clip-4.maps.wzc').read_bytes());oldids=struct.unpack('>'+str(v['patterns'])+'H',(source/'clip-4.ids').read_bytes());gids=[global_ids[i]for i in oldids];meta=encode(pack([gids[0]]+[(b-a)&65535 for a,b in zip(gids,gids[1:])])+(source/'clip-4.masks').read_bytes());meta_ptr=plain('results_meta_'+s['id'],meta)
   pal=array('u16','results_bands_'+str(n),v['palette_patches']);poses=[]
   for i,p in enumerate(v['blocks']):poses.append('{'+','.join([plain('results_pose_'+s['id']+'_'+str(i),(source/(p['tag']+'.wzc')).read_bytes()),str(p['packed_words']),str(p['words'])])+'}')
   name='results_poses_'+str(n);headers.append('static const PortraitPose '+name+'[]={'+','.join(poses)+'};');flags=v['key']|(0x8000 if v['key_raw']else 0)|(0x4000 if v['intro']else 0)|(0x2000 if v['intro_raw']and v['intro']else 0)
   clip='{'+','.join([data_ptr,str(v['packed_words']),str(v['words']),str(v['patterns']),str(v['poses']),str(len(v['palettes'])),pal,meta_ptr,'0',str(len(meta)//2),name,str(flags)])+'}'
  else:pal=array('u16','results_bands_'+str(n),[0]*32);clip='{0,0,0,0,1,1,'+pal+',0,0,0,0,0}'
  name='results_clip_'+str(n);headers.append('static const PortraitClip '+name+'[]={'+clip+'};')
  rows.append('{'+','.join([static,str(len(forms[0]['packed'])//2),str(s['ui_words']),str(s['ui_patterns']),'0',upal,seq,str(len(s['sequence'])),*[str(s[k])for k in ['tx','ty','tw','th']],str(s['x']),'32768','49152',str(s['status_sprite']),name,id_ptr])+'}')
  records.append({k:s[k]for k in ['id','opponent','view','ui_patterns','stats_local_base','quote_local_base','quote_columns','sequence','tx','ty','tw','th','x','y','w','h','status_sprite']})
 headers.extend(['static const u16 portrait_budgets[]={4};','static const PortraitScene portrait_scenes[]={'+','.join(rows)+'};'])
 headers.extend(['static const u16 *const results_control_maps[][3]={'+','.join(control_ptrs)+'};','static const u16 results_control_words[][3]={'+','.join(control_sizes)+'};'])
 for name,values in [('results_stats',stats_ptrs),('results_quote_background',quote_ptrs)]:headers.append('static const u16 *const '+name+'[]={'+','.join(values)+'};')
 for name,values in [('results_stats_words',stats_sizes),('results_quote_words',quote_sizes)]:array('u16',name,values)
 headers.append('static const u16 *const results_stats_alternate[][2]={'+','.join(alt_ptrs)+'};');headers.append('static const u16 results_stats_alternate_words[][2]={'+','.join(alt_sizes)+'};')
 array('u16','results_quote_columns',[s['quote_columns']for s,_,_ in prepared]);array('u16','results_quote_base',[s['quote_local_base']for s,_,_ in prepared]);array('u16','results_stats_base',[s['stats_local_base']for s,_,_ in prepared])
 # All 3 opening, 4 outcome and 3 closing choices are stored once as text.
 quoted=[]
 for opponent in range(1,7):
  outcomes=[]
  for prefix in ['d','v']:
   fields=[]
   for segment,count in [(1,3),(2,4),(3,3)]:fields.append('{'+','.join(json.dumps(texts[str(opponent)][prefix+str(segment)+chr(97+i)])for i in range(count))+(''if count==4 else',0')+'}')
   outcomes.append('{'+','.join(fields)+'}')
  quoted.append('{'+','.join(outcomes)+'}')
 headers.append('static const char *const results_dialogue[6][2][3][4]={'+','.join(quoted)+'};');headers.append('static const char *const results_neutral[]={'+','.join(json.dumps(texts[str(i)]['d4a'])for i in range(1,7))+'};')
 (gen/'portrait_assets.h').write_text('\n'.join(headers)+'\n')
 return dict(profile=cat['block_profile'],mode='IRQ4',atlas_address=atlas_at,atlas_patterns=len(atlas),common_patterns=112,scenes=records,static_sprite_address=sprite_address,static_sprite_patterns=sprite_count,used_sprite_patterns=sprite_count,cache_patterns=cache_count,stats_dram_word=0xb400,stats_tiles=300,accepted_streams_byte_exact=True,quote_ink='black',stats_origin=[40,112],stats_size=[240,80],stats_font='FONTDEF',stats_baseline_y=119,stats_line_height=10,continue_bounds=[128,199,186,209],action_bounds=[[4,75,186,209],[84,155,186,209],[164,235,186,209],[244,315,186,209]],captured_selectors_removed=True,panel_side_bevels_preserved=True,dialogue_combinations=432,reduced_action_bounds=[[48,119,186,209],[128,199,186,209],[208,279,186,209]],ui_source_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in UI.glob('*.project.json')},accepted_source_manifest_sha256=hashlib.sha256((SOURCE/'manifest.json').read_bytes()).hexdigest())

def kernels(gen,out,rom,atlas_address):
 reader=(ROOT/'src/svp/portrait_ui.svp').read_text().replace('0801',f'{0x0800+(atlas_address>>17):04x}')
 reader=reader.replace('ui_tile_decode:\n','ui_tile_decode:\n    cmpi a, 5000\n    bra n=0, @results_ui_dram\n')
 direct='''\nresults_ui_dram:
    ld ext6, a
    ld ext6, 0818
    ld -, ext0
    ld a, 0010
    ld B[23], a
results_ui_copy:
    ld a, ext0
    ld ext4, a
    ld r4, 23
    ld a, (r4)
    subi 01
    ld (r4), a
    bra z=0, @results_ui_copy
    ret
'''
 source=(ROOT/'src/svp/portrait_decode.svp').read_text().replace('# INCLUDE_PORTRAIT_UI',reader).replace('bra z=0, 0500','bra z=0, 4000')
 hot,cache=source.split('org 1400',1);begin=hot.index('    ld ext6, fc10',hot.index('    bra z=0, 4000'));end=hot.index('finish:',begin);ph=hot[:begin]+'gather:\n    bra always, @error\ngather_tile:\n    bra always, @error\n'+hot[end:];reset=cache.index('reset_cache:');predict=cache.index('predict:');commit=cache.index('commit:')
 planner=ph+cache[:reset]+cache[predict:commit]+'plan_hot_end:\n    bra always, @plan_hot_end\norg 5800\n'+cache[reset:predict]+cache[commit:]+direct
 decoder=source.replace('org 1400','org 5500').replace('bra z=0, @gather\n','bra z=0, 5c00\n')+direct+'\nresults_decode_handler_end:\n dw 0000\n'+(ROOT/'src/svp/results_prepare.svp').read_text()
 block=(ROOT/'src/svp/portrait_blocks.svp').read_text().replace('# INCLUDE_PORTRAIT_UI',reader).replace('bra z=0, 0500','bra z=0, 4000').replace('org 2c00','org 5a00')+direct
 loader=(ROOT/'src/svp/portrait_overlay.svp').read_text().replace('org 0500','org 4000').replace('    ld x, a','    cmpi 00\n    bra z=1, @results_return\n    ld x, a',1)+'''
results_return:
    ld a, ffff
    ld B[ff], a
    ld a, 0000
    ld B[f0], a
    ld ext6, f910
    ld ext6, 0018
    ld ext4, -
    ld ext4, 0000
    ld st, 0000
    ld r4, 00
    ld ext3, (r4)
    bra always, 0420
'''
 records={}
 for name,text,image,handler in [('decode',decoder,0x9000,0xaa00),('plan',planner,0x9800,0xb000),('blocks',block,0xa000,0xb400),('loader',loader,None,0x8000)]:
  path=gen/('results-'+name+'.svp');path.write_text(text);dest=out/('results-'+name+'.bin');r=subprocess.run(command([SSP_ASSEMBLER,path,dest]),check=True,capture_output=True,text=True);assert 'Application error'not in r.stdout,r.stdout
  labels={n:int(a,16)for n,a in re.findall(r'(?m)^(\w+) -> ([0-9a-fA-F]+)$',r.stdout)};data=dest.read_bytes()
  if name=='decode':
   prepare_end=labels['results_prepare_end']*2;assert prepare_end<=0xc000
   assert not any(rom[0xb800:prepare_end]);rom[0xb800:prepare_end]=data[0xb800:prepare_end]
   records['prepare']=dict(handler=0xb800,handler_bytes=prepare_end-0xb800)
   data=data[:labels['results_decode_handler_end']*2]
  if image is not None:
   last=labels['error_halt'if name=='decode'else'plan_hot_end'if name=='plan'else'block_error_halt']+2;assert last<=1024,(name,last);rom[image:image+2048]=data[:2048].ljust(2048,b'\0');records[name]=dict(iram_words=last,image=image,handler=handler,handler_bytes=len(data)-handler)
  else:records[name]=dict(handler=handler,handler_bytes=len(data)-handler)
  assert not any(rom[handler:len(data)]);rom[handler:len(data)]=data[handler:]
  assert len(data)<(0x9000 if name=='loader'else 0xb000 if name=='decode'else 0xb400 if name=='plan'else 0xb800),(name,len(data))
 return records
