#!/usr/bin/env python3
"""Shared editable result UI sources; live clips, quotes and stats stay separate."""
import json,hashlib,copy,struct
from pathlib import Path
import numpy as np
from PIL import Image
from project_paths import ROOT,ARTIFACTS
from capture_policy import require_source
from menu_workshop_assets import composite,validate
from main_menu_study import tile,flip,FLIPS
from menu_selector import corner_pixels,policy
from portrait_study import load
SOURCE=ROOT/'assets/menu/results';UI=SOURCE/'ui';DELIVERY=ARTIFACTS/'delivery/main-menu/results'

def base_projects(car):
 UI.mkdir(exist_ok=True);cat=json.loads((SOURCE/'catalog.json').read_text());palette=cat['scenes'][0]['ui_palette'][:16]+car['palette'][48:64];rgb=np.array([[w>>1&7,w>>5&7,w>>9&7]for w in palette]);shared=json.loads((ARTIFACTS/'delivery/main-menu/car-selection/vga-coun.project.json').read_text());cursor=shared['cursor_name']&2047
 scenes=copy.deepcopy(cat['scenes']);neutral=copy.deepcopy(scenes[0]);neutral.update(id='neutral',opponent=0,view=0,x=0,y=0,w=0,h=0,tx=312,ty=16,tw=0,th=0,sequence=[1]);scenes.append(neutral)
 specs=[]
 for s in scenes:
  source=SOURCE/('1-1'if not s['view']else s['id']);original=np.array(Image.open(source/'dos.png').convert('RGB'));native=np.zeros((224,320,3),np.uint8);native[12:212]=original;owned=np.zeros((224,320),bool);owned[12:212]=True
  if not s['view']:native[15:109,3:318]=170
  ink=(native[:,:,1].astype(int)>native[:,:,0].astype(int)+32)&(native[:,:,2].astype(int)>native[:,:,0].astype(int)+32);ink[:16]=False;ink[112:]=False
  if s['view']:ink[s['y']:s['y']+s['h'],s['x']:s['x']+s['w']]=False
  native[ink]=170
  native[116:210,3:318]=170
  if s['view']:owned[s['y']:s['y']+s['h'],s['x']:s['x']+s['w']]=False
  specs.append((s['id'],native,owned,dict(kind='page',scene=s,quote_region=[8,16,s['tx']-8,96],stats_region=[40,112,240,80],controls_region=[3,186,315,24]),source/'dos.png'))
 for form,sourceid in [('continue','1-1'),('actions','1-2'),('trial','1-2')]:
  source=np.array(Image.open(SOURCE/sourceid/'dos.png').convert('RGB'));native=np.zeros((224,320,3),np.uint8);owned=np.zeros((224,320),bool);owned[186:210,3:318]=True;native[186:210,3:318]=170
  if form=='trial':
   for old,new in [(85,49),(165,129),(245,209)]:native[187:209,new:new+70]=source[175:197,old:old+70]
   native[190:206,132:196]=170
   _,_,fonts,_=load();widths,rows=fonts['FONTDEF'];x=129+(70-sum(widths[ord(c)]for c in'Drive'))//2
   for ch in'Drive':
    for y,bits in enumerate(rows[ord(ch)]):
     for bit in range(8):
      if bits&(128>>bit):native[194+y,x+bit]=0
    x+=widths[ord(ch)]
  else:
   for x in [129]if form=='continue'else[5,85,165,245]:native[187:209,x:x+70]=source[175:197,x:x+70]
  specs.append(('controls-'+form,native,owned,dict(kind='controls',form=form,controls_region=[3,186,315,24]),SOURCE/sourceid/'dos.png'))
 for variant,native,owned,info,reference in specs:
  path=UI/(variant+'.project.json')
  if path.exists():continue
  pixels=np.zeros((224,320),np.uint8);q=np.rint(native.astype(float)*7/255).astype(int);errors=((q[:,:,None,:]-rgb[16:])**2).sum(-1);errors[:,:,0]=32767;pixels[owned]=errors.argmin(-1)[owned]
  pool=[bytes(32)];lookup={bytes(32):0};names=np.zeros((2,32,64),np.uint16)
  for y in range(28):
   for x in range(40):
    raw,flags=min((tile(flip(pixels[y*8:y*8+8,x*8:x*8+8],f)),f)for f in FLIPS)
    if raw not in lookup:lookup[raw]=len(pool);pool.append(raw)
    names[1,y,x]=lookup[raw]|flags|0x6000
  cursor_name=len(pool)|0xe000;pool.extend(bytes.fromhex(v)for v in shared['patterns'][cursor:cursor+4]);corner=len(pool)|0xe000;pool.extend([tile(corner_pixels()),tile(corner_pixels(1))])
  colours=[[w>>1&7,w>>5&7,w>>9&7]for w in [0]*32+palette]
  p=dict(format='stunts-menu-workshop-v1',menu_id='results',variant=variant,width=320,height=224,map_width=64,map_height=32,vscroll=0,shadow_highlight=False,patterns=[v.hex()for v in pool],maps=names.reshape(2,-1).astype(int).tolist(),palette_bands=[colours for _ in range(16)],operator_mask='0'*71680,cursor_name=cursor_name,corner_name=corner,selection=0,metadata=dict(results=info,source_reference=str(reference.relative_to(ROOT)),dynamic_fields='Portraits, quotes and race statistics are live layers. Button graphics are shared components.'))
  validate(p);path.write_text(json.dumps(p,separators=(',',':'))+'\n')
 return scenes

