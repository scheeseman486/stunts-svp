#!/usr/bin/env python3
"""Seed the opponent workshop from the accepted ROM, checked against its VDP."""
import argparse,hashlib,json,shutil,struct
from pathlib import Path
import numpy as np
from PIL import Image
from project_paths import ROOT,ARTIFACTS,source_tree_sha256
from build_resources import apply
from capture_policy import require_source
from portrait_codec import decode
from portrait_study import load
from portrait_test_assets import dos_reference
from menu_workshop_assets import FORMAT,validate,composite,compile_project
from menu_layouts import display_buttons
from menu_selector import policy
from h40_menu_runtime import Core
from h40_menu_qualification import isolated
from music_test_runtime import CORE_SHA

DELIVERY=ARTIFACTS/'delivery/main-menu'
OUT=DELIVERY/'opponent-selection'
EVIDENCE=ARTIFACTS/'evidence/opponent-workshop'
# Frozen pre-integration reset seeds remain a historical comparison oracle.
ROM=ARTIFACTS/'benchmarks/opponent-art-before/stunts-svp-h40-menus.bin'
META=ROM.with_name('build.json')

def rgb_levels():
 # The pinned core outputs RGB565. Match its 4-bit intensity expansion and
 # the framebuffer-to-RGB conversion, rather than brightening 14 to 255.
 return [[((v<<1)|(v>>3))*255//31 for v in range(15)],
         [((v<<2)|(v>>2))*255//63 for v in range(15)],
         [((v<<1)|(v>>3))*255//31 for v in range(15)]]

def selector_image(project,phase):
 # This is the historical ROM oracle. Its original selector origins stay
 # fixed; the workshop's later alignment correction is qualified separately.
 image,indices=composite(project);b=display_buttons('opponent-selection')[project['selection']];slot=4 if phase==0 else 8
 rgb=[project['output_rgb_levels'][c][project['palette_bands'][0][48+slot][c]*2]for c in range(3)]
 for x,y,flags in [(b['left'],b['top'],0),(b['right']-8,b['top'],1),(b['left'],b['bottom']-8,2),(b['right']-8,b['bottom']-8,3)]:
  for py in range(8):
   for px in range(8):
    sx=7-px if flags&1 else px;sy=7-py if flags&2 else py
    if (sx<2 and sy<7)or(sy<2 and sx<7):image[y+py,x+px]=rgb
 return image

def runtime_checks(rom,projects,region):
 require_source('emulator-framebuffer');q=Core(rom,region);q.ready(0);q.click(2);q.ready(2);q.click(2);q.ready(2);rows=[]
 for ident,p in enumerate(projects):
  if ident:q.click(1);q.ready(2)
  assert q.word(0x144)==ident
  q.focus(0);q.run(3);assert q.latest[2]==2
  v=q.vram();start=16+65536+8192+1+4+16+1024
  state=q.snapshot();regs=state[start+65536+256:start+65536+288]
  assert (regs[12]&0x89)==0x81 and regs[11]==0
  palette=np.frombuffer(state[start+65536:start+65536+128],'<u2')
  actual_palette=np.stack([palette&7,(palette>>3)&7,(palette>>6)&7],axis=1)
  assert np.array_equal(actual_palette,np.array(p['palette_bands'][0])),(ident,'CRAM mismatch')
  bases=[(regs[2]&56)<<10,(regs[4]&7)<<13]
  # Compare actual VRAM names/patterns, allowing the runtime's other dynamic
  # cache bank. Pattern IDs alone need not be equal after bank relocation.
  source=[bytes.fromhex(s)for s in p['patterns']]
  for plane,base in enumerate(bases):
   names=struct.unpack_from('>2048H',v,base)
   for y in range(28):
    for x in range(40):
     a,b=names[y*64+x],p['maps'][plane][y*64+x]
     assert a&0xf800==b&0xf800 and v[(a&2047)*32:(a&2047)*32+32]==source[b&2047],(ident,plane,x,y)
  path=OUT/(p['variant']+('.core.png'if region=='ntsc'else'.pal.core.png'));q.save(path);actual=np.array(Image.open(path).convert('RGB'))
  phases=[phase for phase in range(2)if np.array_equal(selector_image(p,phase),actual)]
  assert phases,(ident,region,'Workshop pixels differ from pinned-core output')
  rows.append(dict(opponent=ident,pixels_exact=True,cram_exact=True,visible_vram_exact=True,selector_phase=phases[0]))
 q.close();return dict(region=region,cases=rows)

def prepare():
 require_source('project-renderer');OUT.mkdir(parents=True,exist_ok=True);EVIDENCE.mkdir(parents=True,exist_ok=True)
 rom=ROM.read_bytes();meta=json.loads(META.read_text());rom_sha=hashlib.sha256(rom).hexdigest();assert rom_sha==meta['rom_sha256'] and len(rom)==2097152
 assets={a['name']:a for a in meta['assets']}
 def unpack(name):
  a=assets[name];data=rom[a['address']:a['address']+a['bytes']];assert hashlib.sha256(data).hexdigest()==a['sha256']
  return decode(data,meta['pages'][name]['words'])
 common=unpack('opponent_common');assert len(common)//32==meta['pages']['opponent_layout']['common_tiles']
 cursor=rom[meta['symbols']['ui_cursor']:meta['symbols']['ui_cursor']+128];corner=rom[meta['symbols']['ui_corner']:meta['symbols']['ui_corner']+32]
 collections,*_=load();names=['Time Trial']+[' '.join(collections[f'OPP{i}.PRE']['edes'].split(b'\0')[0].decode('ascii').split(']]',1)[0].split(']'))for i in range(1,7)]
 projects=[];modes=[]
 for ident,name in enumerate(names):
  data=unpack('opponent'+str(ident));count=struct.unpack_from('>H',data)[0];palette=struct.unpack_from('>64H',data,8);at=136+count*32
  patterns=[(common+data[136:at])[i:i+32].hex()for i in range(0,len(common)+count*32,32)]
  assert len(patterns)<1408;patterns+=['00'*32]*(1408-len(patterns));patterns += [cursor[i:i+32].hex()for i in range(0,128,32)]+[corner.hex()]
  colours=[[v>>1&7,v>>5&7,v>>9&7]for v in palette];maps=list(struct.unpack_from('>4096H',data,at));variant='runtime-'+str(ident)
  p=dict(format=FORMAT,menu_id='opponent-selection',variant=variant,width=320,height=224,map_width=64,map_height=32,vscroll=0,shadow_highlight=False,patterns=patterns,maps=[maps[:2048],maps[2048:]],palette_bands=[colours for _ in range(16)],operator_mask='0'*71680,corner_name=0xe000|1412,cursor_name=0xe000|1408,selection=0,output_rgb_levels=rgb_levels(),metadata=dict(runtime=dict(opponent=ident,name=name,rom_sha256=rom_sha,core_sha256=CORE_SHA,source='Accepted ROM asset payloads; checked against actual VDP/CRAM/framebuffer',fixed_palette=True),border=False))
  validate(p);budget,files=compile_project(p);assert budget['valid'],budget
  (OUT/(variant+'.project.json')).write_text(json.dumps(p,separators=(',',':'))+'\n')
  Image.fromarray(composite(p)[0]).save(OUT/(variant+'.png'));Image.fromarray(selector_image(p,0)).save(OUT/(variant+'.preview.png'))
  original=dos_reference(ident,0);Image.fromarray(original).save(OUT/(variant+'.dos.png'));reference=np.zeros((224,320,3),np.uint8);reference[12:212]=original;Image.fromarray(reference).save(OUT/(variant+'.reference.png'))
  projects.append(p);modes.append(dict(id=variant,label=name,opponent=ident,png=variant+'.png',reference=variant+'.reference.png',source=variant+'.dos.png',budget=budget))
 runtime=[isolated(runtime_checks,ROM,projects,region)for region in ['ntsc','pal']]
 selector=policy();selector.update(timing_mode='refresh',refresh_rates=dict(ntsc=53693175/(3420*262),pal=53203424/(3420*313)),phase_refreshes=dict(ntsc=18,pal=15))
 comparison=dict(format='stunts-opponent-workshop-runtime-v1',menu_id='opponent-selection',default_mode='runtime-1',modes=modes,buttons=display_buttons('opponent-selection'),previous=[4,0,1,2,3],next=[1,2,3,4,0],navigation='horizontal',selector=selector,rom_sha256=rom_sha,core_sha256=CORE_SHA,scope='Editable native ROM patterns/maps/palettes; all seven states are pixel-exact against both regions of the pinned core. Original DOS references remain separate.')
 (OUT/'comparison.json').write_text(json.dumps(comparison,indent=2)+'\n')
 for a,b in [('menu_workshop.html','index.html'),('menu_workshop.js','workshop.js'),('menu_workshop_pixels.js','workshop-pixels.js')]:shutil.copy2(ROOT/'tools'/a,DELIVERY/b)
 report=dict(passed=True,source_tree_sha256=source_tree_sha256(),rom_sha256=rom_sha,core_sha256=CORE_SHA,states=len(projects),runtime=runtime,projects_from_rom=True,saved_projects_untouched=True)
 (EVIDENCE/'runtime.json').write_text(json.dumps(report,indent=2)+'\n');return report

def main():
 apply();argparse.ArgumentParser(description=__doc__).parse_args();print(json.dumps(prepare(),indent=2))
if __name__=='__main__':main()
