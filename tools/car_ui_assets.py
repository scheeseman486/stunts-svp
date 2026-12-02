"""Shared VGA room, compact UI commands and a packed baked-UI control."""
import json,struct
from pathlib import Path
import numpy as np
from PIL import Image
from project_paths import ROOT,GENERATED,ARTIFACTS
from capture_policy import require_source
from portrait_codec import encode,decode,pack
from tile_row_codec import encode as tile_encode
from main_menu_study import untile,tile
OUT=GENERATED/'car-ui-test'
STUDY=ARTIFACTS/'delivery/main-menu/car-selection'

def rectangles(a):
 result=[];active={}
 for y,row in enumerate(a):
  edges=np.r_[0,np.where(row[1:]!=row[:-1])[0]+1,len(row)];current={}
  for l,r in zip(edges[:-1],edges[1:]):
   c=int(row[l]);key=(int(l),int(r),c)
   if not c:continue
   if key in active:i=active[key];result[i][3]+=1
   else:i=len(result);result.append([int(l),y,int(r-l),1,c])
   current[key]=i
  active=current
 return result

def prepare():
 require_source('project-renderer')
 OUT.mkdir(parents=True,exist_ok=True)
 if not(STUDY/'vga-coun.project.json').exists():
  from car_menu_study import main
  main()
 comparison=json.loads((STUDY/'comparison.json').read_text());cars=[r for r in comparison['modes']if r['mode']=='vga'];p=json.loads((STUDY/'vga-coun.project.json').read_text());palette=p['palette_bands'][0];patterns=[bytes.fromhex(t)for t in p['patterns']];room=[bytes(32)];lookup={bytes(32):0};names=[]
 for y in range(15):
  for x in range(40):
   n=p['maps'][1][y*64+x];raw=patterns[n&2047]
   if raw not in lookup:lookup[raw]=len(room);room.append(raw)
   names.append(lookup[raw]|(n&0xf800))
 assert len(room)<=512
 room_raw=b''.join(room)+pack(names);(OUT/'room.raw').write_bytes(room_raw);(OUT/'room.wzc').write_bytes(encode(room_raw));assert decode(encode(room_raw),len(room_raw)//2)==room_raw
 ui_colours={tuple(c):i for i,c in enumerate(palette[48:])if i};ui_colours[(0,0,0)]=0
 def pixels(path):
  a=np.rint(np.array(Image.open(path).convert('RGB')).astype(float)*7/255).astype(np.uint8)
  b=np.zeros((112,320),np.uint8)
  for y in range(108):
   for x in range(320):b[y,x]=ui_colours[tuple(a[y+116,x])]
  return b
 template=pixels(STUDY/'vga-coun.png');grey=ui_colours[(5,5,5)];template[12:88,88:220]=grey
 from inspect_assets import resources
 from export_cockpits import decode as shape
 folder=GENERATED/'menu-mockups/car-selection'
 if not all((folder/(name+'.unpacked')).exists()for name in ['SDCSEL.PVS','SDMAIN.PVS']):
  from car_menu_study import extracted
  extracted()
 sc=dict(resources((folder/'SDCSEL.PVS.unpacked').read_bytes()));pal=np.frombuffer(dict(resources((folder/'SDMAIN.PVS.unpacked').read_bytes()))['!pal'][16:],np.uint8).reshape(256,3);grap=shape(sc['grap'])['pixels'];rgb=((pal[grap]<<2)|(pal[grap]>>4));q=np.rint(rgb.astype(float)*7/255).astype(np.uint8)
 for y in range(65):
  for x in range(39):template[13+y,28+x]=ui_colours[tuple(q[3+y,4+x])]
 manual_rgb=np.rint(np.asarray(Image.open(STUDY/'transmission-manual-vga.png').convert('RGB')).astype(float)*7/255).astype(np.uint8);manual=np.array([ui_colours[tuple(c)]for c in manual_rgb.reshape(-1,3)],np.uint8).reshape(16,86)
 manual_rects=[[230,58,86,16,0]]+[[x+230,y+58,w,h,c]for x,y,w,h,c in rectangles(manual)];manual_words=[]
 for x,y,w,h,c in manual_rects:manual_words.extend([x|(c<<9),y|(h<<7),w])
 assert len(manual_words)<=512
 (OUT/'manual.wzc').write_bytes(encode(pack(manual_words)))
 rects=rectangles(template);rectwords=[]
 for x,y,w,h,c in rects:rectwords.extend([x|(c<<9),y|(h<<7),w])
 (OUT/'common.wzc').write_bytes(encode(pack(rectwords)));(OUT/'common.raw').write_bytes(pack(rectwords))
 ui_data=(STUDY/'car-ui.bin').read_bytes();font=(STUDY/'description-font.bin').read_bytes();(OUT/'car-ui.bin').write_bytes(ui_data);(OUT/'font.bin').write_bytes(font)
 font_words=[0]*128
 for i in range(font[0]):
  ch,width,*rows=font[1+i*10:11+i*10];font_words[ch]=len(font_words);font_words.extend([width,*rows])
 for i in range(128):
  if not font_words[i]:font_words[i]=font_words[32]
 (OUT/'svp-font.bin').write_bytes(pack(font_words))
 atlas=[bytes(32)];ids={bytes(32):0};maps=[];golden=[];rows=[];at=0
 for r in cars:
  raw=pixels(STUDY/r['png']);gold=b''.join(tile(raw[y:y+8,x:x+8])for y in range(0,112,8)for x in range(0,320,8));(OUT/(r['car']+'.raw')).write_bytes(gold);manual_pixels=raw.copy();manual_pixels[58:74,230:316]=manual;(OUT/(r['car']+'-manual.raw')).write_bytes(b''.join(tile(manual_pixels[y:y+8,x:x+8])for y in range(0,112,8)for x in range(0,320,8)));golden.append(gold);words=[]
  for off in range(0,len(gold),32):
   t=gold[off:off+32]
   if t not in ids:ids[t]=len(atlas);atlas.append(t)
   words.append(ids[t])
  data=encode(pack(words));(OUT/(r['car']+'.map.wzc')).write_bytes(data)
  ident=ui_data[at:at+4].decode();nt,ng=struct.unpack_from('>HH',ui_data,at+4);assert ident==r['car'];rows.append(dict(id=ident,offset=at+8,text_bytes=nt,graph_offset=at+8+nt,graph_bytes=ng,map_bytes=len(data)));at+=8+nt+ng
 assert at==len(ui_data)
 offsets,atlas_data=tile_encode([list(struct.unpack('>16H',t))for t in atlas]);(OUT/'baked-offsets.bin').write_bytes(pack(offsets));(OUT/'baked-atlas.bin').write_bytes(pack(atlas_data));report=dict(manual_rectangles=len(manual_rects),manual_words=len(manual_words),cars=rows,room_patterns=len(room),room_raw_bytes=len(room_raw),room_packed_bytes=(OUT/'room.wzc').stat().st_size,common_rectangles=len(rects),common_packed_bytes=(OUT/'common.wzc').stat().st_size,common_words=len(rectwords),font_bytes=len(font),car_data_bytes=len(ui_data),baked_tiles=len(atlas),baked_bytes=2*(len(offsets)+len(atlas_data))+sum(r['map_bytes']for r in rows),palette=[int(b<<9|g<<5|red<<1)for red,g,b in palette],blue=ui_colours[(0,0,5)],grey=grey)
 (OUT/'assets.json').write_text(json.dumps(report,indent=2)+'\n');return report
if __name__=='__main__':prepare()
