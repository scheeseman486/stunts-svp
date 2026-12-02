#!/usr/bin/env python3
"""Shared menu integration checks on the exact project-pinned core."""
import argparse,json,struct,hashlib,subprocess
from pathlib import Path
from project_paths import ROOT,BUILD,GENERATED,ARTIFACTS,source_tree_sha256
from build_resources import apply,command
from capture_policy import require_source
from h40_menu_runtime import Core
from music_test_runtime import CORE_SHA
from portrait_codec import decode
from gx_build import link_frontend
from editor_baked_validation import symbols

OUT=ARTIFACTS/'evidence/h40-menus'
ROM=BUILD/'h40-menus/frontend/stunts-svp-h40-menus.bin'
META=BUILD/'h40-menus/frontend/build.json'
def save_actions(q,path):path.write_text(''.join(' '.join(map(str,row))+'\n'for row in q.actions))
def palette_irq(q,meta):
 a=meta['game_symbols']['editor_workspace']+4096
 for _ in range(2):
  if not q.word(a+4):break
  q.run()
 assert q.word(a+4)==0
 p=q.long(a)-84;events=[]
 for j in range(3):
  r=[q.word(p+j*28+i*2)for i in range(14)];target=104+j*4
  assert r[0]>>8==r[13]>>8==target,(j,[hex(x)for x in r])
  assert r[10]>>8==r[11]>>8 and r[10]>>8 in [target-1,target] and all(r[i]&255>=0xa0 for i in [0,10,11,13]),(j,[hex(x)for x in r])
  events.append(dict(early=[r[10],r[11]],burst=[r[0],r[13]]))
 return events

