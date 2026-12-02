#!/usr/bin/env python3
"""Shared H40 navigation on the exact pinned shared core. Game-only pixels."""
import argparse,ctypes as c,json,hashlib,struct,zlib
from pathlib import Path
import numpy as np
from project_paths import ROOT,BUILD,ARTIFACTS,source_tree_sha256
from save_layout import SCORES_START, mark_compact
from capture_policy import require_source
from music_test_runtime import CORE,CORE_SHA

class Core:
 cockpit_vram_ready=True  # GX returns after the VBlank cockpit publisher.
 def __init__(self,rom,region='ntsc',mouse=0):
  require_source('emulator-framebuffer');assert hashlib.sha256(CORE.read_bytes()).hexdigest()==CORE_SHA
  self.lib=c.CDLL(str(CORE));self.pad=set();self.mouse=mouse;self.pointer=[0,0,0];self.pixel=0;self.latest=None;self.widths=set();self.frames=0;self.memory=None;self.callbacks=[];self.trace=[];self.actions=[];self.pcm=bytearray();self.region=region;self.main_linear=True
  class Var(c.Structure):_fields_=[('key',c.c_char_p),('value',c.c_char_p)]
  class Game(c.Structure):_fields_=[('path',c.c_char_p),('data',c.c_void_p),('size',c.c_size_t),('meta',c.c_char_p)]
  class Timing(c.Structure):_fields_=[('fps',c.c_double),('sample_rate',c.c_double)]
  class Geometry(c.Structure):_fields_=[('w',c.c_uint),('h',c.c_uint),('mw',c.c_uint),('mh',c.c_uint),('aspect',c.c_float)]
  class AV(c.Structure):_fields_=[('geo',Geometry),('timing',Timing)]
  def env(cmd,data):
   if cmd==10:self.pixel=c.cast(data,c.POINTER(c.c_uint))[0];return self.pixel in [0,1,2]
   if cmd in [9,31]:c.cast(data,c.POINTER(c.c_char_p))[0]=str(ROOT/'work/play').encode();return True
   if cmd==3:c.cast(data,c.POINTER(c.c_bool))[0]=True;return True
   if cmd==15:
    v=c.cast(data,c.POINTER(Var)).contents;v.value=None;options={b'genesis_plus_gx_region_detect':b'pal'if region=='pal'else b'ntsc-u',b'genesis_plus_gx_frameskip':b'disabled',b'genesis_plus_gx_enhanced_vscroll':b'disabled'}
    if v.key in options:v.value=options[v.key];return True
    return False
   if cmd==17:c.cast(data,c.POINTER(c.c_bool))[0]=False;return True
   if cmd in [39,52]:c.cast(data,c.POINTER(c.c_uint))[0]=0;return True
   return cmd in [11,16,18,32,35,36,37]
  def video(data,w,h,pitch):
   if data:self.latest=(w,h,self.pixel,b''.join(c.string_at(data+y*pitch,w*(4 if self.pixel==1 else 2))for y in range(h)));self.widths.add(w)
  def audio(data,n):self.pcm.extend(c.string_at(data,n*4));return n
  def inputs(port,device,index,button):
   if port==1 and device==2 and self.mouse:
    return self.pointer[0]if button==0 else self.pointer[1]if button==1 else self.pointer[2]&1 if button==2 else bool(self.pointer[2]&2)if button==3 else self.mouse==2 if button==5 else 0
   return int(port==0 and button in self.pad)
  for name,typ,fn in [('environment',c.CFUNCTYPE(c.c_bool,c.c_uint,c.c_void_p),env),('video_refresh',c.CFUNCTYPE(None,c.c_void_p,c.c_uint,c.c_uint,c.c_size_t),video),('audio_sample',c.CFUNCTYPE(None,c.c_int16,c.c_int16),lambda l,r:self.pcm.extend(struct.pack('<hh',l,r))),('audio_sample_batch',c.CFUNCTYPE(c.c_size_t,c.c_void_p,c.c_size_t),audio),('input_poll',c.CFUNCTYPE(None),lambda:None),('input_state',c.CFUNCTYPE(c.c_int16,c.c_uint,c.c_uint,c.c_uint,c.c_uint),inputs)]:
   cb=typ(fn);self.callbacks.append(cb);setter=getattr(self.lib,'retro_set_'+name);setter.argtypes=[typ];setter(cb)
  self.lib.retro_init();raw=Path(rom).read_bytes();self.ui_debug_address=int.from_bytes(raw[0x608e:0x6092],'big');self.blob=c.create_string_buffer(raw);g=Game(str(rom).encode(),c.cast(self.blob,c.c_void_p),len(raw),None);self.lib.retro_load_game.argtypes=[c.POINTER(Game)];self.lib.retro_load_game.restype=c.c_bool;assert self.lib.retro_load_game(c.byref(g))
  av=AV();self.lib.retro_get_system_av_info(c.byref(av));self.fps=av.timing.fps
  if mouse:self.lib.retro_set_controller_port_device(0,1);self.lib.retro_set_controller_port_device(1,2);self.lib.retro_reset()
  self.lib.retro_get_memory_data.argtypes=[c.c_uint];self.lib.retro_get_memory_data.restype=c.c_void_p;self.memory=(c.c_uint8*65536).from_address(self.lib.retro_get_memory_data(2));self.lib.retro_serialize_size.restype=c.c_size_t;self.size=self.lib.retro_serialize_size();self.state=c.create_string_buffer(self.size);self.lib.retro_serialize.argtypes=[c.c_void_p,c.c_size_t];self.lib.retro_serialize.restype=c.c_bool
 def word(self,a):a&=65535;return self.memory[a^1]*256+self.memory[(a+1)^1]
 def long(self,a):return self.word(a)*65536+self.word(a+2)
 @property
 def frame_size(self):return self.latest[:2]
 def write_word(self,a,value):
  a&=65535;self.memory[a^1]=(value>>8)&255;self.memory[(a+1)^1]=value&255
 def cram(self):
  return struct.unpack_from('<64H',self.snapshot(),16+65536+8192+1+4+16+1024+65536)
 def snapshot(self):assert self.lib.retro_serialize(self.state,self.size);return bytes(self.state)
 def run(self,n=1):
  for _ in range(n):
   self.actions.append([sum(1<<b for b in self.pad),*self.pointer]);self.lib.retro_run();self.frames+=1;
   if self.long(0)==0x4641494c:
    (BUILD/'h40-menus/fatal.actions').write_text(''.join(' '.join(map(str,row))+'\n'for row in self.actions));(BUILD/'h40-menus/fatal.state').write_bytes(self.snapshot());raise AssertionError(('fatal',self.frames,self.word(0x114)))
   assert not(self.word(0x100)==0xca12 and self.word(0x114)),('menu fault',self.frames,self.word(0x114))
   z=self.snapshot()[16+65536:16+65536+8192]
   if self.word(0xc4)in [1,3,4,5] and z[0x1e00]==0x4d and z[0x1e01] and not z[0x1e03] and not(z[0x1e0a]&1):assert not z[0x1e08],('underrun',self.frames);self.trace.append((self.frames,int.from_bytes(z[0x1e0c:0x1e10],'little'),self.word(0x140),self.word(0x142)))
 def vram(self):
  start=16+65536+8192+1+4+16+1024;v=self.snapshot()[start:start+65536];result=bytearray(65536);result[0::2]=v[1::2];result[1::2]=v[0::2];return bytes(result)
 def car_pixels(self):
  v=self.vram();out=bytearray()
  for y in range(96):
   for x in range(0,192,2):
    name=struct.unpack_from('>H',v,0xc000+(1+y//8)*128+(8+x//8)*2)[0];w=struct.unpack_from('>H',v,(name&2047)*32+(y&7)*4+(x&7)//4*2)[0];out.append(w>>((2-(x&3))*4)&255)
  return bytes(out)
 def close(self):self.lib.retro_unload_game();self.lib.retro_deinit()
 def mouse_click(self,x,y):
  self.wait(lambda:self.word(0x134)==1)
  while (self.word(0x130),self.word(0x132))!=(x,y):
   self.pointer=[max(-100,min(100,x-self.word(0x130))),max(-100,min(100,y-self.word(0x132))),0];self.run();self.pointer=[0,0,0];self.run()
  self.pointer=[0,0,1];self.run(2);self.pointer=[0,0,0];self.run(2)
 def wait(self,predicate,limit=600):
  for _ in range(limit):
   if predicate():return
   self.run()
  (BUILD/'h40-menus/timeout.actions').write_text(''.join(' '.join(map(str,row))+'\n'for row in self.actions));(BUILD/'h40-menus/timeout.state').write_bytes(self.snapshot())
  raise AssertionError(('timeout',self.frames,self.word(0x140),self.word(0x142),self.word(0x102),self.word(0x114)))
 def seed_test_scores(self,tracks=range(7)):
  # Keep unrelated transition fixtures out of the name-entry branch.
  bank=bytearray(57)
  bank[0:2]=bytes([0xa8,1])
  for i in range(5):struct.pack_into('>H',bank,12+i*8,i+1)
  struct.pack_into('>H',bank,10,zlib.crc32(bank[1:10]+bank[12:])&65535)
  self.lib.retro_get_memory_size.argtypes=[c.c_uint]
  self.lib.retro_get_memory_size.restype=c.c_size_t
  save=(c.c_uint8*self.lib.retro_get_memory_size(0)).from_address(self.lib.retro_get_memory_data(0))
  mark_compact(save)
  for track in tracks:
   at=(SCORES_START+len(bank)*track)*2+1
   save[at:at+2*len(bank):2]=bank
 def use_saved_editor_track(self):
  self.click(3);self.wait(lambda:self.word(0xc4)==3 or self.word(0x140)==9)
  if self.word(0xc4)!=3:self.ready(9);self.click(1);self.wait(lambda:self.word(0xc4)==3)
  self.run(180)
  self.press(8);self.press(8)
  for _ in range(3):self.press(7)
  self.press(1);self.run(120)
  self.press(1);self.run(120)
  self.press(3);self.run(120)
  self.press(3);self.wait(lambda:self.word(0x140) in (0,9) and self.word(0xc4)==1)
  if self.word(0x140)==9:self.ready(9);self.click(2)
  self.ready(0)
 def score_prompt(self):
  return self.word(0xc4)==1 and self.word(0x140)==6 and not self.word(0x142) and self.word(0x154)==1
 def ready(self,page,skip_intro=True):
  previous=self.pad.copy()
  def complete():
   if page==0 and skip_intro:
    # Existing menu and race qualifications use the real cold-boot skip.
    # Intro qualification passes skip_intro=False and observes scripted playback.
    if self.word(0xc4)==5 and self.word(0x174):self.pad.add(3)
    elif 3 not in previous:self.pad.discard(3)
   if self.word(0x100)!=0xca12 or self.word(0x140)!=page or self.word(0x142):return False
   if page in [1,3]:return self.word(0x104)==self.word(0x106) and self.word(0x11c)==self.word(0x14e) and not self.word(0x14a) and not self.word(0x14c)
   if page==2:return self.word(0x144)==self.word(0x148) and not self.word(0x14a)
   return self.word(0x102)==1
  try:self.wait(complete)
  finally:self.pad=previous
 def ui(self,name):
  fields=('active','tick','page','focus','camera','x','y','resumed','bank','connected',
          'bookmark','at','replay_focus','replay_menu','save_status','replay_camera',
          'total','replay_active','back_tick','playing','draw','frame_tick','frame_sequence',
          'replay_dialog','practice_tick')
  assert 0xff0100 <= self.ui_debug_address < 0xffe000
  return self.word(self.ui_debug_address + 2 * fields.index(name))
 def pause_main(self, already_pressed=False):
  if not already_pressed:self.press(3)
  self.wait(lambda:self.ui('page')==1)
  self.press(4)
  self.wait(lambda:self.ui('focus')==3)
  self.press(1)
  self.ready(0)
 def press(self,button):self.pad={button};self.run(2);self.pad=set();self.run(2)
 def focus(self,n,vertical=False):
  if self.word(0x140)==0 and not self.main_linear:
   if self.word(0x110)!=0:self.press(5)
   for button in {0:[],1:[4],2:[6],3:[4,7],4:[7]}[n]:self.press(button)
  elif self.word(0x140)==0:
   # DOS order: Opponent, Car, Drive, Track, Options; Up/Down do nothing.
   for _ in range(5):
    if self.word(0x110)==n:break
    self.press(7)
  else:
   for _ in range(5):
    if self.word(0x110)==n:break
    self.press(5 if vertical else 7)
  assert self.word(0x110)==n,(self.word(0x110),n)
 def click(self,n,vertical=False):self.focus(n,vertical);self.press(1)
 def save(self,path):
  from PIL import Image
  w,h,pixel,data=self.latest
  if pixel==1:a=np.frombuffer(data,np.uint8).reshape(h,w,4)[:,:,[2,1,0]]
  else:
   v=np.frombuffer(data,dtype='<u2').reshape(h,w);a=np.stack(((v>>11)*255//31,((v>>5)&63)*255//63,(v&31)*255//31),-1).astype('uint8')
  Image.fromarray(a).save(path)

def main():
 p=argparse.ArgumentParser();p.add_argument('--region',default='ntsc',choices=['ntsc','pal']);p.add_argument('--smoke',action='store_true');a=p.parse_args();out=ARTIFACTS/'evidence/h40-menus'/a.region;out.mkdir(parents=True,exist_ok=True);base=BUILD/'h40-menus/frontend';meta=json.loads((base/'build.json').read_text());q=Core(base/'stunts-svp-h40-menus.bin',a.region);q.ready(0);q.run(60);q.save(out/'main.png');print('main ready',q.frames,flush=True)
 if not a.smoke:
  q.click(1);q.ready(1);q.run(120);q.save(out/'car.png');print('car ready',q.frames,flush=True)
  q.click(3,True);q.wait(lambda:q.word(0x11e)==1);q.ready(1);q.click(4,True);q.run(120);assert q.word(0x146)==1;q.save(out/'car-paint.png');q.click(0,True);q.ready(0)
  q.click(2);q.ready(2);q.save(out/'opponent.png')
  for i in range(2,7):q.click(1);q.ready(2);assert q.word(0x144)==i
  q.click(3);q.ready(3);q.run(180);q.save(out/'opponent-car.png');print('opponent-car ready',q.frames,flush=True);q.click(0,True);q.ready(2);q.click(2);q.ready(2);assert q.word(0x144)==0;q.click(4);q.ready(0)
  q.click(3);q.wait(lambda:q.word(0xc4)==3);q.run(300);print('editor ready',q.frames,flush=True);q.press(3);q.ready(0);q.run(60);assert q.word(meta['game_symbols']['editor_custom_active'])==1;q.click(0);q.wait(lambda:q.word(0xc4)==2);q.run(400);print('race ticks',q.word(meta['game_symbols']['state']+320),flush=True)
 (out/'actions.txt').write_text(''.join(' '.join(map(str,row))+'\n'for row in q.actions))
 report=dict(passed=True,source_tree_sha256=source_tree_sha256(),rom_sha256=meta['rom_sha256'],core_sha256=CORE_SHA,frames=q.frames,trace=q.trace,widths=sorted(q.widths));(out/'runtime.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items()if k!='trace'}));q.lib.retro_unload_game();q.lib.retro_deinit()
if __name__=='__main__':main()
