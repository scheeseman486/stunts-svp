#!/usr/bin/env python3
"""Original DOS main-menu extraction and bounded H40 colour/storage mockups.

Software VDP composition only: no ROM build, SSP execution or IRQ timing claim.
All image creation/capture uses the explicit game-content privacy gate.
"""
import argparse,hashlib,itertools,json,math,struct,subprocess,zipfile,shutil
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
from build_resources import apply,command
from capture_policy import run_capture,require_source
from project_paths import ROOT,GENERATED,ARTIFACTS
from inspect_assets import resources
from export_cockpits import decode as shape
from portrait_codec import encode,decode,pack
from menu_selector import corner_pixels,corner_positions,policy as selector_policy

GEN=GENERATED/'menu-mockups/main-menu'
OUT=ARTIFACTS/'delivery/main-menu'
EVIDENCE=ARTIFACTS/'evidence/main-menu-mockup'
from menu_layouts import MAIN_DOS_BUTTONS as BUTTONS
MODES=[('coherent-sh','Consistent colours + continuous S/H masks',2,False,True,True),('coherent','Consistent colours / fixed 30-colour artwork',2,False,False,False),('one-plane','One plane / fixed palettes',1,False,False,False),('two-plane','Two planes / fixed palettes',2,False,False,False),('raster','Two planes / four palette writes per band',2,True,False,False),('sh-priority','Raster + tile-priority shadow',2,True,True,False),('sh-operators','Raster + shadow/highlight sprite masks',2,True,True,True)]
SHA=lambda b:hashlib.sha256(b).hexdigest()
FLIPS=(0,0x800,0x1000,0x1800)

def tile(a):
 a=np.asarray(a,np.uint8).ravel();return ((a[::2]<<4)|a[1::2]).tobytes()
def untile(b):
 a=np.frombuffer(b,np.uint8);return np.stack((a>>4,a&15),-1).reshape(8,8)
def flip(a,f):
 if f&0x800:a=a[:,::-1]
 if f&0x1000:a=a[::-1]
 return a

def extract():
 GEN.mkdir(parents=True,exist_ok=True);collections={};inputs={}
 with zipfile.ZipFile(ROOT/'DOS/STUNTS11.zip')as archive:
  for name in ['SDMSEL.PVS','SDMAIN.PVS']:
   raw=archive.read(name);p=GEN/name;p.write_bytes(raw);dest=p.with_suffix('.vsh')
   subprocess.run(command([ROOT/'third_party/stunpack/src/stunpack','-q','-f','dsi',p,dest]),check=True)
   decoded=dest.read_bytes();collections[name]=dict(resources(decoded));inputs[name]=dict(packed_bytes=len(raw),unpacked_bytes=len(decoded),sha256=SHA(raw),resources={k:len(v)for k,v in collections[name].items()})
 screen=shape(collections['SDMSEL.PVS']['scrn']);assert (screen['width'],screen['height'],screen['layout'])==(320,200,0)
 pal6=np.frombuffer(collections['SDMAIN.PVS']['!pal'][16:],np.uint8).reshape(256,3);assert pal6.max()<=63
 rgb=np.rint(pal6[screen['pixels']].astype(float)*255/63).astype(np.uint8)
 im=Image.fromarray(screen['pixels'],'P');im.putpalette(np.rint(pal6.astype(float)*255/63).astype(np.uint8).ravel().tolist());im.save(OUT/'dos-indexed.png')
 Image.fromarray(rgb).save(OUT/'dos-original-bitmap.png')
 # Four pixels of whole-plane V-scroll preserve exact +12 DOS positioning while
 # every stored tile, including the new single-pattern border, stays aligned.
 canvas=np.zeros((256,320,3),np.uint8);canvas[24:208,8:312]=rgb[8:192,8:312]
 art=np.zeros((256,320),bool);art[24:208,8:312]=True
 hazard=np.fromfunction(lambda y,x:((x-y)%8)<4,(8,8),dtype=int)
 for y in range(2,27):
  for x in range(40):
   if y in [2,26]or x in [0,39]:canvas[y*8:y*8+8,x*8:x*8+8]=np.where(hazard[:,:,None],[255,255,0],[0,0,0])
 Image.fromarray(canvas[4:228]).save(OUT/'dos-cropped-new-border.png')
 common=[(0,0,0),(7,7,7),tuple(np.rint(pal6[1].astype(float)*7/63).astype(int)),(7,7,0)]
 for c in np.rint(pal6[:16].astype(float)*7/63).astype(int):
  c=tuple(c)
  if c not in common:common.append(c)
 common=common[:13];assert len(common)==13 and common[2]!=(0,0,0)
 cursor_mask=shape(collections['SDMAIN.PVS']['mmou'])['pixels'];cursor_rgb=shape(collections['SDMAIN.PVS']['smou'])['pixels'];cursor=np.zeros((16,16),np.uint8);cursor[:10]=np.where(cursor_mask==255,0,np.where(cursor_rgb==15,2,3))
 corner=corner_pixels()
 colours,colour_ids=np.unique(canvas.reshape(-1,3),axis=0,return_inverse=True);colour_ids=colour_ids.reshape(256,320);weights=np.bincount(colour_ids[art],minlength=len(colours)).astype(float)
 manifest=dict(archive_sha256=SHA((ROOT/'DOS/STUNTS11.zip').read_bytes()),inputs=inputs,screen=dict(resource='SDMSEL.PVS:scrn',format='320x200 byte-per-pixel VGA indexed bitmap; 16-byte shape header',raw_pixel_bytes=64000,shape_bytes=64016,palette='SDMAIN.PVS:!pal',palette_entries=256,palette_bits_per_channel=6,used_indices=int(len(np.unique(screen['pixels']))),distinct_rgb_colours=int(len(np.unique(rgb.reshape(-1,3),axis=0)))),border=dict(cropped_source_rectangle=[8,8,312,192],new_pattern_pixels=[8,8],repeat_cells=126,stored_frame_rectangle=[0,16,320,216],display_frame_rectangle=[0,12,320,212],vsram_scroll_a=4,vsram_scroll_b=4,original_interior_positions_preserved=True),common_palette_rgb3=np.asarray(common).astype(int).tolist())
 return canvas,art,hazard,cursor,corner,colours.astype(float),colour_ids,weights,np.array(common),manifest