def integration(region,meta):
 q=Core(ROM,region);dest=OUT/region;dest.mkdir(parents=True,exist_ok=True);transitions=[];performances=[]
 def ready(page,start=None):q.ready(page);transitions.append(dict(page=page,frames=q.frames-(start or q.frames)))
 ready(0);q.run(20)
 # Verify saved artwork and operator patterns/maps byte-for-byte in VRAM.
 gen=GENERATED/'h40-menus/frontend';pages=json.loads((gen/'menus.json').read_text());raw=decode((gen/'main.wzc').read_bytes(),pages['main']['words']);n,ns=struct.unpack_from('>HH',raw);pos=136+ns*8;v=q.vram();assert v[:n*32]==raw[pos:pos+n*32];assert v[0xc000:0xd000]==raw[pos+n*32:pos+n*32+4096];assert v[0xe000:0xf000]==raw[-4096:];q.save(dest/'main.png')
 # Options is explicitly a stub; pressing it must leave the page and score.
 q.click(4);q.run(10);assert q.word(0x140)==0
 begin=q.frames;q.click(1);ready(1,begin);q.run(60);q.save(dest/'car.png')
 # All seven paints, original Auto/Manual label and selection wrap.
 q.click(3,True);q.ready(1);q.run(12);assert q.word(0x11c)==1
 q.click(3,True);q.ready(1);q.run(12);assert q.word(0x11c)==0
 for paint in range(1,8):q.click(4,True);q.run(12);assert q.word(0x146)==paint%7
 for _ in range(11):
  car=q.word(0x104);q.run(30);start=q.word(0x10a);frames=q.frames;q.run(360);performances.append(dict(opponent_mode=False,car=car,frames=q.word(0x10a)-start,refreshes=q.frames-frames));q.click(1,True);ready(1)
 q.click(2,True);q.ready(1);assert q.word(0x106)==1;q.click(1,True);q.ready(1);assert q.word(0x106)==2
 q.click(0,True);ready(0);q.click(2);ready(2);q.save(dest/'opponent.png')
 for ident in range(2,7):q.click(1);ready(2);assert q.word(0x144)==ident
 q.click(1);ready(2);assert q.word(0x144)==0;q.click(0);ready(2);assert q.word(0x144)==6
 begin=q.frames;q.click(3);ready(3,begin);q.run(60);irq=palette_irq(q,meta);q.save(dest/'opponent-car.png')
 for _ in range(11):
  car=q.word(0x104);q.run(20);start=q.word(0x10a);frames=q.frames;q.run(360);performances.append(dict(opponent_mode=True,car=car,frames=q.word(0x10a)-start,refreshes=q.frames-frames));palette_irq(q,meta);q.click(1,True);ready(3)
 # Choose a non-default opponent car and paint and verify the actual race config.
 q.click(1,True);q.ready(3);q.click(4,True);q.run(20);assert q.word(0x106)==1;q.click(0,True);ready(2);q.click(4);ready(0)
 q.click(3);q.wait(lambda:q.word(0xc4)==3);q.run(180);s=symbols(BUILD/'h40-menus/base/live.elf');assert q.word(s['editor_error']['address'])==0
 # Help opens twice in one edit session while the menu music remains resident.
 q.press(8);q.press(8)
 for _ in range(4):q.press(7)
 q.press(1);q.run(120);q.save(dest/'editor-help.png');q.press(0);q.run(20);q.press(1);q.run(120);q.press(0);q.run(20);assert q.word(s['editor_error']['address'])==0
 q.press(3);ready(0);assert q.word(meta['game_symbols']['editor_custom_active'])==1
 # Re-entering Track retains the current edited/loaded map.
 q.click(3);q.wait(lambda:q.word(0xc4)==3);q.run(60);q.press(3);ready(0)
 music_trace=list(q.trace);z=q.snapshot()[16+65536:16+65536+8192];assert z[0x1e00]==0x4d and not z[0x1e08]
 q.click(0);q.wait(lambda:q.word(0xc4)==2);q.run(400);assert q.word(meta['game_symbols']['state']+320)>=100
 cfg=meta['game_symbols']['gameconfig'];b=lambda a:q.memory[(a&65535)^1]
 assert bytes(b(cfg+i)for i in range(4))==b'COUN';assert b(cfg+5)==1 and b(cfg+6)==6;assert bytes(b(cfg+7+i)for i in range(4))==b'AUDI';assert b(cfg+11)==1
 z=q.snapshot()[16+65536:16+65536+8192];base=(BUILD/'h40-menus/base/stunts-svp-play.bin').read_bytes();a=meta['game_symbols']['z80_sound_image'];assert z[:0x1800]==base[a:a+0x1800]
 # Return from gameplay and confirm the resident music driver starts again.
 q.pause_main();q.run(90);assert q.snapshot()[16+65536+0x1e00]==0x4d
 save_actions(q,dest/'actions.txt');q.close()
 observed=subprocess.run(command([BUILD/'h40-menus/gx-menus',ROM,region,dest/'actions.txt',GENERATED/'h40-menus/frontend',0]),cwd=ROOT,capture_output=True,text=True);(dest/'hardware.log').write_text(observed.stdout+observed.stderr);assert observed.returncode==0,(observed.stdout[-2500:],observed.stderr);hardware=json.loads(observed.stdout.strip().splitlines()[-1]);assert hardware['passed'] and hardware['cram_writes']>0 and hardware['max_poll_gap_ms']<22
 first,last=music_trace[0],music_trace[-1];elapsed=(last[0]-first[0])/q.fps;clock_error=last[1]-first[1]-elapsed*100;assert abs(clock_error)<3,(region,clock_error)
 return dict(region=region,frames=q.frames,transitions=transitions,performances=performances,irq=irq,hardware=hardware,music_seconds=elapsed,music_clock_error_ticks=clock_error,main_art_vram_exact=True,all_seven_paints=True,editor_help_reopens=True,editor_map_retained=True,race_settings_verified=True,gameplay_driver_replacement_verified=True)

def mouse(kind,meta,region='ntsc'):
 q=Core(ROM,region,mouse=kind);q.ready(0);q.run(10);q.mouse_click(85,110);q.ready(1);q.mouse_click(270,202);q.run(20);assert q.word(0x146)==1;q.mouse_click(270,184);q.ready(1);q.run(15);assert q.word(0x11c)==1;q.mouse_click(270,148);q.ready(1);q.run(20);assert q.word(0x106)==3;q.mouse_click(270,166);q.ready(1);q.run(20);assert q.word(0x106)==2;q.mouse_click(270,130);q.ready(0);q.mouse_click(30,150);q.ready(2);q.mouse_click(104,199);q.ready(2);assert q.word(0x144)==2;q.mouse_click(216,199);q.ready(3);q.run(60);palette_irq(q,meta);q.mouse_click(270,130);q.ready(2);q.mouse_click(160,199);q.ready(2);assert q.word(0x144)==0;q.mouse_click(216,199);q.run(30);assert q.word(0x140)==2;q.mouse_click(272,199);q.ready(0)
 if kind==2:
  q.click(0);q.wait(lambda:q.word(0xc4)==2);q.run(400);cfg=meta['game_symbols']['gameconfig'];assert q.memory[((cfg+6)&65535)^1]==0;assert q.word(meta['game_symbols']['state']+320)>=100
 path=OUT/(region+'-mouse-'+str(kind)+'.actions');save_actions(q,path);frames=q.frames;q.close();r=subprocess.run(command([BUILD/'h40-menus/gx-menus',ROM,region,path,GENERATED/'h40-menus/frontend',kind]),capture_output=True,text=True,check=True);(OUT/(region+'-mouse-'+str(kind)+'.log')).write_text(r.stdout+r.stderr);return dict(kind=kind,region=region,frames=frames,passed=True,hardware=json.loads(r.stdout.strip().splitlines()[-1]))

