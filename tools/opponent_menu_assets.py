"""Pack authored opponent pages into two VRAM caches and a split static atlas."""
import hashlib,json
from collections import Counter
import numpy as np
from project_paths import ROOT
from menu_workshop_assets import unpack,compile_project,composite
from opponent_workshop_polish import canonical,cache_residency
from portrait_codec import pack
from main_menu_study import tile
from opponent_workshop_portraits import portrait_indices
from portrait_study import load
from export_cockpits import decode as shape

SOURCES=ROOT/'assets/menu/opponent-selection'

def reserve_cursor_palette(raw,names,palette):
 # Two free sprite inks in line 2. Its old ink 9 appears on seven tiles
 # under an empty A plane. Move those pixels to A with their original
 # priority and RGB, then move ink 15 to the vacated slot 9.
 names=names.copy();patterns=list(raw);lookup={tile:i for i,tile in enumerate(patterns)}
 keep=bytes((9 if byte>>4==15 else 0 if byte>>4==9 else byte>>4)*16+
            (9 if byte&15==15 else 0 if byte&15==9 else byte&15) for byte in range(256))
 lift=bytes((240 if byte>>4==9 else 0)+(15 if byte&15==9 else 0) for byte in range(256))

 def index(tile):
  if tile not in lookup:lookup[tile]=len(patterns);patterns.append(tile)
  return lookup[tile]

 lifted=0
 for plane,y,x in np.ndindex(names.shape):
  name=int(names[plane,y,x]);bank=name>>13&3;tile=raw[name&2047]
  if bank==3:
   assert all(byte&15!=15 and byte>>4!=15 for byte in tile), 'Opponent overlay ink already in use'
  if bank!=2:continue
  assert all(byte&15!=14 and byte>>4!=14 for byte in tile), 'Opponent cursor ink already in use'
  overlay=tile.translate(lift)
  if any(overlay):
   assert plane==1 and not any(raw[int(names[0,y,x])&2047])
   names[0,y,x]=(name&0x9800)|0x6000|index(overlay)
   lifted+=1
  names[plane,y,x]=(name&0xf800)|index(tile.translate(keep))
 assert lifted==7 and len(patterns)<2048
 palette=palette.copy()
 palette[63],palette[41]=palette[41],palette[47]
 palette[46:48]=palette[50:52]
 return patterns,names,palette

# The crop starts two pixels above the original bitmap. The selector puts
# its clipboard over the first two rows and three columns of these tiles.
PORTRAIT_CELLS=(14,2,10,11)
CORNER_ROWS,CORNER_COLUMNS=2,3
CORNER_TILE_BASE=0xf020//32  # After the full-screen scroll words, before SAT.

def portrait_corner(source,palette):
 height,width=CORNER_ROWS*8,CORNER_COLUMNS*8
 indices=portrait_indices(source[:height-2,:width],palette)
 return np.pad(indices,((2,0),(0,0)),mode='edge')

