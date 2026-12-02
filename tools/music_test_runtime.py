#!/usr/bin/env python3
"""Unmodified project-pinned libretro playback, menu stress and real race handoff."""
import argparse,ctypes as c,json,hashlib,struct,wave,math
from pathlib import Path
from project_paths import ROOT,BUILD,ARTIFACTS,source_tree_sha256
from capture_policy import require_source
from editor_baked_validation import symbols
CORE=ROOT/'third_party/genesis-plus-gx/genesis_plus_gx_libretro.so'
CORE_SHA='e814160cb6b3604cefbe72fc44250dca0b764b44117244f8360fa1ab85052811'
OUT=BUILD/'music-test';EVIDENCE=ARTIFACTS/'evidence/music-test'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 require_source('emulator-framebuffer');p=argparse.ArgumentParser();p.add_argument('--song',type=int,choices=range(4),default=0);p.add_argument('--region',choices=['ntsc','pal'],default='ntsc');p.add_argument('--seconds',type=float,default=8);p.add_argument('--quiet',action='store_true');p.add_argument('--gameplay',action='store_true');p.add_argument('--return-menu',action='store_true');a=p.parse_args();assert not a.return_menu or a.gameplay
 EVIDENCE.mkdir(parents=True,exist_ok=True);label=f'{a.song}-{a.region}-'+('quiet'if a.quiet else'heavy')+('-game'if a.gameplay else'')+('-return'if a.return_menu else'');dest=OUT/'runtime'/label;dest.mkdir(parents=True,exist_ok=True)
 meta=json.loads((OUT/'build.json').read_text());lib=c.CDLL(str(CORE));assert sha(CORE)==CORE_SHA
 class Variable(c.Structure):_fields_=[('key',c.c_char_p),('value',c.c_char_p)]
 class Game(c.Structure):_fields_=[('path',c.c_char_p),('data',c.c_void_p),('size',c.c_size_t),('meta',c.c_char_p)]
 class Timing(c.Structure):_fields_=[('fps',c.c_double),('sample_rate',c.c_double)]
 class Geometry(c.Structure):_fields_=[('width',c.c_uint),('height',c.c_uint),('max_width',c.c_uint),('max_height',c.c_uint),('aspect',c.c_float)]
 class AV(c.Structure):_fields_=[('geometry',Geometry),('timing',Timing)]
 frame=0;mem=None;started=None;pcm=bytearray();widths=set();last=None;pixel=0;hashes=set();callbacks=[];record_start=None;trace=[];latest_width=0
 def word(at):
  if mem is None:return 0
  n=at&65535;return mem[n^1]*256+mem[(n+1)^1]
 def long(at):return word(at)*65536+word(at+2)
 directory=str(ROOT/'work/play').encode()
 def env(cmd,data):
  nonlocal pixel
  if cmd==10:pixel=c.cast(data,c.POINTER(c.c_uint))[0];return pixel in [0,1,2]
  if cmd in [9,31]:c.cast(data,c.POINTER(c.c_char_p))[0]=directory;return True
  if cmd==3:c.cast(data,c.POINTER(c.c_bool))[0]=True;return True
  if cmd==15:
   v=c.cast(data,c.POINTER(Variable)).contents;v.value=None;values={b'genesis_plus_gx_region_detect':b'pal'if a.region=='pal'else b'ntsc-u',b'genesis_plus_gx_enhanced_vscroll':b'disabled',b'genesis_plus_gx_frameskip':b'disabled'}
   if v.key in values:v.value=values[v.key];return True
   return False
  if cmd==17:c.cast(data,c.POINTER(c.c_bool))[0]=False;return True
  if cmd in [39,52]:c.cast(data,c.POINTER(c.c_uint))[0]=0;return True
  return cmd in [11,16,18,32,35,36,37]
 def video(data,w,h,pitch):
  nonlocal last,latest_width
  if not data:return
  bpp=4 if pixel==1 else 2;latest_width=w
  if not game_seen and word(0xff00c4)==1 and long(0xff00d8)>5:widths.add(w)
  if frame%60==0:
   raw=b''.join(c.string_at(data+y*pitch,w*bpp)for y in range(h));hashes.add(hashlib.sha256(raw).hexdigest());last=(w,h,pixel,raw)
 def batch(data,n):pcm.extend(c.string_at(data,n*4));return n
 def sample(l,r):pcm.extend(struct.pack('<hh',l,r))
 play_after=16+a.song*16
 def inputs(port,device,index,button):
  nonlocal started
  if port:return 0
  if word(0xff00c4)==1:
   if game_seen:return 0
   if started is None:started=frame
   elapsed=frame-started
   bits=0
   for n in range(a.song):
    if 16+n*16<=elapsed<24+n*16:bits=8
   if play_after<=elapsed<play_after+8:bits=64
   if a.quiet and play_after+16<=elapsed<play_after+24:bits=16
   hz=50 if a.region=='pal'else 60
   if a.gameplay and play_after+int(a.seconds*hz)<=elapsed<play_after+int(a.seconds*hz)+8:bits=128
   return bool(bits&{1:64,0:16,8:32,3:128,4:1,5:2,6:4,7:8}.get(button,0))
  if word(0xff00c4)==2:
   tick=word(meta['game_symbols']['state']+320)
   if a.return_menu and button==3:return 120<=tick<128
   if button==8:return 5<=tick<8
   return button==1
  return 0
 for name,typ,fn in [('environment',c.CFUNCTYPE(c.c_bool,c.c_uint,c.c_void_p),env),('video_refresh',c.CFUNCTYPE(None,c.c_void_p,c.c_uint,c.c_uint,c.c_size_t),video),('audio_sample',c.CFUNCTYPE(None,c.c_int16,c.c_int16),sample),('audio_sample_batch',c.CFUNCTYPE(c.c_size_t,c.c_void_p,c.c_size_t),batch),('input_poll',c.CFUNCTYPE(None),lambda:None),('input_state',c.CFUNCTYPE(c.c_int16,c.c_uint,c.c_uint,c.c_uint,c.c_uint),inputs)]:
  cb=typ(fn);callbacks.append(cb);f=getattr(lib,'retro_set_'+name);f.argtypes=[typ];f(cb)
 lib.retro_init();rom=OUT/'stunts-svp-h40-music.bin';raw=rom.read_bytes();blob=c.create_string_buffer(raw);game=Game(str(rom).encode(),c.cast(blob,c.c_void_p),len(raw),None);lib.retro_load_game.argtypes=[c.POINTER(Game)];lib.retro_load_game.restype=c.c_bool;assert lib.retro_load_game(c.byref(game))
 lib.retro_get_memory_data.argtypes=[c.c_uint];lib.retro_get_memory_data.restype=c.c_void_p;mem=(c.c_ubyte*65536).from_address(lib.retro_get_memory_data(2));av=AV();lib.retro_get_system_av_info(c.byref(av));rate=round(av.timing.sample_rate);hz=50 if a.region=='pal'else 60
 lib.retro_serialize_size.restype=c.c_size_t;size=lib.retro_serialize_size();state=c.create_string_buffer(size);lib.retro_serialize.argtypes=[c.c_void_p,c.c_size_t];lib.retro_serialize.restype=c.c_bool
 lib.retro_unserialize.argtypes=[c.c_void_p,c.c_size_t];lib.retro_unserialize.restype=c.c_bool
 def snapshot():assert lib.retro_serialize(state,size);return bytes(state)[16+65536:16+65536+8192]
 failure=None;game_seen=False;sfx_code_verified=False;music_verified=False;returned=False;last_tick=None;gaps=[];capture_tick=None;capture_frame=None;audio_at=None;last_game_ticks=None
 total=int(a.seconds*hz)+play_after+300+(1000 if a.gameplay else 0)
 for frame in range(total):
  lib.retro_run();mode=word(0xff00c4);znow=snapshot();tick=int.from_bytes(znow[0x1e0c:0x1e10],'little');coherent=not(znow[0x1e0a]&1)
  if long(0xff0000)==0x4641494c:failure='game fatal';break
  if game_seen and mode==1 and coherent and tick>=25:
   z=snapshot();assert z[:0xc00]==(OUT/'driver/music.bin').read_bytes()[:0xc00] and z[0x1e00]==0x4d;assert latest_width==320;returned=True;break
  if started is not None and mode==1 and not game_seen:
   elapsed=frame-started
   if elapsed>=play_after+12 and word(0xff00c6)==a.song and coherent and znow[0x1e00]==0x4d and not znow[0x1e03]:
    if long(0xff00cc):failure='music fault/underrun';break
    if capture_frame is None:
     capture_frame=frame;capture_tick=tick;audio_at=len(pcm);record_start=frame
     z=snapshot();expected=(OUT/'driver/music.bin').read_bytes();assert z[:0xc00]==expected[:0xc00];assert z[0x1e00]==0x4d;music_verified=True
    if last_tick is not None:gaps.append(tick-last_tick)
    last_tick=tick
    trace.append(dict(frame=frame,tick=tick,writes=long(0xff00dc),loops=long(0xff00e0),fault=long(0xff00cc),transitions=long(0xff00d4),min_fill=word(0xff00d2),hold_lines=word(0xff00d0)))
    if not a.gameplay and elapsed>=play_after+int(a.seconds*hz):break
  if mode==2:
   if not game_seen:
    z=snapshot();base=ROOT/'artifacts/benchmarks/horizon-lut-merge';s=symbols(base/'live.elf')['z80_sound_image'];expected=(base/'stunts-svp-horizon-lut.bin').read_bytes()[s['address']:s['address']+8192];assert z[:0x1800]==expected[:0x1800],'SFX program not resident';assert z[:0xc00]!=(OUT/'driver/music.bin').read_bytes()[:0xc00];sfx_code_verified=True;game_seen=True
   last_game_ticks=word(meta['game_symbols']['state']+320)
   assert word(meta['game_symbols']['menu_car_index'])==2 and word(meta['game_symbols']['menu_track_index'])==3
   if last_game_ticks>=120 and not a.return_menu:break
 else:failure='timeout'
 if trace:
  advanced=trace[-1]['tick']-trace[0]['tick'];seconds=(trace[-1]['frame']-trace[0]['frame'])/av.timing.fps
  error=advanced-seconds*100
 else:advanced=0;seconds=0;error=999
 if not failure and abs(error)>2:failure='music clock discontinuity'
 if not failure and a.return_menu and not returned:failure='music return not qualified'
 if not failure and widths!={320}:failure='H40 width check'
 if not failure and a.gameplay and not(game_seen and sfx_code_verified and last_game_ticks>=120):failure='gameplay unload not qualified'
 audio_end=len(pcm)
 # Exclude the intentional player stop/SFX handoff from the listening capture.
 if trace:audio_end=round((trace[-1]['frame']-capture_frame+1)/av.timing.fps*rate)*4+(audio_at or 0)
 selected=bytes(pcm[(audio_at or 0):audio_end]);wav=dest/'playback.wav'
 with wave.open(str(wav),'wb')as f:f.setnchannels(2);f.setsampwidth(2);f.setframerate(rate);f.writeframes(selected)
 samples=struct.unpack('<'+str(len(selected)//2)+'h',selected);rms=math.sqrt(sum(x*x for x in samples)/max(1,len(samples)))
 if not failure and rms<2:failure='silent output'
 report=dict(passed=failure is None,failure=failure,source_tree_sha256=source_tree_sha256(),rom_sha256=sha(rom),core_sha256=sha(CORE),song=a.song,region=a.region,stress=not a.quiet,gameplay=a.gameplay,returned_to_music=returned,frames=frame+1,music_observed_seconds=seconds,music_ticks_advanced=advanced,clock_error_ticks=error,maximum_ticks_between_refreshes=max(gaps,default=0),h40_widths=sorted(widths),music_image_verified=music_verified,sfx_image_verified=sfx_code_verified,game_ticks=last_game_ticks,transitions=trace[-1]['transitions']if trace else 0,minimum_ring_fill=trace[-1]['min_fill']if trace else 0,max_bus_hold_crossed_lines=trace[-1]['hold_lines']if trace else None,capture_start_tick=capture_tick,capture_start_frame=capture_frame,audio_rate=rate,audio_rms=rms,wav=str(wav.relative_to(ROOT)),scope='Exact unmodified pinned shared core; original recovered-score conversion. RAM-resident code identities checked from the core\u2019s own save-state RAM fields. Audio is emulator output only. H40 framebuffer widths checked; DMA and BUSREQ boundaries are qualified separately with observation-only pinned GX objects.')
 (dest/'trace.json').write_text(json.dumps(trace)+'\n');snapshot();(dest/'end.state').write_bytes(state.raw)
 (EVIDENCE/(label+'.json')).write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report),flush=True);lib.retro_unload_game();lib.retro_deinit();assert report['passed'],report
if __name__=='__main__':main()