def isolated(fn,*args):
 # A fresh process owns each libretro lifecycle; the core is never reinitialized
 # in an already-used host process. Calls remain strictly sequential.
 import multiprocessing,traceback
 ctx=multiprocessing.get_context('fork');reader,writer=ctx.Pipe(False)
 def execute():
  try:writer.send((True,fn(*args)))
  except BaseException:writer.send((False,traceback.format_exc()))
  finally:writer.close()
 process=ctx.Process(target=execute);process.start();writer.close()
 try:ok,result=reader.recv()
 finally:process.join();reader.close()
 assert process.exitcode==0 and ok,result
 return result

def paint_reference(meta):
 original=ROM.read_bytes();results=[]
 for paint in range(7):
  reference=bytearray(original)
  for model in meta['showroom']['models']:
   for i in range(model['faces']):
    pos=model['faces_address']+i*16;face=list(struct.unpack_from('>8H',reference,pos));assert face[1]&128
    flags,pattern=struct.unpack_from('>HH',original,face[2]*2+paint*4);face[1]=(face[1]&0xff7b)|flags;face[2]=pattern
    if face[0]==12:
     for j in [5,6]:face[j]=struct.unpack_from('>H',original,face[j]*2+paint*4+2)[0]
    struct.pack_into('>8H',reference,pos,*face)
  struct.pack_into('>H',reference,0x18e,sum(x[0]for x in struct.iter_unpack('>H',reference[0x200:]))&65535);path=BUILD/'h40-menus'/('paint-reference-'+str(paint)+'.bin');path.write_bytes(reference)
  def gather(control,rom,fixtures):
   q=Core(rom);q.ready(0);q.click(1);q.ready(1)
   for _ in range(paint):q.click(4,True);q.run(6)
   for _ in range(11):
    car=q.word(0x104);q.run(20);seen=set();limit=500
    while len(seen)<12 and limit:
     angle=q.word(0x118);key=(car,angle)
     if control:
      if key in fixtures:assert q.car_pixels()==fixtures[key],('paint mismatch',paint,key);seen.add(angle)
     elif angle not in seen:fixtures[key]=q.car_pixels();seen.add(angle)
     q.run();limit-=1
    assert len(seen)==12,(paint,car,control,len(seen));q.click(1,True);q.ready(1)
   q.close();return len(fixtures)if control else fixtures
  fixtures=isolated(gather,False,ROM,{})
  checked=isolated(gather,True,path,fixtures)
  print('Paint',paint,'pixel-exact views',checked,flush=True)
  results.append(dict(paint=paint,pixel_exact_views=checked,control='Identical geometry with material tokens resolved into ordinary native face patterns before execution.'))
 return results

def main():
 apply();require_source('emulator-framebuffer');p=argparse.ArgumentParser();p.add_argument('--paint-only',action='store_true');a=p.parse_args();OUT.mkdir(parents=True,exist_ok=True);meta=json.loads(META.read_text());link_frontend(ROOT/'tools/gx_h40_menus.c',BUILD/'h40-menus/gx-menus')
 if a.paint_only:report=dict(paints=paint_reference(meta))
 else:
  report=dict(regions=[isolated(integration,r,meta)for r in ['ntsc','pal']],mice=[isolated(mouse,k,meta,r)for r in ['ntsc','pal']for k in [1,2]],paints=paint_reference(meta))
 report.update(passed=True,source_tree_sha256=source_tree_sha256(),rom_sha256=hashlib.sha256(ROM.read_bytes()).hexdigest(),core_sha256=CORE_SHA);(OUT/('paint-validation.json'if a.paint_only else'qualification.json')).write_text(json.dumps(report,indent=2)+'\n');print('Shared H40 menu qualification passed.',flush=True)
if __name__=='__main__':main()
