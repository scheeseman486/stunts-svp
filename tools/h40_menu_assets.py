"""Original DOS menu pages and separate fifteen-colour showroom portraits."""
import json,struct
from pathlib import Path
import numpy as np
from PIL import Image
from project_paths import ARTIFACTS
from portrait_codec import encode,decode,pack
from main_menu_study import tile,untile,flip,FLIPS
from menu_workshop_assets import compile_project,composite
from portrait_test_assets import dos_reference
from portrait_study import load
from export_cockpits import decode as shape

MAIN_CURSOR_INKS=(5,7)

def palette(rgb):return [int(b<<9|g<<5|r<<1)for r,g,b in rgb]
def rgb(words):return np.array([[v>>1&7,v>>5&7,v>>9&7]for v in words],np.int16)
def train(samples,count):
 a=Image.fromarray((np.asarray(samples).reshape(1,-1,3)*36).astype('uint8')).quantize(colors=count,method=Image.Quantize.MEDIANCUT)
 entries=a.getpalette()[:count*3];entries+=[0]*(count*3-len(entries))
 return np.rint(np.array(entries).reshape(count,3)/36).astype(np.int16)
def nearest(a,p):return ((a[...,None,:].astype(np.int16)-p)**2).sum(-1).argmin(-1).astype('uint8')

