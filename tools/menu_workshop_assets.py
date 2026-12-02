"""Lossless editable H40 project validation, VDP packing and budget analysis."""
import io,json,math,re,struct,zipfile
import numpy as np
from portrait_codec import encode,decode,pack
from main_menu_study import tile,untile,flip,FLIPS,row_pack,row_unpack
from capture_policy import require_source
from menu_selector import corner_pixels,corner_positions,policy as selector_policy,applies_to
from menu_layouts import display_buttons,result_buttons
FORMAT='stunts-menu-workshop-v1'

def validate(project):
 assert isinstance(project,dict)and project.get('format')==FORMAT,'Unknown project format'
 for k in ['menu_id','variant']:assert isinstance(project.get(k),str)and re.fullmatch('[a-z0-9_-]{1,64}',project[k]),'Invalid project identity'
 assert [project.get(k)for k in ['width','height','map_width','map_height']]==[320,224,64,32],'Expected H40 320x224 and 64x32 maps'
 assert type(project.get('vscroll'))is int and 0<=project['vscroll']<=32,'Invalid V-scroll'
 assert type(project.get('shadow_highlight'))is bool
 patterns=project.get('patterns');assert isinstance(patterns,list)and 1<=len(patterns)<=2048
 for p in patterns:assert isinstance(p,str)and re.fullmatch('[0-9a-fA-F]{64}',p),'Invalid 4bpp pattern'
 assert bytes.fromhex(patterns[0])==bytes(32),'Pattern zero must remain transparent'
 maps=project.get('maps');assert isinstance(maps,list)and len(maps)==2
 for plane in maps:
  assert isinstance(plane,list)and len(plane)==2048
  assert all(type(v)is int and 0<=v<=65535 and(v&2047)<len(patterns)for v in plane),'Invalid map reference'
 pals=project.get('palette_bands');assert isinstance(pals,list)and len(pals)==16
 for pal in pals:
  assert isinstance(pal,list)and len(pal)==64
  for c in pal:assert isinstance(c,list)and len(c)==3 and all(type(v)is int and 0<=v<=7 for v in c),'Invalid RGB3 colour'
  assert pal[0]==[0,0,0],'Backdrop must remain black'
 mask=project.get('operator_mask');assert isinstance(mask,str)and len(mask)==71680 and re.fullmatch('[0ef]*',mask),'Invalid per-pixel operator mask'
 for k,n in [('corner_name',1),('cursor_name',4)]:assert type(project.get(k))is int and 0<=project[k]<=65535 and(project[k]&2047)+n<=len(patterns),'Invalid UI sprite pattern'
 assert type(project.get('selection',0))is int and 0<=project.get('selection',0)<5
 if 'output_rgb_levels' in project:
  lut=project['output_rgb_levels'];assert isinstance(lut,list)and len(lut)==3 and all(isinstance(row,list)and len(row)==15 and all(type(v)is int and 0<=v<=255 for v in row)for row in lut),'Invalid display colour profile'
 return project

def unpack(project):
 validate(project);patterns=[bytes.fromhex(p)for p in project['patterns']];maps=np.array(project['maps'],np.uint16).reshape(2,32,64);palettes=np.array(project['palette_bands'],np.int16)
 raw=np.frombuffer(bytes.fromhex(project['operator_mask']),np.uint8);mask=np.stack((raw>>4,raw&15),-1).reshape(224,320)
 return patterns,maps,palettes,mask

