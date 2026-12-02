"""Small, copy-on-write artwork repairs on the user's editable project."""
import copy,datetime
import numpy as np
from PIL import Image
from project_paths import ARTIFACTS
from main_menu_study import tile,untile,flip
from menu_workshop_assets import validate,unpack,composite

PLATE_RECT=(144,188,26,7)

def restore_plate(project,up=6):
 validate(project)
 assert project['menu_id']=='main-menu'and project['vscroll']==4,'Plate restoration uses the original main-menu layout'
 assert type(up)is int and 3<=up<=16,'Raise the plate by 3–16 pixels'
 assert not project.get('metadata',{}).get('plate_repair'),'The complete plate is already restored. Use pixel moves to adjust its position.'
 result=copy.deepcopy(project);patterns,maps,palettes,mask=unpack(project);mask=mask.copy();edits={}
 def read(plane,x,y):
  sy=y+4;name=int(maps[plane,sy//8,x//8]);return int(flip(untile(patterns[name&2047]),name&0x1800)[sy&7,x&7])
 def write(plane,x,y,value):
  sy=y+4;key=(plane,sy//8,x//8)
  if key not in edits:
   name=int(maps[key]);edits[key]=flip(untile(patterns[name&2047]),name&0x1800).copy()
  edits[key][sy&7,x&7]=value
 x,sy,w,h=PLATE_RECT;old_y=sy+12;new_y=old_y-up
 # Extend the immediately adjacent body pixels into the old visible plate.
 # The bottom hazard row and every pixel outside these small rectangles stay intact.
 for y in range(old_y,min(204,old_y+h)):
  values=[read(p,x-1,y)for p in range(2)]
  for px in range(x,x+w):
   for p in range(2):write(p,px,y,values[p])
   mask[y,px]=mask[y,x-1]
 original=np.asarray(Image.open(ARTIFACTS/'delivery/main-menu/dos-original-bitmap.png').convert('RGB'))
 for dy in range(h):
  y=new_y+dy;band=(y+4)//16
  for dx in range(w):
   if dy==0 and dx in (0,w-1):continue  # Original body-colour corner pixels are transparent.
   px=x+dx;names=[int(maps[p,(y+4)//8,px//8])for p in range(2)];base=1 if not project['shadow_highlight']or(names[0]|names[1])&0x8000 else 0
   levels=([0,1,2]if base else[0,1])if project['shadow_highlight']else[1]
   options=[(0,0,0)]+[(p,n>>13&3,v)for p,n in enumerate(names)for v in range(1,14 if n>>13&3==3 else 16)]
   rgb=original[sy+dy,x+dx].astype(float);best=None
   for plane,bank,value in options:
    c=palettes[band,bank*16+value].astype(float)
    for level in levels:
     emitted=np.rint((c if level==0 else c*2 if level==1 else c+7)*255/14)
     cost=float(((emitted-rgb)**2).sum())+(0 if level==base else 1e-3)
     candidate=(cost,plane,value,level)
     if best is None or candidate<best:best=candidate
   _,chosen,value,level=best
   for p in range(2):write(p,px,y,value if p==chosen else 0)
   mask[y,px]=0 if level==base else 15 if level==0 else 14
 lookup={raw:i for i,raw in enumerate(patterns)}
 for key,pixels in edits.items():
  raw=tile(pixels)
  if raw not in lookup:lookup[raw]=len(patterns);patterns.append(raw)
  assert lookup[raw]<2048,'Pattern library is full'
  maps[key]=(int(maps[key])&0xe000)|lookup[raw]
 result['patterns']=[p.hex()for p in patterns];result['maps']=maps.reshape(2,-1).astype(int).tolist();result['operator_mask']=tile(mask).hex()
 result['updated_at']=datetime.datetime.now(datetime.timezone.utc).isoformat()
 result.setdefault('metadata',{})['plate_repair']=dict(source_rectangle=list(PLATE_RECT),destination_rectangle=[x,new_y,w,h],raised_pixels=up,border_clear_rows=204-(new_y+h),source='Original DOS bitmap; body filled from adjacent saved artwork')
 validate(result)
 before=composite(project)[0];after=composite(result)[0];allowed=np.zeros((224,320),bool);allowed[old_y:204,x:x+w]=True;allowed[new_y:new_y+h,x:x+w]=True
 assert np.array_equal(before[~allowed],after[~allowed]),'Plate repair changed unrelated artwork'
 return result
