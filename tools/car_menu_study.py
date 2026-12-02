#!/usr/bin/env python3
"""Borderless DOS car-menu study: one BG plane, runtime car plane, typed car UI.

Only project-renderer and original emulator framebuffer pixels are used. The
room comes from its original resource, without any sampled car pixels.
"""
import argparse,hashlib,json,struct,subprocess,zipfile
from pathlib import Path
import numpy as np
from PIL import Image
from build_resources import apply,command
from capture_policy import require_source,run_capture
from project_paths import ROOT,GENERATED,ARTIFACTS,source_tree_sha256
from inspect_assets import resources
from export_cockpits import decode as shape
from main_menu_study import tile,untile,flip,FLIPS
from menu_selector import corner_pixels,policy as selector_policy
from menu_layouts import display_buttons
from menu_workshop_assets import composite,export_zip
OUT=ARTIFACTS/'delivery/main-menu/car-selection'
GEN=GENERATED/'menu-mockups/car-selection'
EVIDENCE=ARTIFACTS/'evidence/car-menu-mockup'
CARS=['ANSX','AUDI','COUN','FGTO','JAGU','LANC','LM02','P962','PC04','PMIN','VETT']
EGA=np.array([[0,0,0],[0,0,170],[0,170,0],[0,170,170],[170,0,0],[170,0,170],[170,85,0],[170,170,170],[85,85,85],[85,85,255],[85,255,85],[85,255,255],[255,85,85],[255,85,255],[255,255,85],[255,255,255]],np.uint8)
FIXED={2:(7,7,7),3:(0,0,5),4:(7,7,0),8:(5,0,5)}
SHA=lambda b:hashlib.sha256(b).hexdigest()

def capture(mode):
 from dos_session import DebugSession
 from oracle_interactive import DEBUGGER,source_drive
 run=ROOT/'work/car-menu-dos'/('catalog-'+mode);run.mkdir(parents=True,exist_ok=True);(run/'captures').mkdir(exist_ok=True);drive=source_drive(run);dest=OUT/'dos'/mode;dest.mkdir(parents=True,exist_ok=True)
 if all((dest/(c+'.png')).exists()for c in CARS+['AUDI-manual']):return
 def advance(d,ms):d.command('GPUU RUNMS '+str(ms));d.wait_stopped(timeout=30)
 def press(d,key):d.command('GPUU KEY '+key+' DOWN');advance(d,80);d.command('GPUU KEY '+key+' UP');advance(d,100)
 def shot(d,name):
  before=set((run/'captures').glob('*.png'));run_capture(lambda:d.command('GPUU SHOT'),source='emulator-framebuffer');advance(d,40);paths=set((run/'captures').glob('*.png'))-before;assert len(paths)==1
  im=Image.open(paths.pop()).convert('RGB');assert im.size in[(320,200),(640,400)];im.resize((320,200),Image.Resampling.NEAREST).save(dest/(name+'.png'))
 with DebugSession(DEBUGGER,run,drive,program='LOAD.EXE /u '+('MCGA'if mode=='vga'else'EGA')+' /ns',cycles=200000,max_seconds=500)as d:
  d.wait_stopped(timeout=30);advance(d,4000);press(d,'ENTER');advance(d,1500);press(d,'LEFT');press(d,'ENTER');advance(d,1500);shot(d,'COUN');press(d,'DOWN')
  for car in CARS[3:]+CARS[:2]:press(d,'ENTER');advance(d,1000);shot(d,car)
  press(d,'DOWN');press(d,'DOWN');press(d,'ENTER');advance(d,400);shot(d,'AUDI-manual')

def extracted():
 GEN.mkdir(parents=True,exist_ok=True);catalog={}
 with zipfile.ZipFile(ROOT/'DOS/STUNTS11.zip')as archive:
  for name in ['SDCSEL.PVS','SDMAIN.PVS']:
   path=GEN/name;path.write_bytes(archive.read(name));dest=GEN/(name+'.unpacked');subprocess.run(command([ROOT/'third_party/stunpack/src/stunpack','-q','-f','dsi',path,dest]),check=True);catalog[name]=dict(resources(dest.read_bytes()))
  cars={c:{k:v.decode('ascii').rstrip('\0')for k,v in resources(archive.read('CAR'+c+'.RES'))if k in['edes','gnam','gsna']}for c in CARS};font=archive.read('FONTN.FNT')
 scene=catalog['SDCSEL.PVS'];pal=np.frombuffer(catalog['SDMAIN.PVS']['!pal'][16:],np.uint8).reshape(256,3);idx=shape(scene['stop'])['pixels'];table=np.frombuffer(scene['!eg0'][16:],np.uint8);y,x=np.indices(idx.shape)
 backgrounds={'vga':((pal[idx]<<2)|(pal[idx]>>4)),'ega':EGA[np.where((x+y)&1,table[idx]&15,table[idx]>>4)]}
 return backgrounds,cars,font