def composite(project):
 patterns,maps,palettes,mask=unpack(project);indices=np.zeros((224,320),np.uint8);levels=np.zeros((224,320),np.uint8)
 for y in range(224):
  sy=(y+project['vscroll'])&255;ty,iy=divmod(sy,8)
  for tx in range(40):
   na,nb=[int(maps[p,ty,tx])for p in range(2)];a,b=[flip(untile(patterns[n&2047]),n&0x1800)[iy]for n in [na,nb]]
   # The high-priority plane wins when opaque, otherwise normal A-over-B.
   choose_a=(a!=0)&(((na&0x8000)!=0)|((nb&0x8000)==0)|(b==0))
   colours=np.where(choose_a,(na>>13&3)*16+a,np.where(b!=0,(nb>>13&3)*16+b,0));indices[y,tx*8:tx*8+8]=colours
   levels[y,tx*8:tx*8+8]=1 if not project['shadow_highlight']or(na|nb)&0x8000 else 0
 if project['shadow_highlight']:
  levels[mask==15]=0;levels[mask==14]=np.minimum(2,levels[mask==14]+1)
 out=np.zeros((224,320,3),np.uint8)
 for y in range(224):
  pal=palettes[((y+project['vscroll'])&255)//16];base=pal[indices[y]];v=np.where((levels[y]==0)[:,None],base,np.where((levels[y]==1)[:,None],base*2,base+7))
  if 'output_rgb_levels' in project:
   lut=np.array(project['output_rgb_levels'],np.uint8);out[y]=np.stack([lut[c,v[:,c]]for c in range(3)],axis=1)
  else:out[y]=np.rint(v*255/14).astype(np.uint8)
 return out,indices

def compile_project(project):
 original,maps,palettes,mask=unpack(project);pool=[bytes(32)];lookup={bytes(32):0};new_maps=np.zeros_like(maps)
 def canonical(raw):
  a=untile(raw);data,flags=min((tile(flip(a,f)),f)for f in FLIPS)
  if data not in lookup:lookup[data]=len(pool);pool.append(data)
  return lookup[data]|flags
 for p in range(2):
  for y in range(32):
   for x in range(64):
    old=int(maps[p,y,x]);new_maps[p,y,x]=canonical(original[old&2047])^(old&0x1800)|(old&0xe000)
 chunks={}
 def sprite(a):
  data,flags=min((b''.join(tile(flip(a,f)[y:y+8,x:x+8])for x in range(0,a.shape[1],8)for y in range(0,a.shape[0],8)),f)for f in FLIPS)
  if data not in chunks:
   if len(data)==32 and data in lookup:chunks[data]=lookup[data]
   else:chunks[data]=len(pool);pool.extend(data[i:i+32]for i in range(0,len(data),32))
  return chunks[data]|flags
 # Shared menu chrome is upgraded independently of saved artwork patterns.
 if applies_to(project['menu_id']):
  corner=canonical(tile(corner_pixels()))|0xe000
  corner_alt=canonical(tile(corner_pixels(1)))|0xe000
 else:
  corner=canonical(original[project['corner_name']&2047])^(project['corner_name']&0x1800)|(project['corner_name']&0xe000)
  corner_alt=corner
 cursor=np.zeros((16,16),np.uint8);base=project['cursor_name']&2047
 for x in range(2):
  for y in range(2):cursor[y*8:y*8+8,x*8:x*8+8]=untile(original[base+x*2+y])
 cursor=flip(cursor,project['cursor_name']&0x1800);cursor_name=sprite(cursor)|(project['cursor_name']&0xe000)
 sprites=[]
 # The mask is pixel precise. Only its padded pattern storage has 8px units;
 # display positions include the fine-scroll offset and need not be multiples of 8.
 if project['shadow_highlight']:
  for by in range(-project['vscroll'],224,32):
   for bx in range(0,320,32):
    a=np.zeros((32,32),np.uint8);t=max(0,by);b=min(224,by+32)
    if b>t:a[t-by:b-by]=mask[t:b,bx:bx+32]
    ys,xs=np.where(a)
    if not len(xs):continue
    l,r=int(xs.min()//8*8),int(xs.max()//8*8+8);top,bottom=int(ys.min()//8*8),int(ys.max()//8*8+8);p=a[top:bottom,l:r]
    sprites.append(dict(x=bx+l,y=by+top,w=r-l,h=bottom-top,name=sprite(p)|0xe000))
 counts=[];pixels=[]
 for y in range(224):
  active=[s for s in sprites if s['y']<=y<s['y']+s['h']];counts.append(len(active)+3);pixels.append(sum(s['w']for s in active)+32)
 errors=[]
 if project['menu_id']=='car-selection':
  if np.any(maps[0]):errors.append('Plane A is reserved for the runtime 3D car renderer')
  visible=maps[1][(maps[1]&2047)!=0]
  if np.any((visible>>13&3)==0):errors.append('Background tiles cannot use renderer palette 0')
  if np.any(visible&0x8000):errors.append('Background priority must stay below the car renderer')
  if project['shadow_highlight']or mask.any():errors.append('Car selection must keep shadow/highlight disabled')
  if np.any(palettes!=palettes[0]):errors.append('Car selection uses stable palettes without raster changes')
 if project['menu_id']=='results':
  if np.any(maps[0]):errors.append('Plane A belongs to the live accepted portrait')
  visible=maps[1][(maps[1]&2047)!=0]
  if np.any((visible>>13&3)!=3)or np.any(visible&0x8000):errors.append('Result UI uses normal-priority palette bank 3 only')
  if project['shadow_highlight']or mask.any():errors.append('Result UI cannot alter the accepted portrait palette/effect schedule')
  if np.any(palettes!=palettes[0]):errors.append('Result UI palette is stable; live portrait raster bands are separate')
 if len(pool)>1536:errors.append(f'{len(pool)} patterns exceed the 1536-pattern / 48 KiB region')
 if len(sprites)+5>80:errors.append(f'{len(sprites)+5} sprites exceed H40 total limit 80')
 if max(counts)>20:errors.append(f'{max(counts)} sprites exceed H40 scanline limit 20')
 if max(pixels)>320:errors.append(f'{max(pixels)} sprite pixels exceed H40 scanline limit 320')
 if not project['shadow_highlight']and mask.any():errors.append('Enable shadow/highlight to use operator-mask pixels')
 if np.any(palettes[:,48:]!=palettes[0,48:]):errors.append('Common UI palette bank 3 changes between raster bands')
 patches=[];_,indices=composite(project)
 for band in range(1,16):
  changed=np.where(np.any(palettes[band]!=palettes[band-1],axis=1))[0]
  if not len(changed):continue
  first,last=int(changed[0]),int(changed[-1]);start=min(first,(first//16)*16+12);display_y=band*16-project['vscroll']
  if not 0<display_y<224:continue
  if first//16!=last//16 or last-start>=4 or first%16==0:errors.append(f'Raster boundary at line {display_y} needs more than one four-colour window');continue
  if np.any(palettes[band,start]!=palettes[band-1,start])and np.any(indices[display_y-1]==start):errors.append(f'Line {display_y-1} uses CRAM {start}, reserved for early IRQ4 write')
  values=[int(b<<9|g<<5|r<<1)for r,g,b in palettes[band,start:start+4]];patches.extend([display_y,start,4,*values])
 pattern_bytes=b''.join(pool);sat=[]
 if project['menu_id']=='results':
  form=project.get('metadata',{}).get('results',{}).get('form');buttons=result_buttons(2 if form=='trial'else 1 if form=='actions'else 0);bounds=buttons[min(project.get('selection',0),len(buttons)-1)]
 elif project['menu_id']=='intro':bounds=None
 else:bounds=display_buttons(project['menu_id'])[project.get('selection',0)]
 ui=[dict(x=-128,y=-128,w=16,h=16,name=cursor_name,kind='cursor-hidden')]
 if bounds is not None:ui.extend(dict(x=x,y=y,w=8,h=8,name=corner^f,kind='selector')for x,y,f in corner_positions(bounds))
 all_sprites=ui+[dict(s,kind='operator')for s in sprites]
 for i,s in enumerate(all_sprites):sat.extend([s['y']+128,((s['w']//8-1)<<10)|((s['h']//8-1)<<8)|(i+1 if i+1<len(all_sprites)else 0),s['name'],s['x']+128])
 palette_words=[int(b<<9|g<<5|r<<1)for r,g,b in palettes[0]]
 header=pack([0x4d57,1,len(pool),len(all_sprites),len(patches)//7,project['vscroll'],corner,cursor_name,1 if project['shadow_highlight']else 0,40,32,corner_alt,0,0,0,0]);tail=new_maps.astype('>u2').tobytes()+pack(sat)+pack(palette_words)+pack(patches);raw=header+pattern_bytes+tail;packed=encode(raw);assert decode(packed,len(raw)//2)==raw
 rows=row_pack(pattern_bytes);rowraw=header+rows+tail;rowpacked=encode(rowraw);assert decode(rowpacked,len(rowraw)//2)==rowraw and row_unpack(rows,len(pool))==pattern_bytes
 # Verify canonical remapping and contiguous sprite repacking preserve every pixel.
 mapped=dict(project,patterns=[p.hex()for p in pool],maps=new_maps.reshape(2,-1).astype(int).tolist(),corner_name=int(corner),cursor_name=int(cursor_name),corner_alt_name=int(corner_alt))
 if len(pool)<=2048:assert np.array_equal(composite(project)[0],composite(mapped)[0])
 report=dict(valid=not errors,errors=errors,source_pattern_count=len(original),deduplicated_pattern_count=len(pool),pattern_bytes=len(pattern_bytes),pattern_capacity_bytes=49152,operator_sprites=len(sprites),total_sprites_with_selector_and_cursor=len(sprites)+5,max_sprites_per_line=max(counts),max_sprite_pixels_per_line=max(pixels),raw_bytes=len(raw),word_expanded_bytes=len(raw),row_word_expanded_bytes=len(rowraw),word_codec_bytes=len(packed),row_word_codec_bytes=len(rowpacked),smallest_payload_bytes=min(len(packed),len(rowpacked)),pixel_exact=len(pool)<=2048,scope=('Editable result UI only; live portrait/quote/stat fields are separate and require linked ROM qualification. 'if project['menu_id']=='results'else '')+'Offline VDP asset packing and bounds. No linked decoder code size or live IRQ timing claim.')
 selector={**selector_policy(),'enabled':applies_to(project['menu_id']),'corner_names':[int(corner),int(corner_alt)],'sprite_indices':[1,2,3,4]}
 files={'selector.json':(json.dumps(selector,indent=2)+'\n').encode(),'patterns.bin':pattern_bytes,'plane-a.map':new_maps[0].astype('>u2').tobytes(),'plane-b.map':new_maps[1].astype('>u2').tobytes(),'scene.raw':raw,'scene.word-codec':packed,'scene.row-word-codec':rowpacked,'sprites.json':(json.dumps(all_sprites,indent=2)+'\n').encode(),'report.json':(json.dumps(report,indent=2)+'\n').encode(),'project.json':(json.dumps(project,separators=(',',':'))+'\n').encode()}
 return report,files

def export_zip(project):
 report,files=compile_project(project)
 if not report['valid']:return report,None
 require_source('project-renderer')
 from PIL import Image
 output=io.BytesIO();Image.fromarray(composite(project)[0]).save(output,format='PNG');files['preview.png']=output.getvalue();archive=io.BytesIO()
 with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED)as z:
  for name,raw in files.items():z.writestr(name,raw)
 return report,archive.getvalue()