def indexed(project):
 validate(project);assert not project['shadow_highlight']and not any(project['maps'][0]);assert project['vscroll']==0
 _,indices=composite(project);assert np.all((indices==0)|(indices//16==3)),'Result UI belongs to shared palette bank 3'
 return indices%16

def dialogue():
 path=SOURCE/'dialogue.json'
 if path.exists():return json.loads(path.read_text())
 collections,_,_,_=load();data={}
 for opponent in range(1,7):
  resources=collections[f'OPP{opponent}.PRE'];data[str(opponent)]={k[1:]:v.rstrip(b'\0').decode('ascii')for k,v in resources.items()if len(k)==4 and k[0]=='e'and k[1]in 'dv'and k[2]in '1234'}
 path.write_text(json.dumps(data,indent=2)+'\n');return data


def publish():
 """Publish immutable reset seeds and dynamic preview bindings, never drafts."""
 import shutil
 from portrait_test_assets import source_indices
 from menu_workshop_runtime import rgb_levels
 require_source('project-renderer');car=json.loads((ROOT/'generated/h40-menus/frontend/assets.json').read_text());scenes=base_projects(car);DELIVERY.mkdir(parents=True,exist_ok=True)
 _,_,fonts,_=load();(DELIVERY/'fonts.json').write_text(json.dumps({k:dict(widths=v[0],rows=v[1])for k,v in fonts.items()},separators=(',',':'))+'\n');(DELIVERY/'dialogue.json').write_text(json.dumps(dialogue(),separators=(',',':'))+'\n')
 modes=[]
 for path in sorted(UI.glob('*.project.json')):
  p=json.loads(path.read_text());p['output_rgb_levels']=rgb_levels();info=p['metadata']['results'];s=info.get('scene');ident=p['variant'];shutil.copyfile(path,DELIVERY/path.name)
  # Display profile is host-only, shared with the pinned RGB565 core.
  (DELIVERY/path.name).write_text(json.dumps(p,separators=(',',':'))+'\n');Image.fromarray(composite(p)[0]).save(DELIVERY/(ident+'.png'))
  source=ROOT/p['metadata']['source_reference'];shutil.copyfile(source,DELIVERY/(ident+'.dos.png'));reference=np.zeros((224,320,3),np.uint8);reference[12:212]=np.array(Image.open(source).convert('RGB'));Image.fromarray(reference).save(DELIVERY/(ident+'.reference.png'))
  row=dict(id=ident,label=ident if not s else ('Time Trial / no finish'if not s['view']else 'Opponent '+str(s['opponent'])+' · '+('player win'if s['view']==1 else'player lose')),png=ident+'.png',reference=ident+'.reference.png',source=ident+'.dos.png',kind=info['kind'])
  if s and s['view']:
   v=s['variants'][0];indices=source_indices((SOURCE/s['id']/'clip-4.raw').read_bytes(),v['patterns'],s['tw'],s['th'],v['poses']);frames=[]
   for i,pixels in enumerate(indices):
    output=np.zeros((*pixels.shape,4),np.uint8)
    for y in range(s['th']):
     pal=np.array(v['palettes'][y//16]);ix=pixels[y];bank=(ix-1)//15;slot=(ix-1)%15+1;codes=np.where(ix>0,bank*16+slot,0);words=pal[codes];rgb=np.stack([words>>1&7,words>>5&7,words>>9&7],axis=1);output[y,:,:3]=np.stack([np.array(rgb_levels()[c])[rgb[:,c]*2]for c in range(3)],axis=1);output[y,:,3]=255
    crop=output[s['y']-s['ty']:s['y']-s['ty']+s['h'],s['x']-s['tx']:s['x']-s['tx']+s['w']];name=ident+'-pose-'+str(i)+'.png';Image.fromarray(crop).save(DELIVERY/name);frames.append(name)
   row.update(frames=frames,sequence=[i-1 for i in s['sequence']],photo=[s['x'],s['y'],s['w'],s['h']])
  modes.append(row)
 from menu_layouts import result_buttons
 buttons=result_buttons();actions=result_buttons(1)
 selector=policy();selector.update(timing_mode='refresh',refresh_rates=dict(ntsc=53693175/(3420*262),pal=53203424/(3420*313)),phase_refreshes=dict(ntsc=18,pal=15))
 trial=result_buttons(2)
 comparison=dict(format='stunts-results-workshop-v1',menu_id='results',default_mode='1-1',modes=modes,buttons=buttons,actions=actions,trial=trial,previous=[0],next=[0],navigation='horizontal',selector=selector,dialogue_combinations=432,scope='Shared editable UI sources consumed by the ROM builder. Accepted looser IRQ4 clips and DOS live text are preview layers, excluded from project pixel exports.')
 (DELIVERY/'comparison.json').write_text(json.dumps(comparison,indent=2)+'\n')
 for a,b in [('menu_workshop.html','index.html'),('menu_workshop.js','workshop.js'),('menu_workshop_pixels.js','workshop-pixels.js'),('menu_workshop_results.js','workshop-results.js')]:shutil.copyfile(ROOT/'tools'/a,DELIVERY.parent/b)
 return comparison

if __name__=='__main__':
 import argparse
 from build_resources import apply
 apply();p=argparse.ArgumentParser(description=__doc__);p.add_argument('--publish',action='store_true',help='Refresh workshop reset seeds and previews from committed UI sources; working saves are preserved');a=p.parse_args();require_source('project-renderer')
 if a.publish:print(json.dumps(publish(),indent=2))
 else:
  car=json.loads((ROOT/'generated/h40-menus/frontend/assets.json').read_text());base_projects(car);print('Editable result UI sources prepared:',UI)