def clean_outline(raw,selected,reference=None):
 out=raw.copy();l,r,t,b=[display_buttons('car-selection')[selected][k]for k in['left','right','top','bottom']];t-=12;b-=12
 # Original full 1px flashing rectangle is replaced only in the editable import.
 reference=np.broadcast_to(out[t,l-1],out.shape)if reference is None else reference
 out[t,l:r+1]=reference[t,l:r+1];out[b,l:r+1]=reference[b,l:r+1];out[t:b+1,l]=reference[t:b+1,l];out[t:b+1,r]=reference[t:b+1,r]
 return out

def text_mask(text,font):
 mask=np.zeros((200,320),bool)
 for n,line in enumerate(text.split(']')):
  x=88
  for ch in line:
   offset=struct.unpack_from('<H',font,22+ord(ch)*2)[0];width=font[offset]
   for row,b in enumerate(font[offset+1:offset+9]):
    for bit in range(8):
     if b&(128>>bit):
      assert x+bit<221 and 116+n*8+row<193,'Car description exceeds DOS panel'
      mask[116+n*8+row,x+bit]=True
   x+=width
 return mask

def graph_runs(mask):
 data=bytearray()
 for x in range(39):
  col=mask[:,x];edges=np.diff(np.r_[False,col,False].astype(int));starts=np.where(edges==1)[0];ends=np.where(edges==-1)[0];data.append(len(starts))
  for a,b in zip(starts,ends):data.extend([int(a),int(b-a)])
 return bytes(data)

def bank_fit(sets):
 colours=sorted(set().union(*sets,set(FIXED.values())));bits={c:1<<i for i,c in enumerate(colours)};todo=list({sum(bits[c]for c in s)for s in sets});todo=[s for s in todo if not any(s!=t and s&t==s for t in todo)];fixed=sum(bits[c]for c in FIXED.values());memo=set();nodes=0
 def dfs(todo,banks):
  nonlocal nodes
  nodes+=1
  if nodes>100000:return None
  if not todo:return banks
  key=(tuple(sorted(todo)),tuple(sorted(banks[:2]))+(banks[2],))
  if key in memo:return None
  memo.add(key) # Keep bank-3 identity for the fixed selector/cursor slots.
  options=[[( (s|b).bit_count()-b.bit_count(),i)for i,b in enumerate(banks)if(s|b).bit_count()<=15]for s in todo]
  j=min(range(len(todo)),key=lambda j:(len(options[j]),-todo[j].bit_count()))
  for _,i in sorted(options[j]):
   new=banks.copy();new[i]|=todo[j];result=dfs(todo[:j]+todo[j+1:],new)
   if result:return result
  return None
 result=dfs(todo,[0,0,fixed])
 return [{c for c in colours if b&bits[c]}for b in result]if result else None

def palette_for(images):
 # Merge a colour globally, never independently per tile: flat areas cannot
 # acquire seams where adjacent tiles choose different approximations.
 q=[np.rint(a.astype(float)*7/255).astype(np.uint8)for a in images];merges=[]
 while True:
  sets=[]
  for a in q:
   padded=np.zeros((256,320,3),np.uint8);padded[16:216]=a
   for ty in range(2,27):
    for tx in range(40):sets.append(set(map(tuple,padded[ty*8:ty*8+8,tx*8:tx*8+8].reshape(-1,3)))-{(0,0,0)})
  banks=bank_fit(sets)
  if banks:break
  values,counts=np.unique(np.concatenate([a.reshape(-1,3)for a in q]),axis=0,return_counts=True);colours=list(map(tuple,values));protected={(0,0,0),(7,7,7),(0,0,5)}
  def same_family(a,b):
   if max(a)==min(a):return max(b)==min(b)
   if a[2]>max(a[:2]):return b[2]>max(b[:2])
   return b[2]<=max(b[:2])
  candidates=[(int(counts[i])*sum((int(a[k])-int(b[k]))**2 for k in range(3)),a,b)for i,a in enumerate(colours)if a not in protected for b in colours if a!=b and b!=(0,0,0)and same_family(a,b)]
  _,a,b=min(candidates);merges.append(dict(source=list(map(int,a)),target=list(map(int,b)),pixels=int(counts[colours.index(a)])))
  for image in q:image[np.all(image==a,axis=2)]=b
 palette=np.zeros((64,3),int);mappings=[]
 for i,colours in enumerate(banks):
  bank=i+1;mapping={(0,0,0):0};used=set()
  if bank==3:
   for slot,c in FIXED.items():palette[bank*16+slot]=c;mapping[c]=slot;used.add(slot)
  for c in sorted(colours):
   if c in mapping:continue
   slot=next(s for s in range(1,16)if s not in used);used.add(slot);palette[bank*16+slot]=c;mapping[c]=slot
  mappings.append(mapping)
 return palette,q,mappings,merges

