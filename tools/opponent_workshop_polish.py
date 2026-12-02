#!/usr/bin/env python3
"""Preserve the user's clip repair and make a cache-budgeted opponent study.

This edits workshop projects only. ROM-extracted reset seeds stay unchanged.
"""
import argparse,collections,copy,datetime,hashlib,json
from pathlib import Path
import numpy as np
from PIL import Image
from build_resources import apply
from capture_policy import require_source
from main_menu_study import tile,untile,flip,FLIPS
from menu_workshop_assets import unpack,composite,compile_project,export_zip
from project_paths import ROOT,ARTIFACTS,source_tree_sha256

BASE=ARTIFACTS/'delivery/main-menu/opponent-selection'
OUT=BASE/'edited'
WORK=ROOT/'work/menu-workshop/opponent-selection'

def canonical(raw):
 a=untile(raw)
 return min((tile(flip(a,f)),f)for f in FLIPS)

def write_cells(project,changes):
 patterns,maps,_,_=unpack(project);lookup={raw:i for i,raw in enumerate(patterns)}
 for key,(pixels,bank)in changes.items():
  raw,flags=canonical(tile(pixels))
  if raw not in lookup:lookup[raw]=len(patterns);patterns.append(raw)
  maps[key]=lookup[raw]|flags|(bank<<13)
 # Keep editor capacity by dropping unused patterns, including ROM address padding.
 used={0,project['corner_name']&2047,*range(project['cursor_name']&2047,(project['cursor_name']&2047)+4)}
 used.update(int(n)&2047 for n in maps.ravel());order=sorted(used);remap={n:i for i,n in enumerate(order)}
 result=copy.deepcopy(project);result['patterns']=[patterns[n].hex()for n in order]
 result['maps']=[[(int(n)&0xf800)|remap[int(n)&2047]for n in plane]for plane in maps.reshape(2,-1)]
 for key in ['corner_name','cursor_name']:result[key]=(project[key]&0xf800)|remap[project[key]&2047]
 return result

def emissions(project,palette):
 lut=np.array(project['output_rgb_levels']);tones=np.stack((palette,palette*2,palette+7),axis=1)
 return np.stack([lut[c,tones[:,:,c]]for c in range(3)],axis=2)

