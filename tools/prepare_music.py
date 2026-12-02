"""Convert the original score using recovered AD15 execution and a six-FM baseline.

Offline work only. Preserve original register order/retriggers, software controls
and original chip timing; target voice-pressure losses are explicitly counted.
"""
import hashlib,importlib.util,json,os,struct,subprocess,zipfile,collections,math
from pathlib import Path
from project_paths import ROOT,GENERATED,BUILD,ARTIFACTS
from build_resources import apply
from build_simulation import PREFIX
GEN=GENERATED/'music-test';OUT=BUILD/'music-test';EVIDENCE=ARTIFACTS/'evidence/music-test'
SONGS=['TITL','SLCT','OVER','VICT']
def run(c,**kw):return subprocess.run(list(map(str,c)),cwd=ROOT,check=True,**kw)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def parser():
 p=ROOT/'third_party/restunts-bb11/tools/scripts/extract-game-music.py';s=importlib.util.spec_from_file_location('kms',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def reference_inputs():
 paths=[ROOT/'tools/prepare_music.py',ROOT/'tools/music_adlib_reference.c',ROOT/'DOS/STUNTS11.zip',ROOT/'third_party/restunts-bb11/tools/scripts/extract-game-music.py',ROOT/'.cache/tooling/restunts-debug/libnuked-opl2.so']
 paths+=list((ROOT/'third_party/restunts-bb11/src/restunts/c/audio').glob('*.[ch]'))
 paths+=[ROOT/'third_party/restunts-bb11/src/restunts/tests/test-sdl3-audio.c']
 return {str(p.relative_to(ROOT)):sha(p)for p in sorted(paths)}
def reference_current():
 stamp=GEN/'original-inputs.json'
 return stamp.exists() and json.loads(stamp.read_text())==reference_inputs() and all((GEN/(s+x)).exists()for s in SONGS for x in ['.opl','-adlib.pcm','.voices'])

def original():
 m=parser();GEN.mkdir(parents=True,exist_ok=True);OUT.mkdir(parents=True,exist_ok=True);EVIDENCE.mkdir(parents=True,exist_ok=True)
 bundled=os.environ.get('STUNTS_MUSIC_REFERENCE')
 if bundled:
  exe=Path(bundled)
 else:
  exe=OUT/'adlib-reference';native=ROOT/'.cache/tooling/restunts-debug';assert(native/'libnuked-opl2.so').exists()
  originals=ROOT/'third_party/restunts-bb11/src/restunts/c/audio'
  run(['cc','-O2','-fwrapv','-ffunction-sections','-fdata-sections','-DRESTUNTS_SDL3','-Ithird_party/restunts-bb11/src/restunts/c','-Ithird_party/restunts-bb11/third_party/nuked-opl2-lite','tools/music_adlib_reference.c',*[originals/(n+'.c')for n in ['audio_engine','audio_context','audio_channels','audio_sequence']],'-Wl,--gc-sections','-lSDL3',native/'libnuked-opl2.so','-Wl,-rpath,'+str(native),'-lm','-o',exe])
 result=[]
 with zipfile.ZipFile(ROOT/'DOS/STUNTS11.zip')as z:
  bank=m.resources(z.read('ADSKIDMS.VCE'))
  for song in SONGS:
   nested=next(iter(m.resources(z.read('SKID'+song+'.KMS')).values()));chunks=m.resources(nested);instruments,tracks=m.song_header(chunks);_,info=m.convert_song(nested,song,bank)
   arena=bytearray(65536);at=256;offsets={}
   for name,data in bank.items():offsets['voice:'+name]=at;arena[at:at+len(data)]=data;at=(at+len(data)+15)&~15
   for name,data in chunks.items():offsets[name]=at;arena[at:at+len(data)]=data;at=(at+len(data)+15)&~15
   def ptr(where,target):struct.pack_into('<I',arena,where,0x10000000+offsets[target])
   hdr=offsets['HDR1'];count=arena[hdr+6]
   for i,n in enumerate(instruments):ptr(hdr+7+i*4,'voice:'+n)
   for i,n in enumerate(tracks):ptr(hdr+8+count*4+i*5,n)
   for n,raw in chunks.items():
    if n=='HDR1':continue
    reader=m.sequence_reader(raw)
    while reader.position<len(reader.data):
     start=reader.position;delay,cmd,args=m.read_event(reader)
     if cmd==m.COMMAND_CALL:ptr(offsets[n]+reader.position-4,args[1])
   head=bytearray(32);struct.pack_into('<H',head,0,hdr);head[2]=len(tracks)
   for i,n in enumerate(['BASD','SNAR','TOMM','RIDE','CRSH','CHHT','OHHT']):struct.pack_into('<H',head,4+i*2,offsets['voice:'+n])
   fixture=GEN/(song+'.fixture');fixture.write_bytes(head+arena)
   ticks=round(info['duration_seconds']*100);env=dict(os.environ,SDL_AUDIODRIVER='dummy',RESTUNTS_AUDIO_TRACE=str(GEN/(song+'.opl')))
   run([exe,fixture,ticks,GEN/(song+'-adlib.pcm'),GEN/(song+'.voices')],env=env)
   result.append(dict(id=song,ticks=ticks,seconds=ticks/100,source_seconds=info['duration_seconds'],source_bytes=len(z.read('SKID'+song+'.KMS')),voice_offsets={str(v):k[6:]for k,v in offsets.items()if k.startswith('voice:')}))
 (GEN/'original.json').write_text(json.dumps(result,indent=2)+'\n')
 if not bundled:(GEN/'original-inputs.json').write_text(json.dumps(reference_inputs(),indent=2)+'\n')
 return result
if __name__=='__main__':apply();original()

def convert(profile=None,destination=None,mix_profile=None):
    if profile is None:profile=json.loads((ROOT/'tools/music_patch_profile.json').read_text())
    if mix_profile is None:mix_profile=json.loads((ROOT/'tools/music_mix_profile.json').read_text())
    mixes={m['song']:m['gains']for m in mix_profile.get('mixes',[])if m['source']=='converted'};mix_report={}
    assert len(mixes)==len(mix_profile.get('mixes',[])),'One converted level profile per song is required'
    for song,levels in mixes.items():
     mix_report[song]={}
     for patch,gain in levels.items():
      assert type(gain)in [float,int]and math.isfinite(gain)and 0<=gain<=2
      delta=None if gain==0 else round(-20*math.log10(gain)/.75)
      mix_report[song][patch]=dict(requested_gain=gain,carrier_tl_delta=delta,effective_gain=0 if delta is None else 10**(-delta*.75/20))
    output=Path(destination)if destination is not None else GEN;output.mkdir(parents=True,exist_ok=True)
    originals=json.loads((GEN/'original.json').read_text());songs=[];all_addresses=set();traces={}
    slots=[0,1,2,8,9,10,16,17,18]
    for info in originals:
      song=info['id'];source=[]
      for line in (GEN/(song+'.opl')).read_text().splitlines()[1:]:
       f=line.split()
       if len(f)>=5 and f[1]=='W':source.append((int(f[0])//441,int(f[2],16),int(f[3],16)))
      voice_patches=[[info['voice_offsets'].get(str(int(fields[4+i*4])), '')for i in range(9)]for fields in (line.split()for line in (GEN/(song+'.voices')).read_text().splitlines())]
      assert len(voice_patches)==info['ticks']
      cases=[]
      for region,clock in [('ntsc',7670454),('pal',7600489)]:
       opl=[0]*256;owner=[None]*6;mapping=[None]*9;ages=[0]*6;cache={};pitches={};events=[[]for _ in range(info['ticks'])];steals=0;dropped=0;key_masks={}
       for channel in range(6):
        for off in [0,4,8,12]:cache[(channel//3,0x40+off+channel%3)]=127
       def write(t,b,r,v,force=False):
        v&=255;k=(b,r)
        if force or cache.get(k)!=v:events[t].append((b,r,v));cache[k]=v;all_addresses.add(k)
       def key(t,c,on):write(t,0,0x28,(c if c<3 else c+1)|(key_masks.get(c,0x30)if on else 0),True)
       def program(t,s,c,full=False):
        b=c//3;n=c%3;connection=opl[0xc0+s]&1
        values={0xb0:(opl[0xc0+s]&14)*4+(7 if connection else 4)}
        settings=profile.get(voice_patches[t][s],{});key_masks[c]=settings.get('key_mask',0x30)
        for off,ymoff in [(slots[s],0),(slots[s]+3,8)]:
         ch=opl[0x20+off];ad=opl[0x60+off];sr=opl[0x80+off];wave=opl[0xe0+off]&3;mul=ch&15
         if wave>=2:mul=mul*2 if mul else 1
         rate=lambda x:0 if not x else 31 if x==15 else min(31,2*x+3)
         vals=[min(15,mul),opl[0x40+off]&63,((ch&16)<<3)|rate(ad>>4),(ch&128)|rate(ad&15),0 if ch&32 else rate(sr&15),sr,0]
         for reg,val in zip([0x30,0x40,0x50,0x60,0x70,0x80,0x90],vals):values[reg+ymoff]=val
        values[0xb4]=0xc0 | (0x10 if (opl[0x20+slots[s]]|opl[0x23+slots[s]])&128 else 0) | (1 if (opl[0x20+slots[s]]|opl[0x23+slots[s]])&64 else 0)
        # Keep unneeded operators muted when a channel leaves the four-op patch.
        values.update({0x44:127,0x4c:127})
        values.update({int(reg,16):value for reg,value in settings.get('registers',{}).items()})
        for reg,(source,offset)in settings.get('level_sources',{}).items():
         level=opl[0x40+slots[s]+(3 if source=='carrier'else 0)]&63
         values[int(reg,16)]=max(0,min(127,level+offset))
        # Do not send unused-operator envelopes/ratios: they cannot sound, and
        # every future patch programs its active operators before key-on. Keep
        # all TL mutes explicit so channel reuse is safe.
        active=[off for off,bit in [(0,16),(4,64),(8,32),(12,128)]if key_masks[c]&bit]
        values={reg:value for reg,value in values.items()if reg>=0xa0 or 0x40<=reg<=0x4c or reg%16 in active}
        for off in [0,4,8,12]:
         if off not in active:values[0x40+off]=127
        carriers=[12]if (values[0xb0]&7)<4 else [8,12]if (values[0xb0]&7)==4 else [4,8,12]if (values[0xb0]&7)<7 else [0,4,8,12]
        adjustment=mix_report.get(song,{}).get(voice_patches[t][s],{}).get('carrier_tl_delta',0)
        for off in carriers:
         if off not in active:continue
         reg=0x40+off;values[reg]=127 if adjustment is None else max(0,min(127,values[reg]+adjustment))
        for reg,value in values.items():write(t,b,reg+n,value)
        p=opl[0xa0+s]|((opl[0xb0+s]&3)<<8);block=(opl[0xb0+s]>>2)&7;fn=round(p*4*3579545/clock)
        while fn>2047 and block<7:fn=(fn+1)//2;block+=1
        if 'fixed_pitch_hz'in settings:
         # Choose the block before rounding. Doubling an initially rounded
         # F-number can select a different block at a boundary; even equivalent
         # pitches then change operator key scaling and detune behaviour.
         block=7;fn=settings['fixed_pitch_hz']*144*2**20/clock/2**block
         while fn<1024 and block>0:fn*=2;block-=1
         fn=round(fn)
        block+=settings.get('pitch_octaves',0)
        while block>7 and fn<=1023:fn*=2;block-=1
        assert 0<=block<=7 and 0<=fn<=2047,'Preset pitch exceeds YM range'
        pitch=(block<<11)|fn
        if full or pitches.get(c)!=pitch:
         write(t,b,0xa4+n,(block<<3)|(fn>>8),True);write(t,b,0xa0+n,fn,True);pitches[c]=pitch
       # The approved bank hit depends on the shared chip LFO rate. Set it
       # before any keys, in the stream, so ROM and offline taps agree without
       # adding decoder code or a second modulation path.
       lfo=profile.get('global_lfo',0x0b);assert lfo in range(16)
       write(0,0,0x22,lfo)
       for source_index,(t,r,v) in enumerate(source):
        if t>=len(events):continue
        old=opl[r];opl[r]=v;s=None
        if 0xa0<=r<=0xa8:s=r-0xa0
        elif 0xb0<=r<=0xb8:s=r-0xb0
        elif 0xc0<=r<=0xc8:s=r-0xc0
        elif r&0xe0 in [0x20,0x40,0x60,0x80,0xe0]:
         op=r&31
         for i,slot in enumerate(slots):
          if op in [slot,slot+3]:s=i;break
        if s is None:continue
        if 0xb0<=r<=0xb8 and not(old&32)and(v&32):
         c=mapping[s]
         if c is None:
          empty=[c for c,o in enumerate(owner)if o is None or not(opl[0xb0+o]&32)]
          if empty:c=min(empty,key=lambda c:ages[c])
          else:
           c=max(range(6),key=lambda c:((opl[0x43+slots[owner[c]]]&63),-ages[c]));steals+=1
          if owner[c]is not None:mapping[owner[c]]=None
          owner[c]=s;mapping[s]=c
         ages[c]=t;key(t,c,False);program(t,s,c,True);key(t,c,True)
        elif mapping[s]is not None:
         c=mapping[s]
         if 0xb0<=r<=0xb8:
          if (old&32)and not(v&32):key(t,c,False)
          program(t,s,c)
         elif 0xa0<=r<=0xa8:
          # OPL low writes take effect even when B0 is unchanged and elided
          # by the original driver's register cache. Fold an adjacent same-
          # tick A0/B0 pair; otherwise commit a complete YM frequency pair now.
          paired=source_index+1<len(source)and source[source_index+1][0]==t and source[source_index+1][1]==r+16
          if not paired:program(t,s,c)
         else:program(t,s,c)
       # On a repeated stream, voices not touched by the initial chord must
       # release at the boundary. Other channels already receive ordered
       # key-off/key-on writes; avoid spending bytes or time clearing them twice.
       held=set();first_off=set()
       for row in events:
        for b,r,v in row:
         if b==0 and r==0x28:
          c=v&7
          if v&0xf0:held.add(c)
          else:held.discard(c)
       for b,r,v in events[0]:
        if b==0 and r==0x28 and not(v&0xf0):first_off.add(v&7)
       loop_off=sorted(held-first_off)
       events[0][:0]=[(0,0x28,c)for c in loop_off]
       traces[(song,region)]=events
       cases.append(dict(region=region,register_writes=sum(map(len,events)),maximum_writes_per_tick=max(map(len,events)),voice_steals=steals,loop_boundary_keyoffs=len(loop_off)))
      songs.append(dict(**info,conversion='Six-FM baseline: original AD15 event order with offline OPL-to-OPN patches; quietest-active voice stolen when necessary. No PCM or invented percussion.',cases=cases))
    addresses=sorted(all_addresses);assert len(addresses)<255;ids={a:i for i,a in enumerate(addresses)}
    for song in songs:
     for case in song['cases']:
      data=bytearray();events=traces[(song['id'],case['region'])]
      for row in events:
       assert len(row)<255;data.append(len(row))
       for b,r,v in row:data.extend([ids[(b,r)],v])
      data.append(255);path=output/(song['id']+'-'+case['region']+'.stream');path.write_bytes(data);case.update(bytes=len(data),sha256=sha(path),maximum_tick_bytes=1+2*case['maximum_writes_per_tick'])
      with(output/(song['id']+'-'+case['region']+'.ym')).open('w')as f:
       for t,row in enumerate(events):
        for b,r,v in row:f.write(f'{t} F {b} {r} {v}\n')
    (output/'addresses.bin').write_bytes(b''.join(struct.pack('>H',b*256+r)for b,r in addresses))
    (output/'addresses.h').write_text('static const u8 __at (0x0800) music_registers[256]={'+','.join(map(str,[r for b,r in addresses]+[0]*(256-len(addresses))))+'};\nstatic const u8 __at (0x0900) music_ports[256]={'+','.join(map(str,[b*2 for b,r in addresses]+[0]*(256-len(addresses))))+'};\n')
    report=dict(patch_profile=profile,mix_profile=mix_profile,applied_song_levels=mix_report,songs=songs,addresses=addresses,stream_bytes=sum(c['bytes']for s in songs for c in s['cases']),scope='Initial six-FM conversion for listening and driver/scheduling qualification. The reference is original recovered KMS/AD15 execution. Timbre/voice reduction has not received listener acceptance.')
    (output/'music.json').write_text(json.dumps(report,indent=2)+'\n');print('Converted stream bytes',report['stream_bytes'],'addresses',len(addresses));return report