def prepare(out,car):
 out=Path(out);out.mkdir(parents=True,exist_ok=True);records={}
 def save(name,data,*,prefix=b''):
  b=encode(data,prefix=prefix);assert decode(b,len(data)//2,prefix=prefix)==data;(out/(name+'.wzc')).write_bytes(b)
  records[name]=dict(words=len(data)//2,bytes=len(b));return records[name]
 def save_fade(name,data):
  (out/(name+'-fade.bin')).write_bytes(data)
 # The room's lower panel is static. Store its losslessly packed pixels once
 # instead of replaying hundreds of rectangle operations on every entry.
 base=np.zeros((112,320),np.uint8)
 commands=struct.unpack('>'+str((out/'common.raw').stat().st_size//2)+'H',(out/'common.raw').read_bytes())
 for i in range(0,len(commands),3):
  xc,yh,w=commands[i:i+3];x,c=xc&511,xc>>9;y,h=yh&127,yh>>7;base[y:y+h,x:x+w]=c
 common_bitmap=b''.join(tile(base[y:y+8,x:x+8])for y in range(0,112,8)for x in range(0,320,8))
 save('car_common_bitmap',common_bitmap)
 project=json.loads((ARTIFACTS/'delivery/main-menu/border/project.json').read_text())
 report,files=compile_project(project);assert report['valid'] and not report['errors']
 raw=files['scene.raw'];header=struct.unpack('>16H',raw[:32]);n,ns=header[2:4];assert header[4]==0
 pats=raw[32:32+n*32];maps=raw[32+n*32:32+n*32+8192];sat=raw[32+n*32+8192:32+n*32+8192+ns*8];pal=raw[32+n*32+8192+ns*8:][:128]
 # These inks are unused by the authored planes. The warning's red outline
 # moves to slot 15, which is an operator only on sprites in palette 3.
 cursor_white,cursor_blue=(48+ink for ink in MAIN_CURSOR_INKS)
 assert not np.isin(composite(project)[1],(cursor_white,cursor_blue,63)).any()
 colors=list(struct.unpack('>64H',pal))
 colors[63],colors[cursor_white],colors[cursor_blue]=colors[cursor_blue],colors[50],colors[51]
 pal=pack(colors)
 # The runtime owns the first five sprite entries; retain the pixel-precise
 # shadow/highlight operator sprites after them.
 save('main',pack([n,ns-5,header[5],header[8]])+pal+sat[40:]+pats+maps)
 from menu_fade_assets import effect_words
 save_fade('main',effect_words(project,list(struct.iter_unpack('>4H',sat[40:])),
                              lambda index:pats[index*32:index*32+32],MAIN_CURSOR_INKS))
 # The warning uses the editor's red outline and DOS font on an opaque
 # Plane A patch. Keep the main artwork and its palette in place.
 from editor_ui import dialog_outline
 paper=colors[48:64].index(0,1,14);border=15;white=2
 assert colors[48+border]==0x000a and colors[48+white]==0x0eee
 _,_,fonts,_=load()
 widths,glyphs=fonts['FONTDEF']
 narrow_widths,narrow_glyphs=fonts['FONTN']
 image=np.full((80,240),paper,np.uint8)
 dialog_outline(image,4,4,233,73,border)
 def caption(label,x,y,ink=white,narrow=False):
  advances,rows=(narrow_widths,narrow_glyphs) if narrow else (widths,glyphs)
  for ch in label:
   for dy,bits in enumerate(rows[ord(ch)]):
    for dx in range(8):
     if bits&(0x80>>dx):image[y+dy,x+dx]=ink
   x+=advances[ord(ch)]
 caption('Unsaved track',12,12)
 body='High scores and replays will not be recorded.'
 assert sum(narrow_widths[ord(ch)] for ch in body)<=216
 caption(body,12,30,narrow=True)
 # Use the same label-width inverted highlight as the Options dialogs.
 choices=(('B: Back',12),('A: Race anyway',100))
 footer_y=64
 base=image.copy()
 pool=[];lookup={}
 def names_for_rows(first,last):
  names=[]
  for y in range(first,last,8):
   for x in range(0,240,8):
    pattern,flags=min((tile(flip(image[y:y+8,x:x+8],f)),f) for f in FLIPS)
    if pattern not in lookup:lookup[pattern]=len(pool);pool.append(pattern)
    names.append(0xe000|flags|(n+lookup[pattern]))
  return names
 choice_row=footer_y//8;choice_rows=1
 def draw_choices(selected):
  image[:]=base
  for i,(label,x) in enumerate(choices):
   if i==selected:
    width=sum(narrow_widths[ord(ch)] for ch in label)
    image[footer_y:footer_y+8,x:x+width]=white
   caption(label,x,footer_y,paper if i==selected else white,True)
 draw_choices(None)
 names=names_for_rows(0,80)
 alternate=[]
 for selected in range(len(choices)):
  draw_choices(selected)
  alternate.extend(names_for_rows(choice_row*8,(choice_row+choice_rows)*8))
 assert n+len(pool)<=1408
 (out/'race-warning.tiles').write_bytes(b''.join(pool))
 (out/'race-warning.names').write_bytes(pack(names))
 (out/'race-warning-choice.names').write_bytes(pack(alternate))
 scroll=header[5]
 operators=[]
 for y,size,attr,x in struct.iter_unpack('>4H',sat[40:]):
  left,top=(x&511)-128,(y&511)-128
  right,bottom=left+8*(1+(size>>10&3)),top+8*(1+(size>>8&3))
  if left<280 and right>40 and top<152-scroll and bottom>72-scroll:continue
  operators.append((y,size&0xff00,attr,x))
 operator_words=[v for i,(y,size,attr,x) in enumerate(operators)
                 for v in (y,size|(i+6 if i+1<len(operators) else 0),attr,x)]
 (out/'race-warning.sat').write_bytes(pack(operator_words))
 records['race_warning']=dict(row=9,column=5,rows=10,columns=30,tile_base=n,tile_bytes=len(pool)*32,tail_count=len(operators),
   choice_row=choice_row,choice_rows=choice_rows,
   bounds=[[40+x,40+x+sum(narrow_widths[ord(ch)] for ch in label),72+footer_y-scroll,80+footer_y-scroll] for label,x in choices])

 # Auto/Manual changes only these three tile rows. Their shared 27-pattern
 # atlas fits exactly between the opponent room and the UI pattern banks.
 trans_pool=[];trans_lookup={};trans_maps=[]
 for suffix in ['', '-manual']:
  raw=(out/('COUN'+suffix+'.raw')).read_bytes();names=[]
  for y in range(7,10):
   for x in range(28,40):
    pattern=raw[(y*40+x)*32:(y*40+x+1)*32]
    if pattern not in trans_lookup:trans_lookup[pattern]=len(trans_pool);trans_pool.append(pattern)
    names.append(0x6000|357+trans_lookup[pattern])
  trans_maps.append(names)
 assert len(trans_pool)<=27
 save('transmission',b''.join(trans_pool));records['transmission']['patterns']=len(trans_pool);records['transmission']['names']=trans_maps
 room=(out/'room.raw').read_bytes();pn=car['room_patterns'];patterns=[room[i*32:i*32+32]for i in range(pn)];names=list(struct.unpack('>600H',room[pn*32:]));p=rgb(car['palette']);masks=[];mask_sat=[]
 assert all(not np.isin(untile(patterns[n&2047]),(14,15)).any() for n in names if n>>13&3==2)
 for y in range(15):
  for x in range(40):
   at=y*40+x;name=names[at]
   if name>>13&3!=3:continue
   assert (x,y)in[(xx,yy)for xx in [6,33]for yy in range(2,7)]
   a=flip(untile(patterns[name&2047]),name&0x1800);base=np.zeros((8,8),np.uint8);mask=base.copy()
   for i in np.unique(a):
    if not i:continue
    colour=p[48+i];b2=np.where(np.all(p[32:48]==colour,axis=1))[0];b1=np.where(np.all(p[16:32]==colour,axis=1))[0]
    if len(b2):base[a==i]=b2[0]
    else:assert len(b1);mask[a==i]=b1[0]
   names[at]=len(patterns)|0x4000;patterns.append(tile(base));masks.append(tile(mask));mask_sat.append([128+y*8-4,0,1413+110+len(masks)-1|0xa000,128+x*8])
 assert len(masks)==10 and len(patterns)<=384
 assert all(not np.isin(untile(patterns[n&2047]),(14,15)).any() for n in names if n>>13&3==2)
 changes=[(i,n)for i,n in enumerate(names)if n!=struct.unpack_from('>H',room,pn*32+i*2)[0]]
 save('oproom',b''.join(patterns[pn:])+pack([v for pair in changes for v in pair]));records['oproom']['patterns']=len(patterns)
 save('curtain',b''.join(masks));records['curtain']['sat']=mask_sat
 collections,vga,_,_=load();portraits=[]
 for ident in range(1,7):
  s=shape(collections['SDOSEL.PVS']['opp'+str(ident)]);a=s['pixels'];assert a.shape==(83,80)
  q=np.rint(vga[a].astype(float)*7/255).astype(np.int16);valid=a!=255
  # The first three inks match the showroom UI across the portrait split.
  # The twelve remaining colours belong to the portrait above that split.
  # DOS index 15 is opaque VGA white, represented by fixed slot 2.
  # Keep it out of palette training as before: repairing alpha must not
  # requantize the other colours. Only the DOS 255 sentinel is transparent.
  fixed=p[49:52];centres=train(q[valid&(a!=15)],12);pal=np.vstack((np.zeros((1,3),np.int16),fixed,centres));pixels=nearest(q,pal[1:])+1;pixels[~valid]=0
  padded=np.zeros((88,80),np.uint8);padded[:83]=pixels;blob=bytearray();sprites=[]
  for y,h in [(0,32),(32,32),(64,24)]:
   for x,w in [(0,32),(32,32),(64,16)]:
    sprites.append([128+12+y,((w//8-1)<<10)|((h//8-1)<<8),1413+len(blob)//32|0xe000,128+240+x])
    blob.extend(b''.join(tile(padded[yy:yy+8,xx:xx+8])for xx in range(x,x+w,8)for yy in range(y,y+h,8)))
  assert len(blob)==110*32;save('portrait'+str(ident),pack(palette(pal))+blob);portraits.append(dict(opponent=ident,palette=palette(pal),sprites=sprites))
 # Stable UI tiles are resident; only graph/description cells are double
 # buffered. Transmission cells use the separately pinned label atlas.
 baseline=common_bitmap
 frames=[(out/(c['id']+'.raw')).read_bytes()for c in car['cars']]
 dynamic={i for i in range(560)if any(a[i*32:i*32+32]!=baseline[i*32:i*32+32]for a in frames)}
 static_pool={};representatives=[];fixed=[]
 for i in range(560):
  y,x=divmod(i,40)
  if i in dynamic:fixed.append(65535)
  elif 7<=y<10 and x>=28:fixed.append(trans_maps[0][(y-7)*12+x-28])
  else:
   pattern=baseline[i*32:i*32+32]
   if pattern not in static_pool:static_pool[pattern]=len(static_pool);representatives.append(i)
   fixed.append(0x6000|384+static_pool[pattern])
 stride=max(len({a[i*32:i*32+32]for i in dynamic})for a in frames)
 car_base=384+len(static_pool)+stride*2;assert car_base+512<=1280
 spans=[]
 for y in range(14):
  xs=[x for x in range(40)if y*40+x in dynamic]
  if xs:spans.append([y,min(xs),max(xs)-min(xs)+1])
 save('car_static_config',pack(representatives+fixed))
 records['car_layout']=dict(static_tiles=len(static_pool),dynamic_cells=len(dynamic),dynamic_stride=stride,dynamic_base=384+len(static_pool),car_pattern_base=car_base,spans=spans)
 records['portraits']=portraits
 # Authored menu pages retain two portrait banks; the separate sprite
 # portraits above remain exclusive to the opponent-car showroom.
 from opponent_menu_assets import prepare as opponent_pages
 records['opponent_layout']=opponent_pages(save,save_fade,lambda name,data:(out/(name+'.bin')).write_bytes(data))
 (out/'menus.json').write_text(json.dumps(records,indent=2)+'\n');return records