def emit_rgb(cram):
 # Normalized linear 15-level S/H model: shadow c, normal 2c, highlight c+7.
 return np.stack((cram,cram*2,cram+7),axis=1)*255/14

def train(colours,weights,common,sh,operators,count=45,use_common=True):
 candidates=np.array(list(itertools.product(range(8),repeat=3)),np.int16)
 levels=[0,1,2]if operators else[0,1]if sh else[1]
 distance=((colours[:,None,None,:]-emit_rgb(candidates)[None,:,levels,:])**2).sum(-1).min(-1)
 fixed=((colours[:,None,None,:]-emit_rgb(common if use_common else np.zeros((1,3)))[None,:,levels,:])**2).sum(-1).min((1,2));best=fixed.copy();selected=[]
 for _ in range(count):
  costs=(np.minimum(best[:,None],distance)*weights[:,None]).sum(0)
  if selected:costs[selected]=np.inf
  pick=int(costs.argmin());selected.append(pick);best=np.minimum(best,distance[:,pick])
 # Keep similar hues together; two planes can choose the best pair of banks in
 # each cell, while the fourth bank retains the common UI colours throughout.
 from colorsys import rgb_to_hsv
 selected.sort(key=lambda i:(round(rgb_to_hsv(*candidates[i])[0]*8),sum(candidates[i]),tuple(candidates[i])))
 result=np.zeros((64,3),np.int16)
 for n,i in enumerate(selected):result[(n//15)*16+n%15+1]=candidates[i]
 result[49:62]=common
 return result,candidates,distance,levels

def palette_bands(colours,ids,art,weights,common,raster,sh,operators):
 # Hold the CRAM plan constant across the three raster comparisons so added
 # S/H choices cannot make their normal-colour control worse.
 initial,candidates,distance,levels=train(colours,weights,common,False,False);palettes=[initial];updates={}
 codes=[b*16+s for b in range(4)for s in range(1,14 if b==3 else 16)]+[0]
 for y in range(16,256,16):
  old=palettes[-1];counts=np.bincount(ids[y:y+16][art[y:y+16]],minlength=len(colours)).astype(float)
  if not raster or not counts.any():palettes.append(old.copy());continue
  d=((colours[:,None,None,:]-emit_rgb(old)[None,:,levels,:])**2).sum(-1).min(-1)
  bestcost=float((d[:,codes].min(1)*counts).sum());winner=old.copy();window=None
  for bank in range(3):
   for slot in range(1,13):
    cells=list(range(bank*16+slot,bank*16+slot+4));keep=[c for c in codes if c not in cells];nearest=d[:,keep].min(1);trial=old.copy()
    for cell in cells:
     costs=(np.minimum(nearest[:,None],distance)*counts[:,None]).sum(0);pick=int(costs.argmin());trial[cell]=candidates[pick];nearest=np.minimum(nearest,distance[:,pick])
    cost=float((nearest*counts).sum())
    if cost<bestcost-1e-8:bestcost=cost;winner=trial;window=cells
  palettes.append(winner)
  if window is not None:
   updates[y]=dict(source_y=y,display_y=y-4,first=window[0],count=4,values=winner[window].tolist(),reserved_previous_row=bool(np.any(winner[window[0]]!=old[window[0]])))
 return np.array(palettes),updates

def solve_tile(cost,src,pairs,sh,operators,forbidden=None):
 winner=None
 for pair in pairs:
  codes=[0]+[b*16+s for b in pair for s in range(1,14 if b==3 else 16)]
  for base in ([0,1]if sh else[1]):
   levels=([0,1,2]if base==1 else[0,1])if operators else[base]
   d=cost[src.ravel()][:,codes][:,:,levels].copy()
   if forbidden is not None and forbidden in codes:d[-8:,codes.index(forbidden),:]=1e12
   # Avoid spending a sprite mask on imperceptible improvements.
   d+=np.array([25 if l!=base else 0 for l in levels])[None,None,:]if operators else 0
   choices=d.reshape(64,-1).argmin(1);score=float(d.reshape(64,-1)[np.arange(64),choices].sum())
   if winner is None or score<winner['score']-1e-7:
    ix=np.array(codes,np.uint8)[choices//len(levels)].reshape(8,8);intensity=np.array(levels,np.uint8)[choices%len(levels)].reshape(8,8)
    err=float(cost[src,ix,intensity].sum());op=np.where(intensity==base,0,np.where(intensity==0,15,14)).astype(np.uint8)
    winner=dict(score=score,error=err,pair=pair,base=base,indices=ix,intensity=intensity,mask=op)
 return winner

def row_pack(data):
 values=np.frombuffer(data,'>u2').reshape(-1,16);result=[]
 for a in values:
  history=[0,0];mask=0;literal=[]
  for i,value in enumerate(a):
   value=int(value)
   if value!=history[i&1]:mask|=0x8000>>i;literal.append(value);history[i&1]=value
  result.extend([mask,*literal])
 return pack(result)
def row_unpack(data,count):
 a=list(np.frombuffer(data,'>u2'));at=0;out=[]
 for _ in range(count):
  mask=int(a[at]);at+=1;history=[0,0]
  for i in range(16):
   if mask&(0x8000>>i):history[i&1]=int(a[at]);at+=1
   out.append(history[i&1])
 assert at==len(a);return pack(out)

def coherent_effects(ids,art,palette,colours,base_tiles):
 # Keep the normal-colour solution intact. Add a globally chosen S/H result
 # only to complete four-connected regions of one original colour. A sprite
 # allocation boundary is never allowed to split a flat source region.
 codes=[0]+[b*16+i for b in (0,1)for i in range(1,16)]
 emissions=emit_rgb(palette);cost=((colours[:,None,None,:]-emissions[None,:,:,:])**2).sum(-1)
 normal=np.array(codes)[cost[:,codes,1].argmin(1)]
 alternatives=cost[:,codes,:].reshape(len(colours),-1).argmin(1)
 chosen=np.array(codes)[alternatives//3];levels=alternatives%3
 gains=cost[np.arange(len(colours)),normal,1]-cost[np.arange(len(colours)),chosen,levels]
 visited=np.zeros(art.shape,bool);components=[]
 for y,x in zip(*np.where(art)):
  if visited[y,x]:continue
  colour=ids[y,x];visited[y,x]=True
  if levels[colour]==1 or gains[colour]<=25:continue
  todo=[(int(y),int(x))];pixels=[]
  while todo:
   cy,cx=todo.pop();pixels.append((cy,cx))
   for ny,nx in ((cy-1,cx),(cy+1,cx),(cy,cx-1),(cy,cx+1)):
    if 0<=ny<256 and 0<=nx<320 and art[ny,nx]and not visited[ny,nx]and ids[ny,nx]==colour:
     visited[ny,nx]=True;todo.append((ny,nx))
  boxes={}
  for cy,cx in pixels:
   key=(cy//32*32,cx//32*32);ty,tx=cy//8,cx//8
   a=boxes.get(key,(tx,ty,tx,ty));boxes[key]=(min(a[0],tx),min(a[1],ty),max(a[2],tx),max(a[3],ty))
  size=sum((r-l+1)*(b-t+1)*32 for l,t,r,b in boxes.values())
  gain=float(gains[colour]*len(pixels))
  if gain>100:components.append((gain/size,gain,int(colour),pixels,boxes))
 allocated={};accepted=[]
 for _,gain,colour,pixels,boxes in sorted(components,key=lambda c:(c[0],c[1]),reverse=True):
  trial=allocated.copy()
  for key,(l,t,r,b)in boxes.items():
   a=trial.get(key,(l,t,r,b));trial[key]=(min(a[0],l),min(a[1],t),max(a[2],r),max(a[3],b))
  if len(trial)>20 or sum((r-l+1)*(b-t+1)*32 for l,t,r,b in trial.values())>8192:continue
  if any(sum((r-l+1)*8 for (by,bx),(l,t,r,b)in trial.items()if by==row)>256 for row in range(0,256,32)):continue
  allocated=trial;accepted.append((colour,pixels))
 indices=normal[ids].astype(np.uint8);intensity=np.ones(ids.shape,np.uint8);mask=np.zeros(ids.shape,np.uint8)
 for colour,pixels in accepted:
  yy,xx=np.array(pixels).T;indices[yy,xx]=chosen[colour];intensity[yy,xx]=levels[colour];mask[yy,xx]=15 if levels[colour]==0 else 14
 full={}
 for (ty,tx),baseline in base_tiles.items():
  sl=np.s_[ty*8:ty*8+8,tx*8:tx*8+8];full[(ty,tx)]={**baseline,'indices':indices[sl],'intensity':intensity[sl],'mask':mask[sl]}
 return full,set(allocated)

def make_mode(config,source,art,hazard,cursor,corner,colours,ids,weights,common):
 ident,label,planes,raster,sh,operators=config
 print('Converting',ident,flush=True)
 coherent=ident in ('coherent','coherent-sh')
 if coherent:
  # One global source-colour mapping. Both planes use the same two banks in
  # every tile, so a colour cannot change merely because its neighbours do.
  initial,_,_,_=train(colours,weights,common,False,False,count=30,use_common=False)
  palettes=np.repeat(initial[None,:,:],16,axis=0);updates={}
 else:palettes,updates=palette_bands(colours,ids,art,weights,common,raster,sh,operators)
 pairs=[(0,1)]if coherent else list(itertools.combinations(range(4),planes));base_tiles={};full_tiles={}
 for ty in range(3,26):
  band=ty//2;pal=palettes[band];cost=((colours[:,None,None,:]-emit_rgb(pal)[None,:,:,:])**2).sum(-1)
  forbidden=updates.get((band+1)*16);forbidden=forbidden['first']if forbidden and forbidden['reserved_previous_row']and ty%2 else None
  for tx in range(1,39):
   patch=ids[ty*8:ty*8+8,tx*8:tx*8+8]
   baseline=solve_tile(cost,patch,pairs,sh and not coherent,False,forbidden);base_tiles[(ty,tx)]=baseline
   if operators and not coherent:full_tiles[(ty,tx)]=solve_tile(cost,patch,pairs,sh,True,forbidden)
 selected=set()
 if coherent and operators:full_tiles,selected=coherent_effects(ids,art,palettes[0],colours,base_tiles)
 if operators and not coherent:
  candidates=[]
  for by in range(0,256,32):
   for bx in range(0,320,32):
    cells=[(ty,tx)for ty in range(by//8,by//8+4)for tx in range(bx//8,bx//8+4)if(ty,tx)in base_tiles]
    gain=sum(base_tiles[c]['score']-full_tiles[c]['score']for c in cells)
    a=np.zeros((32,32),np.uint8)
    for c in cells:a[(c[0]*8-by):(c[0]*8-by+8),(c[1]*8-bx):(c[1]*8-bx+8)]=full_tiles[c]['mask']
    ys,xs=np.where(a)
    if gain>100 and len(xs):
     cost=(xs.max()//8-xs.min()//8+1)*(ys.max()//8-ys.min()//8+1)*32
     candidates.append((gain/float(cost),gain,int(cost),by,bx))
  spent=0;rows={}
  for _,gain,cost,by,bx in sorted(candidates,reverse=True):
   if len(selected)<20 and rows.get(by,0)<8 and spent+cost<=8192:
    selected.add((by,bx));spent+=cost;rows[by]=rows.get(by,0)+1
 pool=[bytes(32)];lookup={bytes(32):0};maps=np.zeros((2,32,64),np.uint16);desired=np.zeros((256,320,3),np.float64);mask=np.zeros((256,320),np.uint8)
 def add(a):
  raw,f=min((tile(flip(a,f)),f)for f in FLIPS)
  if raw not in lookup:lookup[raw]=len(pool);pool.append(raw)
  return lookup[raw]|f
 hazard_pixels=np.where(hazard,4,1).astype(np.uint8);hazard_name=add(hazard_pixels)|0xe000
 border_cells=[]
 for ty in range(2,27):
  for tx in range(40):
   if ty in [2,26]or tx in [0,39]:maps[0,ty,tx]=hazard_name;border_cells.append((ty,tx));desired[ty*8:ty*8+8,tx*8:tx*8+8]=np.where(hazard[:,:,None],[255,255,0],[0,0,0])
 for (ty,tx),baseline in base_tiles.items():
  s=full_tiles[(ty,tx)]if(ty//4*32,tx//4*32)in selected else baseline
  ix=s['indices'];priority=0x8000 if not sh or s['base']==1 else 0
  for plane,bank in enumerate(s['pair']):
   pixels=np.where((ix//16==bank)&(ix%16!=0),ix%16,0).astype(np.uint8);maps[plane,ty,tx]=add(pixels)|(bank<<13)|priority
  y,x=ty*8,tx*8;desired[y:y+8,x:x+8]=emit_rgb(palettes[ty//2])[ix,s['intensity']];mask[y:y+8,x:x+8]=s['mask']
 # Contiguous, column-major sprite pattern runs, with whole-sprite flip sharing.
 chunks={};sprites=[]
 def sprite_patterns(pixels):
  variants=[]
  for flags in FLIPS:
   a=flip(pixels,flags);raw=b''.join(tile(a[y:y+8,x:x+8])for x in range(0,a.shape[1],8)for y in range(0,a.shape[0],8));variants.append((raw,flags))
  raw,f=min(variants)
  if raw not in chunks:
   # Reuse an existing exact pattern for 8x8 components, including the border.
   if len(raw)==32 and raw in lookup:chunks[raw]=lookup[raw]
   else:chunks[raw]=len(pool);pool.extend(raw[i:i+32]for i in range(0,len(raw),32))
  return chunks[raw]|f
 corner_name=sprite_patterns(corner)|0xe000;corner_alt_name=sprite_patterns(corner_pixels(1))|0xe000;cursor_name=sprite_patterns(cursor)|0xe000
 for by,bx in sorted(selected):
  a=mask[by:by+32,bx:bx+32];ys,xs=np.where(a)
  if not len(xs):continue
  l,r=int(xs.min()//8*8),int(xs.max()//8*8+8);t,b=int(ys.min()//8*8),int(ys.max()//8*8+8)
  p=a[t:b,l:r];sprites.append(dict(x=bx+l,y=by+t-4,w=r-l,h=b-t,name=sprite_patterns(p)|0xe000))
 # Independently render the stored maps and SAT-shaped sprite descriptors.
 rendered=np.zeros((256,320,3),float);bgindices=np.zeros((256,320),np.uint8);intensities=np.full((256,320),1 if not sh else 0,np.uint8)
 for ty in range(32):
  for tx in range(40):
   codes=[int(maps[p,ty,tx])for p in range(2)];tiles=[flip(untile(pool[c&2047]),c&0x1800)for c in codes]
   a,b=tiles;indices=np.where(a!=0,(codes[0]>>13&3)*16+a,np.where(b!=0,(codes[1]>>13&3)*16+b,0)).astype(np.uint8)
   mode=1 if not sh or(codes[0]|codes[1])&0x8000 else 0
   bgindices[ty*8:ty*8+8,tx*8:tx*8+8]=indices;intensities[ty*8:ty*8+8,tx*8:tx*8+8]=mode
 if sh:
  for s in sprites:
   p=np.zeros((s['h'],s['w']),np.uint8);base=s['name']&2047;n=0
   for x in range(0,s['w'],8):
    for y in range(0,s['h'],8):p[y:y+8,x:x+8]=untile(pool[base+n]);n+=1
   p=flip(p,s['name']&0x1800);y=s['y']+4;x=s['x'];target=intensities[y:y+s['h'],x:x+s['w']];target[p==15]=0;target[p==14]=np.where(target[p==14]==0,1,2)
 for y in range(256):rendered[y]=emit_rgb(palettes[y//16])[bgindices[y],intensities[y]]
 assert np.allclose(rendered,desired),'Independent tile/sprite composition differs'
 # A four-write patch's first entry is updated one row early. Check the exact
 # indexed output never consumes that old slot on the preceding scanline.
 for y,u in updates.items():
  if u['reserved_previous_row']:assert not np.any(bgindices[y-1]==u['first'])
 sprite_count=[];sprite_width=[]
 for y in range(224):
  active=[s for s in sprites if s['y']<=y<s['y']+s['h']];sprite_count.append(len(active)+3);sprite_width.append(sum(s['w']for s in active)+32)
 # Three sprites on the worst selector row = two 8px brackets + 16px cursor;
 # four brackets overall. Leave an additional 32 pixels of scanline headroom.
 assert len(sprites)+5<=80 and max(sprite_count)<=20 and max(sprite_width)<=288
 pattern_bytes=b''.join(pool);assert len(pattern_bytes)<=0xc000,'Pattern allocation exceeds reserved 48 KiB'
 # One fixed pattern is used for every border cell, in every mode.
 assert len(border_cells)==126 and len({int(maps[0,y,x])for y,x in border_cells})==1
 palette_words=[int(b<<9|g<<5|r<<1)for r,g,b in palettes[0]];patches=[]
 for y,u in updates.items():patches.extend([u['display_y'],u['first'],4,*[int(b<<9|g<<5|r<<1)for r,g,b in u['values']]])
 sat=[]
 for n,s in enumerate(sprites):sat.extend([s['y']+128,((s['w']//8-1)<<10)|((s['h']//8-1)<<8)|(n+1 if n+1<len(sprites)else 0),s['name'],s['x']+128])
 header=pack([0x4d4d,1,len(pool),len(sprites),len(updates),4,corner_name,cursor_name,1 if sh else 0,40,32,corner_alt_name,0,0,0,0])
 tail=maps.astype('>u2').tobytes()+pack(sat)+pack(palette_words)+pack(patches);raw=header+pattern_bytes+tail;packed=encode(raw);assert decode(packed,len(raw)//2)==raw
 rows=row_pack(pattern_bytes);rowraw=header+rows+tail;rowcompressed=encode(rowraw);assert decode(rowcompressed,len(rowraw)//2)==rowraw and row_unpack(rows,len(pool))==pattern_bytes
 output=np.rint(rendered[4:228]).clip(0,255).astype(np.uint8);Image.fromarray(output).save(OUT/(ident+'.png'))
 Image.fromarray(output).resize((640,448),Image.Resampling.NEAREST).save(OUT/(ident+'-2x.png'))
 if operators:
  shown=mask[4:228];overlay=np.zeros((224,320,3),np.uint8);overlay[shown==14]=[0,220,255];overlay[shown==15]=[255,70,170];Image.fromarray(overlay).save(OUT/'operator-mask.png')
 for suffix,data in [('raw',raw),('svp',packed),('row-svp',rowcompressed)]: (GEN/(ident+'.'+suffix)).write_bytes(data)
 (GEN/(ident+'.patterns')).write_bytes(pattern_bytes);(GEN/(ident+'.maps')).write_bytes(maps.astype('>u2').tobytes())
 sprite_data=dict(patterns=[untile(p).ravel().tolist()for p in pool],corner_name=corner_name,corner_alt_name=corner_alt_name,cursor_name=cursor_name,common_palette=np.rint(common*255/7).astype(int).tolist())
 error=output.astype(float)-source[4:228].astype(float);rmse=float(np.sqrt(np.mean(error[art[4:228]]**2)))
 source_variants=[len(np.unique(output[(ids[4:228]==c)&art[4:228]],axis=0))for c in range(len(colours))if weights[c]]
 inconsistent=sum(n>1 for n in source_variants)
 if ident=='coherent':assert inconsistent==0,'A global source colour changed across tile boundaries'
 flat_edges=0
 shown_ids=ids[4:228];shown_art=art[4:228]
 for axis in (0,1):
  before=(slice(None,-1),slice(None))if axis==0 else(slice(None),slice(None,-1));after=(slice(1,None),slice(None))if axis==0 else(slice(None),slice(1,None))
  same=(shown_ids[before]==shown_ids[after])&shown_art[before]&shown_art[after]
  flat_edges+=int(np.count_nonzero(same&np.any(output[before]!=output[after],axis=2)))
 if coherent:assert flat_edges==0,'An effect allocation split a flat source region'
 row=dict(id=ident,label=label,introduced_flat_colour_edges=flat_edges,inconsistent_source_colours=inconsistent,maximum_outputs_per_source_colour=max(source_variants),planes=planes,raster=raster,shadow_highlight=sh,operator_sprites=len(sprites),operator_shadow_pixels=int((mask==15).sum()),operator_raise_pixels=int((mask==14).sum()),operator_mask_precision='per pixel; 8x8 storage does not limit mask edges',patterns=len(pool),pattern_bytes=len(pattern_bytes),tilemap_bytes=maps.nbytes,palette_initial_bytes=128,palette_patch_bytes=len(patches)*2,sprite_table_bytes=len(sat)*2,header_bytes=len(header),raw_bytes=len(raw),word_codec_bytes=len(packed),row_then_word_codec_bytes=len(rowcompressed),smallest_payload_bytes=min(len(raw),len(packed),len(rowcompressed)),art_rgb_rmse=round(rmse,3),art_psnr_db=round(20*math.log10(255/rmse),3),displayed_rgb_colours=int(len(np.unique(output.reshape(-1,3),axis=0))),palette_boundaries=len(updates),maximum_cram_words_per_boundary=4 if updates else 0,maximum_sprites_including_selector_and_cursor=len(sprites)+5,maximum_sprites_per_scanline=max(sprite_count),maximum_sprite_pixels_per_scanline=max(sprite_width),scanline_pixel_reserve=320-max(sprite_width),border_pattern_bytes=32,border_cells=126,vsram_a=4,vsram_b=4,codec_roundtrip_exact=True,independent_composite_exact=True,irq4_reserved_preline_valid=True,pattern_limit_valid=True,sprite_limits_valid=True,png=ident+'.png',preview=ident+'-2x.png',palette_schedule=updates)
 (GEN/(ident+'.json')).write_text(json.dumps(row,indent=2)+'\n')
 project=dict(format='stunts-menu-workshop-v1',menu_id='main-menu',variant=ident,width=320,height=224,map_width=64,map_height=32,vscroll=4,shadow_highlight=sh,patterns=[p.hex()for p in pool],maps=maps.reshape(2,-1).astype(int).tolist(),palette_bands=palettes.astype(int).tolist(),operator_mask=tile(mask[4:228]).hex(),corner_name=int(corner_name),corner_alt_name=int(corner_alt_name),cursor_name=int(cursor_name),selection=0,metadata=dict(source='Original DOS STUNTS11 SDMSEL.PVS:scrn',original_container_sha256=SHA((GEN/'SDMSEL.PVS').read_bytes()),seed_patterns_sha256=SHA(pattern_bytes),border='Eight-pixel crop; one repeating hazard tile',scope='Editable offline H40 workshop; no ROM or timing qualification'))
 (OUT/(ident+'.project.json')).write_text(json.dumps(project,separators=(',',':'))+'\n')
 return row,sprite_data

def capture_dos():
 from dos_session import DebugSession
 from oracle_interactive import DEBUGGER,source_drive,symbol
 path=EVIDENCE/'dos-framebuffer.png'
 if path.exists():return
 run=ROOT/'work/main-menu-dos';run.mkdir(parents=True,exist_ok=True);(run/'captures').mkdir(exist_ok=True);drive=source_drive(run)
 with DebugSession(DEBUGGER,run,drive,program='GAME.EXE /ns',cycles=200000,max_seconds=180)as d:
  d.wait_stopped(timeout=60);regs=d.registers();exe=(drive/'GAME.EXE').read_bytes();ip,cs=struct.unpack_from('<HH',exe,0x14)
  if(regs['EIP'],regs['CS']-regs['ES']-16)!=(ip,cs):d.command('RUN');d.wait_stopped(timeout=60);regs=d.registers()
  assert(regs['EIP'],regs['CS']-regs['ES']-16)==(ip,cs)
  base=regs['ES']+16;seg,off=symbol('run_menu');d.command(f'BP {base+seg:04X}:{off:04X}');d.command('GPUU RUNMS 5000');d.wait_stopped(timeout=60);d.command('GPUU KEY ENTER DOWN')
  for _ in range(10):
   d.command('RUN');d.wait_stopped(timeout=60);regs=d.registers()
   if(regs['CS'],regs['EIP'])==(base+seg,off):break
  else:raise RuntimeError('Original main menu not reached')
  d.command('GPUU KEY ENTER UP');d.command('BPDEL *');d.command('GPUU RUNMS 1000');d.wait_stopped(timeout=60);before=set((run/'captures').glob('*.png'));run_capture(lambda:d.command('GPUU SHOT'),source='emulator-framebuffer');d.command('GPUU RUNMS 100');d.wait_stopped(timeout=60);files=set((run/'captures').glob('*.png'))-before;assert len(files)==1
  image=Image.open(files.pop()).convert('RGB');assert image.size in [(640,400),(320,200)];image=image.resize((320,200),Image.Resampling.NEAREST);image.save(path)
 (EVIDENCE/'dos-capture.json').write_text(json.dumps(dict(source='emulator-framebuffer',desktop_capture=False,executable_sha256=SHA((drive/'GAME.EXE').read_bytes()),command_log=str((run/'commands.jsonl').relative_to(ROOT)),framebuffer_sha256=SHA(path.read_bytes()),scope='Original DOS executable main-menu output, private dummy-video/dummy-audio session; debugger skips the intro only.'),indent=2)+'\n')

def main():
 apply();p=argparse.ArgumentParser();p.add_argument('--capture-dos',action='store_true');args=p.parse_args();require_source('project-renderer');OUT.mkdir(parents=True,exist_ok=True);EVIDENCE.mkdir(parents=True,exist_ok=True)
 if args.capture_dos:capture_dos()
 def render():
  source,art,hazard,cursor,corner,colours,ids,weights,common,manifest=extract();rows=[];sprites={}
  for config in MODES:
   row,sprite=make_mode(config,source,art,hazard,cursor,corner,colours,ids,weights,common);rows.append(row);sprites[row['id']]=sprite
  buttons=[]
  for label,(l,r,t,b)in BUTTONS:buttons.append(dict(label=label,left=max(8,l),right=min(312,r),top=max(8,t)+12,bottom=min(192,b)+12))
  best='coherent-sh';report=dict(format='stunts-main-menu-mockup-v1',source=manifest,modes=rows,default_mode=best,selector=selector_policy(),buttons=buttons,previous=[1,2,4,0,3],next=[3,0,1,4,2],scope='Offline project-renderer mockup from original DOS resources. Actual plane bank/priority/flip, S/H operator, sprite/VRAM bounds and codec roundtrips checked. Not a ROM, native SVP decoder benchmark or main-menu HBlank timing qualification.',compression='Existing SVP word-token grammar, optionally preceded by the existing row-predictor tile format. Encoded bytes include patterns, both full maps, initial palette, palette patches, operator sprite descriptors and header. Decoder/adapter executable bytes are not linked or counted here.',colour_model='Normalized linear 15-level S/H output, not an analogue DAC calibration. No temporal or spatial dithering.',input_scope='Mockup shares DOS navigation regions and original cursor assets; mouse/gamepad interactions are a host preview, not new console protocol qualification.')
  (OUT/'selector.json').write_text(json.dumps(selector_policy(),indent=2)+'\n');(OUT/'comparison.json').write_text(json.dumps(report,indent=2)+'\n');(OUT/'sprites.json').write_text(json.dumps(sprites,separators=(',',':'))+'\n');(EVIDENCE/'validation.json').write_text(json.dumps(report,indent=2)+'\n');(GEN/'source.json').write_text(json.dumps(manifest,indent=2)+'\n')
  # Retain both selector phases and a game-only animation at DOS cadence.
  p=json.loads((OUT/(best+'.project.json')).read_text());background=np.asarray(Image.open(OUT/(best+'.png')));patterns=[untile(bytes.fromhex(v))for v in p['patterns']];b=buttons[0];frames=[]
  for phase,name in enumerate(['corner_name','corner_alt_name']):
   preview=background.copy();n=p[name]
   for x,y,f in corner_positions(b):
    pixels=flip(patterns[n&2047],(n&0x1800)^f)
    for py in range(8):
     for px in range(8):
      if pixels[py,px] and 0<=x+px<320 and 0<=y+py<224:preview[y+py,x+px]=np.rint(np.array(p['palette_bands'][0][48+int(pixels[py,px])])*255/7)
   image=Image.fromarray(preview);frames.append(image.resize((640,448),Image.Resampling.NEAREST))
   image.save(OUT/('main-menu-preview.png'if phase==0 else'main-menu-preview-magenta.png'))
  frames[0].save(OUT/'main-menu-preview-2x.png');frames[1].save(OUT/'main-menu-preview-magenta-2x.png')
  frames[0].save(OUT/'main-menu-selector.gif',save_all=True,append_images=frames[1:],duration=300,loop=0,disposal=2)
  shutil.copyfile(ROOT/'tools/menu_workshop.html',OUT/'index.html');shutil.copyfile(ROOT/'tools/menu_workshop.js',OUT/'workshop.js');shutil.copyfile(ROOT/'tools/menu_workshop_pixels.js',OUT/'workshop-pixels.js')
  if(EVIDENCE/'dos-framebuffer.png').exists():shutil.copyfile(EVIDENCE/'dos-framebuffer.png',OUT/'dos-framebuffer.png')
  items=[('Original DOS / crop + shared border','dos-cropped-new-border.png')]+[(r['label'],r['png'])for r in rows]
  contact=Image.new('RGB',(960,math.ceil(len(items)/3)*282),(18,22,30));draw=ImageDraw.Draw(contact)
  for i,(label,file)in enumerate(items):
   x=i%3*320;y=i//3*282;draw.text((x+8,y+8),label[:45],fill='white');contact.paste(Image.open(OUT/file),(x,y+32))
  contact.save(OUT/'comparison-grid.png')
  print(json.dumps({r['id']:{k:r[k]for k in ['patterns','pattern_bytes','operator_sprites','smallest_payload_bytes','art_rgb_rmse','displayed_rgb_colours']}for r in rows},indent=2),flush=True)
 run_capture(render,source='project-renderer')
if __name__=='__main__':main()