def make_project(mode,car,arranged,raw,background,palette,mappings,chrome,cars,graph_data):
 ident=mode+'-'+car.lower();pool=[bytes(32)];lookup={bytes(32):0};maps=np.zeros((2,32,64),np.uint16);padded=np.zeros((256,320,3),np.uint8);padded[16:216]=arranged
 def add(a):
  data,flags=min((tile(flip(a,f)),f)for f in FLIPS)
  if data not in lookup:lookup[data]=len(pool);pool.append(data)
  return lookup[data]|flags
 for ty in range(2,27):
  for tx in range(40):
   a=padded[ty*8:ty*8+8,tx*8:tx*8+8];required=set(map(tuple,a.reshape(-1,3)));choices=[i for i,m in enumerate(mappings)if required<=m.keys()];assert choices
   bank=choices[0];indices=np.array([mappings[bank][tuple(c)]for c in a.reshape(-1,3)],np.uint8).reshape(8,8);maps[1,ty,tx]=add(indices)|((bank+1)<<13)
 corner=add(corner_pixels())|0xe000;alternate=add(corner_pixels(1))|0xe000;cursor=np.zeros((16,16),np.uint8);name=chrome['cursor_name']
 for x in range(2):
  for y in range(2):cursor[y*8:y*8+8,x*8:x*8+8]=untile(bytes.fromhex(chrome['patterns'][(name&2047)+x*2+y]))
 cursor=flip(cursor,name&0x1800);cursor_start=len(pool)
 for x in range(2):
  for y in range(2):pool.append(tile(cursor[y*8:y*8+8,x*8:x*8+8]))
 project=dict(format='stunts-menu-workshop-v1',menu_id='car-selection',variant=ident,width=320,height=224,map_width=64,map_height=32,vscroll=4,shadow_highlight=False,patterns=[b.hex()for b in pool],maps=maps.reshape(2,-1).astype(int).tolist(),palette_bands=np.repeat(palette[None,:,:],16,axis=0).tolist(),operator_mask='0'*71680,corner_name=int(corner),corner_alt_name=int(alternate),cursor_name=cursor_start|0xe000,selection=0,metadata=dict(source='Original DOS '+mode.upper(),car=car,car_name=cars[car]['gnam'],border=False,layout_adjustments={},background_plane='B',renderer_plane='A',renderer_palette=0,description=cars[car]['edes'],graph_runs_hex=graph_data.hex(),source_outline_removed=True))
 report,archive=export_zip(project);assert report['valid'],report;output=composite(project)[0]
 (OUT/(ident+'.project.json')).write_text(json.dumps(project,separators=(',',':'))+'\n');(OUT/(ident+'-vdp.zip')).write_bytes(archive)
 for suffix,a in [('',output)]:
  Image.fromarray(a).save(OUT/(ident+suffix+'.png'))
  if car=='COUN':Image.fromarray(a).resize((640,448),Image.Resampling.NEAREST).save(OUT/(ident+suffix+'-2x.png'))
 Image.fromarray(raw).save(OUT/(ident+'-source.png'));reference=np.zeros((224,320,3),np.uint8);reference[12:212]=raw;Image.fromarray(reference).save(OUT/(ident+'-reference.png'))
 return dict(id=ident,mode=mode,car=car,label=mode.upper()+' · '+cars[car]['gnam'],png=ident+'.png',reference=ident+'-reference.png',source=ident+'-source.png',**report)