def clip(project,user):
 """Put the entire top clip in shared banks, on complete 8-pixel cells."""
 image,_=composite(user);pal=np.array(project['palette_bands'][0]);emit=emissions(project,pal)
 codes=[0]+list(range(33,48))+list(range(49,61));pixels=image[8:32,56:144]
 cost=((pixels[:,:,None,:].astype(float)-emit[codes,1])**2).sum(-1)
 assigned=np.array(codes)[cost.argmin(-1)];changes={}
 for y in range(1,4):
  for x in range(7,18):
   a=assigned[(y-1)*8:y*8,(x-7)*8:(x-6)*8]
   for plane,bank in [(0,2),(1,3)]:changes[plane,y,x]=(np.where(a//16==bank,a%16,0).astype('uint8'),bank)
 # The saved clip's lower edge also cleans up the common sheet's first row.
 up,um,_,_=unpack(user)
 for x in range(7,14):
  for plane in range(2):
   n=int(um[plane,4,x]);changes[plane,4,x]=(flip(untile(up[n&2047]),n&0x1800),n>>13&3)
 result=write_cells(project,changes)
 assert np.all((np.array(result['maps']).reshape(2,32,64)[:,1:4,7:18]>>13&3)>=2)
 return result

def colour_plan(project):
 before,_=composite(project);source=np.array(Image.open(BASE/'runtime-1.reference.png').convert('RGB'))
 # Match the source's brightness to the pinned core's normal white, without
 # changing hues. Raw DOS pixels remain separately available for comparison.
 target=source.astype(float)*(238/255);roi=np.zeros((224,320),bool);roi[12:190,200:320]=True
 colours,inverse,weights=np.unique(target[roi],axis=0,return_inverse=True,return_counts=True)
 palette=np.array(project['palette_bands'][0])
 # These wood-bank entries have no visible users outside the repaint area
 # in any of the seven source projects (also checked after reconstruction).
 # Reserve normal-intensity shades for the bright wood grain; the watch
 # retains the shared UI blues/greys, including its mixed rim/wood cells.
 for slot,colour in zip([35,38,44,45,46,47],[[6,3,1],[6,4,1],[7,4,1],[0,0,7],[0,0,6],[7,0,0]]):palette[slot]=colour
 palette[61:64]=[[7,0,0],[0,0,6],[0,0,4]]
 emit=emissions(project,palette);chosen=[];normal=[];levels=[];gains=[]
 for c in colours:
  # Every identical source colour receives one output, independent of tile
  # boundaries, including the left edge of the watch and its blue bezel.
  blue=c[2]>c[0]+20 and c[2]>c[1]+15;grey=max(c)-min(c)<8;red=c[0]>70 and c[1]<35 and c[2]<35
  codes=[0]+list(range(49,64))if blue or grey or red else[0]+list(range(33,48))
  costs=((c-emit[codes])**2).sum(-1);best=int(costs.argmin());n=int(costs[:,1].argmin())
  # The four dominant DOS wood tones encode fine dark grain plus two bright
  # grain levels. Merge the dark/middle grain and explicitly retain the two
  # lighter levels; RGB least squares alone collapses those bright lines.
  raw=np.rint(c*255/238).astype(int);wood=raw[0]>raw[1]*1.25 and raw[1]>raw[2]*1.4
  forced=None
  if wood:
   if tuple(raw)in [(170,101,20),(199,121,28)]:forced=35
   elif tuple(raw)==(227,138,32):forced=38
   elif tuple(raw)==(255,158,40):forced=44
   elif raw[0]<170:
    dark=[40,42,43];forced=dark[int(((c-emit[dark,1])**2).sum(-1).argmin())]
  if forced is not None:
   chosen.append(forced);levels.append(1);normal.append(forced);gains.append(0);continue
  luminance=float(c@np.array([.2126,.7152,.0722]));priority=.25+3*(luminance/238)**2
  chosen.append(codes[best//3]);levels.append(best%3);normal.append(codes[n]);gains.append((costs[n,1]-costs.ravel()[best])*weights[len(gains)]*priority)
 return dict(before=before,target=target,roi=roi,colours=colours,inverse=inverse,weights=weights,palette=palette,chosen=np.array(chosen),normal=np.array(normal),levels=np.array(levels),gains=np.array(gains))

def right(project,plan,enabled):
 _,indices=composite(project);roi=plan['roi'];inverse=plan['inverse'];chosen=np.where(enabled,plan['chosen'],plan['normal']);levels=np.where(enabled,plan['levels'],1)
 indices[roi]=chosen[inverse];mask=np.zeros((224,320),np.uint8);intensity=levels[inverse];mask[roi]=np.where(intensity==1,0,np.where(intensity==0,15,14))
 changes={}
 for y in range(0,24):
  for x in range(25,40):
   a=indices[y*8:y*8+8,x*8:x*8+8]
   for plane,bank in [(0,2),(1,3)]:changes[plane,y,x]=(np.where(a//16==bank,a%16,0).astype('uint8'),bank)
 result=write_cells(project,changes);result['maps']=[[n|0x8000 for n in m]for m in result['maps']]
 result['shadow_highlight']=True;result['operator_mask']=tile(mask).hex();result['palette_bands']=[plan['palette'].astype(int).tolist()for _ in range(16)]
 # Portrait palettes vary; the two shared banks alone come from the colour plan.
 for pal,original in zip(result['palette_bands'],project['palette_bands']):pal[:32]=copy.deepcopy(original[:32])
 return result

def cache_residency(sets):
 """Shared offline residency plan; return patterns, not just its footprint."""
 uses=collections.Counter(k for s in sets for k in s);reused={k for k,n in uses.items()if n>=2};initial=[len(s-reused)for s in sets];best=None
 # Reuse in two of seven pages does not require permanent RAM residency.
 # Remove such patterns while the actual worst-case dynamic bank stays the
 # same size. ROM source bytes can still be shared; the RAM plan is separate.
 first=(max(initial)+7)//8*8
 for limit in range(first,first+65,8):
  resident=reused.copy();dynamic=initial.copy();groups=collections.defaultdict(set)
  for raw in resident:groups[tuple(i for i,s in enumerate(sets)if raw in s)].add(raw)
  while True:
   choices=[(sum(1/(limit-dynamic[i]+1)for i in key),len(key),key)for key,items in groups.items()if items and all(dynamic[i]<limit for i in key)]
   if not choices:break
   key=min(choices)[2];count=min(len(groups[key]),*(limit-dynamic[i]for i in key));removed=sorted(groups[key])[:count];resident.difference_update(removed);groups[key].difference_update(removed)
   for i in key:dynamic[i]+=count
  stride=(max(dynamic)+7)//8*8;score=len(resident)+2*stride
  if best is None or score<best[0]:best=(score,len(resident),dynamic,stride,hashlib.sha256(b''.join(sorted(resident))).hexdigest());chosen=resident.copy()
 return best,chosen,len(reused)

def cache_budget(projects):
 sets=[]
 for p in projects:
  patterns,maps,_,_=unpack(p);sets.append({canonical(patterns[int(n)&2047])[0]for n in maps.ravel()})
 best,_,reused=cache_residency(sets)
 cache,common,dynamic,stride,resident_sha=best
 report,files=compile_project(projects[1]);sprites=json.loads(files['sprites.json']);raw=files['patterns.bin'];chunks={}
 for s in sprites:
  if s['kind']!='operator':continue
  count=s['w']*s['h']//64;start=(s['name']&2047)*32;chunk=raw[start:start+count*32];chunks[chunk]=count
 # Reserve four cursor patterns and both flashing-corner patterns at 1408.
 # Allocate whole sprite
 # chunks, not scattered individual tiles, into the holes around them.
 # Keep both dynamic banks below the alternate map. Static artwork may be
 # split around that map and the UI into the upper pattern region. This is
 # an integration allocation plan, not the current ROM's contiguous atlas.
 low_common=max(0,1280-stride*2);high_common=max(0,common-low_common)
 holes=[max(0,low_common-common),max(0,1536-1414-high_common)];remaining=holes.copy();fits=stride*2<=1280 and high_common<=1536-1414
 for count in sorted(chunks.values(),reverse=True):
  choices=[i for i,n in enumerate(remaining)if n>=count]
  if not choices:fits=False;break
  i=min(choices,key=lambda i:remaining[i]);remaining[i]-=count
 return dict(valid=bool(fits),common_patterns=common,rom_reused_patterns=reused,resident_common_sha256=resident_sha,resident_common_reselection_required=common!=reused,dynamic_patterns=dynamic,bank_stride=stride,two_portrait_cache_patterns=cache,operator_patterns=sum(chunks.values()),operator_sprites=len([s for s in sprites if s['kind']=='operator']),ui_patterns=6,physical_pattern_limit=1536,reserved_map_patterns=128,usable_pattern_count=1408,ui_fixed_base=1408,static_patterns_above_ui=high_common,split_static_atlas_required=bool(high_common),overlay_holes=holes,overlay_holes_free=remaining,patterns_with_both_portrait_banks=cache+6+sum(chunks.values()))

def prepare(user_path,publish=False):
 from menu_workshop_server import save_project,revision
 require_source('project-renderer');user=json.loads(user_path.read_text());assert user['variant']=='runtime-1'
 seeds=[json.loads((BASE/f'runtime-{i}.project.json').read_text())for i in range(7)]
 revisions=[revision(WORK/f'runtime-{i}.json')for i in range(7)]
 user_sha=hashlib.sha256(user_path.read_bytes()).hexdigest();inputs=ARTIFACTS/'baselines/opponent-workshop'/user_sha
 if not inputs.exists():
  originals=[json.loads((WORK/f'runtime-{i}.json').read_text())if(WORK/f'runtime-{i}.json').exists()else seeds[i]for i in range(7)]
  assert all(not p.get('metadata',{}).get('opponent_polish')for p in originals),'Retain the pre-polish inputs before regenerating enhanced saves'
  originals[1]=user;inputs.mkdir(parents=True)
  for i,p in enumerate(originals):(inputs/f'runtime-{i}.json').write_text(json.dumps(p,separators=(',',':'))+'\n')
 originals=[json.loads((inputs/f'runtime-{i}.json').read_text())for i in range(7)]
 if publish and revisions[1]:assert revisions[1]==user_sha,'A newer workshop save exists. Use it as the input before publishing.'
 assert all(not p.get('metadata',{}).get('opponent_polish')for p in originals),'Start from the retained pre-polish inputs, not an already polished save'
 originals[1]=user;clipped=[clip(p,user)for p in originals];plan=colour_plan(clipped[1]);enabled=plan['levels']!=1
 # Drop complete source-colour groups, never parts of a flat area, until
 # both portrait caches AND contiguous operator sprite patterns fit.
 attempts=[]
 while True:
  projects=[right(p,plan,enabled)for p in clipped];budget=cache_budget(projects);attempts.append(dict(effect_colours=int(enabled.sum()),**budget))
  if budget['valid']:break
  choices=np.flatnonzero(enabled);assert len(choices),'Even the normal-colour reconstruction exceeds the resident cache budget'
  # Remove the lowest brightness-weighted benefit per pixel. The dedicated
  # bright wood tones are normal-intensity artwork and cannot be discarded.
  group=plan['inverse'];score=[]
  for i in choices:
   count=max(1,int(np.count_nonzero(group==i)))
   score.append((plan['gains'][i]/count,int(i)))
  enabled[min(score)[1]]=False
 OUT.mkdir(parents=True,exist_ok=True);rows=[];user_rgb,_=composite(user);seed_rgb,_=composite(seeds[1]);protected=np.any(user_rgb!=seed_rgb,axis=2)
 for i,p in enumerate(projects):
  before,_=composite(originals[i]);after,_=composite(p);roi=plan['roi'];allowed=roi.copy();allowed[8:32,56:144]=True;allowed[32:40,56:112]=True
  assert np.array_equal(before[~allowed],after[~allowed]),('Unrelated artwork changed',i)
  if i==1:assert np.array_equal(after[protected],user_rgb[protected]),'User pixel edits changed'
  _,names=composite(p);assert np.all((names[8:32,56:144]//16>=2)|(names[8:32,56:144]==0))
  # All source-colour matches inside the pass must remain identical across
  # tile boundaries. This includes all blue bezel shades.
  unique_counts=[len(np.unique(after[roi][plan['inverse']==j],axis=0))for j in range(len(plan['colours']))];assert max(unique_counts)==1
  region_before=before[roi].astype(float);region_after=after[roi].astype(float);target=plan['target'][roi]
  export,archive=export_zip(p);assert export['valid'],export
  grain={}
  for name,rgb in [('base',[199,121,28]),('light',[227,138,32]),('brightest',[255,158,40])]:
   j=int(np.abs(plan['colours']-np.array(rgb)*(238/255)).sum(-1).argmin());region=plan['inverse']==j;outputs=np.unique(after[roi][region],axis=0);assert len(outputs)==1;grain[name]=outputs[0].astype(int).tolist()
  luma=[float(np.array(grain[name])@np.array([.2126,.7152,.0722]))for name in ['base','light','brightest']];assert luma[0]<luma[1]<luma[2],('Bright grain collapsed',i)
  row=dict(opponent=i,budget=export,rmse_before=float(np.sqrt(((region_before-target)**2).mean())),rmse_after=float(np.sqrt(((region_after-target)**2).mean())),colours_before=len(np.unique(before[roi],axis=0)),colours_after=len(np.unique(after[roi],axis=0)),wood_grain_rgb=grain,wood_grain_luminance=luma,bright_wood_detail_preserved=True,source_colour_outputs_max=max(unique_counts),unrelated_pixels_exact=True,user_pixels_exact=i==1,clip_uses_shared_banks_only=True)
  p['updated_at']=datetime.datetime.now(datetime.timezone.utc).isoformat();p.setdefault('metadata',{})['opponent_polish']=dict(user_source_sha256=hashlib.sha256(user_path.read_bytes()).hexdigest(),top_clip_rectangle=[56,8,88,24],colour_rectangle=[200,12,120,178],scope='Workshop proposal; ROM unchanged',cache_budget=budget)
  (OUT/f'runtime-{i}.project.json').write_text(json.dumps(p,separators=(',',':'))+'\n');Image.fromarray(after).save(OUT/f'runtime-{i}.png');(OUT/f'runtime-{i}.zip').write_bytes(export_zip(p)[1]);rows.append(row)
  if publish:
   path=WORK/f'runtime-{i}.json';saved,_=save_project(p,path,revisions[i]);assert saved,'A newer workshop save exists; it was preserved'
 comparison=Image.new('RGB',(960,224));comparison.paste(Image.fromarray(user_rgb),(0,0));comparison.paste(Image.fromarray(composite(projects[1])[0]),(320,0));comparison.paste(Image.open(BASE/'runtime-1.reference.png'),(640,0));comparison.save(OUT/'comparison.png')
 report=dict(passed=True,source_tree_sha256=source_tree_sha256(),input=str(user_path.relative_to(ROOT)),input_sha256=user_sha,retained_inputs=str(inputs.relative_to(ROOT)),protected_user_pixels=int(protected.sum()),cache_budget=budget,attempts=attempts,cases=rows,published=publish,rom_unchanged=True,scope='Offline workshop and resident-pattern allocation; no linked code size or live timing claim')
 (OUT/'report.json').write_text(json.dumps(report,indent=2)+'\n');return report

def main():
 apply();p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input',type=Path,required=True);p.add_argument('--publish',action='store_true');a=p.parse_args();print(json.dumps(prepare(a.input.resolve(),a.publish),indent=2))
if __name__=='__main__':main()