def corner_names(source,palette,available,missing):
 corner=portrait_corner(source,palette)
 names=[]
 for plane in range(2):
  pixels=np.where(corner//16==plane,corner%16,0).astype(np.uint8)
  plane_names=[]
  for y,x in np.ndindex((CORNER_ROWS,CORNER_COLUMNS)):
   raw,flags=canonical(tile(pixels[y*8:y*8+8,x*8:x*8+8]))
   slot=available.get(raw)
   if slot is None:
    slot=missing.setdefault(raw,CORNER_TILE_BASE+len(missing))
   plane_names.append(0x8000|(plane<<13)|flags|slot)
  names.append(plane_names)
 return names

def prepare(save,save_fade,save_raw):
 collections,vga,_,_=load()
 manifest=json.loads((SOURCES/'manifest.json').read_text());projects=[];patterns=[];maps=[];sets=[];palettes=[]
 for i in range(7):
  path=SOURCES/f'runtime-{i}.project.json';assert hashlib.sha256(path.read_bytes()).hexdigest()==manifest['files'][path.name]
  p=json.loads(path.read_text());raw,names,pal,mask=unpack(p);projects.append(p)
  assert p['vscroll']==0 and p['shadow_highlight'] and all(b==p['palette_bands'][0]for b in p['palette_bands'])
  if i:
   x,y,w,h=PORTRAIT_CELLS
   assert not mask[y*8:(y+h)*8,x*8:(x+w)*8].any()
   for plane in range(2):
    photo=names[plane,y:y+h,x:x+w]
    clipboard=((photo>>13)&3)!=plane
    assert clipboard.sum()==CORNER_ROWS*CORNER_COLUMNS and clipboard[:CORNER_ROWS,:CORNER_COLUMNS].all()
    assert (photo[~clipboard]&0x8000).all()
  raw,names,palette=reserve_cursor_palette(raw,names,p['palette_bands'][0]);palettes.append(palette)
  remapped_project={**p,'patterns':[tile.hex() for tile in raw],
                    'maps':names.reshape(2,-1).tolist(),'palette_bands':[palette]*16}
  assert np.array_equal(composite(p)[0],composite(remapped_project)[0]), 'Cursor palette changed the authored page'
  pats=[canonical(v)for v in raw];patterns.append(pats);maps.append(names)
  sets.append({pats[int(n)&2047][0]for n in names.ravel()})
  assert p['operator_mask']==projects[0]['operator_mask'] and p['palette_bands'][0][32:]==projects[0]['palette_bands'][0][32:]
 best,resident,_=cache_residency(sets);stride=best[3];low=min(len(resident),1280-stride*2);common=sorted(resident);assert common[0]==bytes(32)
 high=len(common)-low;fixed={raw:(i if i<low else 1414+i-low)for i,raw in enumerate(common)}
 # Whole operator chunks stay contiguous; shared chunks get one physical run.
 report,files=compile_project(projects[0]);assert report['valid'];compiled=files['patterns.bin'];operators=[];chunks={};overlay=[];next_tile=1414+high
 for sprite in json.loads(files['sprites.json']):
  if sprite['kind']!='operator':continue
  count=sprite['w']*sprite['h']//64;start=(sprite['name']&2047)*32;chunk=compiled[start:start+count*32]
  if chunk not in chunks:chunks[chunk]=next_tile;next_tile+=count;overlay.append(chunk)
  operators.append([128+sprite['y'],((sprite['w']//8-1)<<10)|((sprite['h']//8-1)<<8),(sprite['name']&0xf800)|chunks[chunk],128+sprite['x']])
 assert next_tile<=1536 and len(operators)<=27
 from menu_fade_assets import effect_words
 operator_tiles=b''.join(overlay)
 def read_operator(index):
  offset=(index-1414-high)*32
  return operator_tiles[offset:offset+32]
 fade=effect_words(projects[0],operators,read_operator)
 assert all(effect_words(project,operators,read_operator)==fade for project in projects[1:])
 save_fade('opponent',fade)
 palette=lambda colors:[int(b<<9|g<<5|r<<1)for r,g,b in colors]
 common_art=pack([low,high+sum(len(v)//32 for v in overlay),len(operators),1])+pack([v for row in operators for v in row])+b''.join(common[:low])+b''.join(common[low:])+b''.join(overlay)
 remapped=[];dynamic_counts=[];pages=[];uses=Counter();missing={};corners=[]
 for i,p in enumerate(projects):
  dynamic=sorted(sets[i]-resident);uses.update(dynamic);dynamic_counts.append(len(dynamic));lookup={raw:low+j for j,raw in enumerate(dynamic)};names=[]
  for n in maps[i].ravel():
   n=int(n);raw,flip=patterns[i][n&2047];names.append((n&0xf800)^flip|fixed.get(raw,lookup.get(raw,0)))
  names=np.array(names,np.uint16).reshape(2,32,64);remapped.append(names)
  pages.append(pack([len(dynamic),0,0,0])+pack(palette(palettes[i]))+b''.join(dynamic)+names.astype('>u2').tobytes())
  if i:
   source=vga[shape(collections['SDOSEL.PVS'][f'opp{i}'])['pixels']]
   corners.append(corner_names(source,palettes[i],{**fixed,**lookup},missing))
 # Keep the selector pages and cache allocation intact. The companion atlas
 # stores only patterns unavailable in the existing selector payloads.
 assert not (missing.keys()&set.union(*sets))
 assert CORNER_TILE_BASE+len(missing)<=0xf800//32
 save_raw('opponent_portrait_corners',b''.join(missing))
 # The comparison page stores the same long map runs and a handful of
 # immutable patterns which recur across individual portrait banks.
 shared=[raw for raw,count in sorted(uses.items(),key=lambda item:(-item[1],item[0])) if count>1]
 prefix=remapped[0].astype('>u2').tobytes()+b''.join(shared)
 data_word=(len(common_art)+len(prefix))//2
 # The packed page, two shadow maps and job queue occupy disjoint regions.
 assert data_word+max(len(page)//2 for page in pages)<=0x7000
 save('opponent_common',common_art)
 save('opponent_history',prefix)
 for i,page in enumerate(pages):
  save('opponent'+str(i),page,prefix=prefix)
 # Commit every changing A row, including name/clipboard cells outside the
 # photograph. Shared A artwork is uploaded once, with the initial full map.
 alternatives=[]
 for names in remapped:
  for bank in range(2):
   a=names[0].copy();ids=a&2047;a[(ids>=low)&(ids<1280)]+=bank*stride;alternatives.append(a)
 changing=np.any(np.array(alternatives)!=alternatives[0],axis=0);spans=[]
 for y,row in enumerate(changing):
  xs=np.where(row)[0]
  if len(xs):spans.append([y,int(xs[0]),int(xs[-1]-xs[0]+1)])
 assert sum(n for _,_,n in spans)<=128
 # The clip, wood, timer bezel and operator geometry are shared by all pages.
 # Reconstruct both banks here so errors in the offline address plan fail
 # before a ROM is linked, including high-static patterns above the UI.
 for i,names in enumerate(remapped):
  dynamic=sorted(sets[i]-resident)
  for bank in range(2):
   vram={**{at:p for p,at in fixed.items()},**{low+bank*stride+j:p for j,p in enumerate(dynamic)}}
   for old,new in zip(maps[i].ravel(),names.ravel()):
    old,new=int(old),int(new);idx=new&2047
    if low<=idx<1280:idx+=bank*stride
    source,f=patterns[i][old&2047];assert vram[idx]==source and (new&0xf800)==((old&0xf800)^f)
 return dict(portrait_cells=PORTRAIT_CELLS,corner_names=corners,corner_size=(CORNER_COLUMNS,CORNER_ROWS),corner_tile_base=CORNER_TILE_BASE,data_word=data_word,history_words=len(prefix)//2,source_files=manifest['files'],common_tiles=low,high_common_tiles=high,resident_common_tiles=len(common),dynamic_tiles=max(dynamic_counts),dynamic_counts=dynamic_counts,bank_stride=stride,high_atlas_base=1414,high_atlas_tiles=next_tile-1414,operator_sprites=len(operators),operator_tiles=sum(len(v)//32 for v in overlay),a_spans=spans,a_commit_words=sum(n for _,_,n in spans),map_pairs=[[0xc000,0xe000],[0xc000,0xa000]],usable_patterns=1408,used_patterns=len(common)+stride*2+6+sum(len(v)//32 for v in overlay),shadow_highlight=True,offline_both_banks_pixel_exact=True)