def main():
 apply();require_source('project-renderer');p=argparse.ArgumentParser();p.add_argument('--capture-dos',action='store_true');a=p.parse_args();OUT.mkdir(parents=True,exist_ok=True);EVIDENCE.mkdir(parents=True,exist_ok=True)
 if a.capture_dos:
  for mode in ['vga','ega']:capture(mode)
 backgrounds,cars,font=extracted();chrome_path=ROOT/'work/menu-workshop/main-menu/coherent-sh.json';chrome=json.loads(chrome_path.read_text());rows=[];mode_reports={};typed=bytearray();glyphs=sorted(set(''.join(c['edes'].replace(']','')for c in cars.values())));font_data=bytearray([len(glyphs)])
 for ch in glyphs:
  o=struct.unpack_from('<H',font,22+ord(ch)*2)[0];font_data.extend(bytes([ord(ch)])+font[o:o+9])
 (OUT/'description-font.bin').write_bytes(font_data)
 graph_catalog={}
 for mode in ['vga','ega']:
  raw={c:np.array(Image.open(OUT/'dos'/mode/(c+'.png')).convert('RGB'))for c in CARS};clean={c:clean_outline(raw[c],0 if c=='COUN'else 1,raw['ANSX'if c=='COUN'else'COUN'])for c in CARS};template=clean['COUN'].copy();template[:103]=backgrounds[mode];panel=template[116,87].copy();template[116:192,88:220]=panel
  # Restore the exact shared graph grid under the curve using other cars' samples.
  blue=(0,0,170);curves={c:np.all(clean[c][117:182,28:67]==blue,axis=2)for c in CARS};grid=template[117:182,28:67].copy()
  scene=dict(resources((GEN/'SDCSEL.PVS.unpacked').read_bytes()));pal=dict(resources((GEN/'SDMAIN.PVS.unpacked').read_bytes()))['!pal'];rgb=np.frombuffer(pal[16:],np.uint8).reshape(256,3);grap=shape(scene['grap'])['pixels'];table=np.frombuffer(scene['!eg0'][16:],np.uint8);gy,gx=np.indices(grap.shape)
  graph_bg=((rgb[grap]<<2)|(rgb[grap]>>4))if mode=='vga'else EGA[np.where(((gx+24+gy+114)&1),table[grap]&15,table[grap]>>4)]
  grid[curves['COUN']]=graph_bg[3:68,4:43][curves['COUN']];template[117:182,28:67]=grid
  images=[]
  for c in CARS:
   image=template.copy();image[text_mask(cars[c]['edes'],font)]=0;image[117:182,28:67][curves[c]]=blue
   
   assert np.array_equal(image[103:],clean[c][103:]),'DOS lower UI reconstruction differs: '+mode+'/'+c
   images.append(image);runs=graph_runs(curves[c]);graph_catalog.setdefault(c,runs);assert graph_catalog[c]==runs,'VGA/EGA curves differ'
  palette,quant,mappings,merges=palette_for(images)
  for c,image,source in zip(CARS,quant,images):rows.append(make_project(mode,c,image,source,backgrounds[mode],palette.copy(),mappings,chrome,cars,graph_catalog[c]))
  mode_reports[mode]=dict(global_colour_merges=merges,background_colours=len(set(map(tuple,np.concatenate([a.reshape(-1,3)for a in quant])))),single_background_plane=True,no_shadow_highlight=True)
  # Auto/Manual label state is independent of car identity.
  manual=np.array(Image.open(OUT/'dos'/mode/'AUDI-manual.png'));Image.fromarray(clean_outline(manual,3,raw['COUN'])[162:178,230:316]).save(OUT/('transmission-manual-'+mode+'.png'))
  provenance=dict(source='emulator-framebuffer',desktop_capture=False,program='LOAD.EXE /u '+('MCGA'if mode=='vga'else'EGA')+' /ns',archive_sha256=SHA((ROOT/'DOS/STUNTS11.zip').read_bytes()),commands='work/car-menu-dos/catalog-'+mode+'/commands.jsonl',cars={c:SHA((OUT/'dos'/mode/(c+'.png')).read_bytes())for c in CARS},native_description_pixels_exact=True,native_graph_pixels_exact=True)
  (EVIDENCE/(mode+'-catalog.json')).write_text(json.dumps(provenance,indent=2)+'\n')
 for c in CARS:
  description=cars[c]['edes'].encode();graph=graph_catalog[c];typed.extend(c.encode()+struct.pack('>HH',len(description),len(graph))+description+graph)
 (OUT/'car-ui.bin').write_bytes(typed)
 report=dict(format='stunts-car-menu-mockup-v2',menu_id='car-selection',default_mode='vga-coun',modes=rows,cars=[dict(id=c,label=cars[c]['gnam'])for c in CARS],buttons=display_buttons('car-selection'),selector=selector_policy(),previous=[4,0,1,2,3],next=[1,2,3,4,0],navigation='vertical',mode_reports=mode_reports,car_ui_bytes=len(typed),description_font_bytes=len(font_data),shared_chrome_project_sha256=SHA(chrome_path.read_bytes()),source_tree_sha256=source_tree_sha256(),scope='Offline borderless layout study. Plane B owns room and per-car UI; plane A and palette 0 reserved for runtime 3D. No shadow/highlight. No sampled car pose is present in the mockup or exported assets. Typed descriptions and exact original graph runs cover all 11 cars. No linked runtime adapter, native integration or timing claim.')
 (OUT/'comparison.json').write_text(json.dumps(report,indent=2)+'\n');(EVIDENCE/'validation.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({**mode_reports,'car_ui_bytes':len(typed),'font_bytes':len(font_data)},indent=2))
if __name__=='__main__':main()
