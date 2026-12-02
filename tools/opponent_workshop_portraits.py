#!/usr/bin/env python3
"""Restore unclipped DOS portrait pixels, retaining current palettes/codecs."""
import argparse,copy,datetime,hashlib,json
from pathlib import Path
import numpy as np
from PIL import Image
from build_resources import apply
from capture_policy import require_source
from export_cockpits import decode as shape
from main_menu_study import tile,untile,flip
from menu_workshop_assets import unpack,composite,compile_project,export_zip
from opponent_workshop_polish import BASE,WORK,cache_budget
from portrait_study import load
from project_paths import ROOT,ARTIFACTS,source_tree_sha256

INPUTS=ARTIFACTS/'baselines/opponent-workshop/pre-portrait-repair'
OUT=BASE/'portraits'
ORIGIN=(112,18)
CLIP=(56,8,80,24)

def portrait_indices(source,palette):
 # Both portrait consumers retain the authored palette order and RGB3 rule.
 codes=np.array(list(range(1,16))+list(range(17,32)));rgb3=np.rint(source.astype(float)*7/255).astype(np.int16)
 palette=np.asarray(palette,dtype=np.int16)
 return codes[((rgb3[:,:,None,:]-palette[codes])**2).sum(-1).argmin(-1)]

def restore(project,source):
 before,_=composite(project);patterns,maps,palettes,mask=unpack(project)
 assert source.shape==(83,80,3)and project['vscroll']==0
 indices=portrait_indices(source,palettes[0])
 region=np.zeros((224,320),bool);region[16:101,112:192]=True;region[16:32,112:136]=False
 edits={}
 for y,x in zip(*np.where(region)):
  # Two rows of tile padding repeat the original first row. The actual 83
  # source rows stay at their original DOS-derived origin (112,18).
  code=int(indices[max(0,y-18),x-112]);ty,tx=int(y)//8,int(x)//8
  for plane,bank in [(0,0),(1,1)]:
   key=(plane,ty,tx);name=int(maps[key])
   if key not in edits:
    # The only tiles changing ownership were the old clipboard remnants.
    # All other protected padding already belongs to the portrait banks.
    if name>>13&3!=bank:assert ty in [2,3]and tx==17
    edits[key]=flip(untile(patterns[name&2047]),name&0x1800).copy()
   edits[key][y&7,x&7]=code%16 if code//16==bank else 0
  mask[y,x]=0
 lookup={raw:i for i,raw in enumerate(patterns)}
 for key,pixels in edits.items():
  raw=tile(pixels)
  if raw not in lookup:lookup[raw]=len(patterns);patterns.append(raw)
  maps[key]=lookup[raw]|(key[0]<<13)|0x8000
 result=copy.deepcopy(project);result.update(patterns=[raw.hex()for raw in patterns],maps=maps.reshape(2,-1).astype(int).tolist(),operator_mask=tile(mask).hex())
 after,actual=composite(result);assert np.array_equal(before[~region],after[~region]),'Non-portrait or clip pixel changed'
 assert result['palette_bands']==project['palette_bands'],'Existing palette changed'
 yy,xx=np.where(region);assert np.array_equal(actual[region],indices[np.maximum(0,yy-18),xx-112]),'Portrait source assignment differs'
 assert np.array_equal(mask[8:32,56:136],unpack(project)[3][8:32,56:136])
 result['updated_at']=datetime.datetime.now(datetime.timezone.utc).isoformat();detail=dict(source_origin=list(ORIGIN),source_size=[80,83],clip_rectangle=list(CLIP),top_tile_padding_rows=2,source_pixels_reconstructed=int(region.sum()),changed_pixels=int(np.any(after!=before,axis=2).sum()),palettes_exact=True,non_portrait_pixels_exact=True,clip_pixels_exact=True,source_palette_assignment_exact=True)
 result.setdefault('metadata',{})['portrait_source_repair']=detail;result['metadata']['opponent_polish']['top_clip_rectangle']=list(CLIP)
 return result,detail

def prepare(publish=False):
 from menu_workshop_server import revision,save_project
 require_source('project-renderer');OUT.mkdir(parents=True,exist_ok=True);collections,palette,_,hashes=load();projects=[];cases=[]
 revisions=json.loads((INPUTS/'revisions.json').read_text())
 for i in range(7):
  original=json.loads((INPUTS/f'runtime-{i}.json').read_text())
  if i:
   raw=collections['SDOSEL.PVS'][f'opp{i}'];source=palette[shape(raw)['pixels']];project,detail=restore(original,source);detail['source_resource']=f'SDOSEL.PVS:opp{i}';detail['source_shape_sha256']=hashlib.sha256(raw).hexdigest()
  else:project=copy.deepcopy(original);detail=dict(time_trial_unchanged=True)
  budget,_=compile_project(project);assert budget['valid'],budget;projects.append(project);cases.append(dict(opponent=i,**detail,budget=budget))
 allocation=cache_budget(projects);assert allocation['valid'],allocation
 if publish:assert all(revision(WORK/f'runtime-{r["opponent"]}.json')==r['revision']for r in revisions),'A newer user save exists and was preserved'
 for i,project in enumerate(projects):
  if i:project['metadata']['opponent_polish']['cache_budget']=allocation
  (OUT/f'runtime-{i}.project.json').write_text(json.dumps(project,separators=(',',':'))+'\n');Image.fromarray(composite(project)[0]).save(OUT/f'runtime-{i}.png');(OUT/f'runtime-{i}.zip').write_bytes(export_zip(project)[1])
  if publish and i:
   ok,_=save_project(project,WORK/f'runtime-{i}.json',revisions[i]['revision']);assert ok,'A newer user save exists and was preserved'
 panel=Image.new('RGB',(960,332))
 for i in range(1,7):
  before=composite(json.loads((INPUTS/f'runtime-{i}.json').read_text()))[0];after=composite(projects[i])[0]
  for row,a in enumerate([before,after]):panel.paste(Image.fromarray(a[18:101,112:192]).resize((160,166),Image.Resampling.NEAREST),((i-1)*160,row*166))
 panel.save(OUT/'comparison.png')
 report=dict(passed=True,source_tree_sha256=source_tree_sha256(),source_container_sha256=hashes['SDOSEL.PVS'],input_directory=str(INPUTS.relative_to(ROOT)),input_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(INPUTS.glob('runtime-*.json'))},cases=cases,cache_budget=allocation,published=publish,rom_unchanged=True,compression='Existing 4bpp H/V pattern deduplication and lossless word/row-word codecs; no decoder changes',scope='Workshop repair from original unclipped DOS bitmaps. The split-atlas ROM integration and timing are still pending.')
 (OUT/'report.json').write_text(json.dumps(report,indent=2)+'\n');return report

def main():
 apply();p=argparse.ArgumentParser(description=__doc__);p.add_argument('--publish',action='store_true');a=p.parse_args();print(json.dumps(prepare(a.publish),indent=2))
if __name__=='__main__':main()
