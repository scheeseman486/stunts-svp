#!/usr/bin/env python3
"""Build a 2 MiB standalone H40 music/stress menu with accepted real gameplay."""
import argparse,json,re,struct,hashlib,subprocess
from pathlib import Path
from project_paths import ROOT,BUILD,GENERATED,ARTIFACTS,source_tree_sha256
from build_resources import apply
from build_simulation import PREFIX
from z80_toolchain import Z80Toolchain
from editor_baked_validation import symbols
from prepare_music import original,reference_current,convert,GEN,OUT,run,sha
BASE=ARTIFACTS/'benchmarks/horizon-lut-merge'

def z80(out=None, addresses_dir=GEN, fade=False):
 out=out or OUT/'driver';out.mkdir(parents=True,exist_ok=True);compiler=Z80Toolchain()
 crt=out/'crt.rel';music=out/'music.rel'
 compiler.assemble(ROOT/'src/z80/crt.S',crt)
 compiler.compile(ROOT/'src/z80/music.c',music,includes=[addresses_dir],
                  defines=['MENU_MUSIC_FADE'] if fade else [])
 compiler.link(out/'music.ihx',[music,crt],data=0x1c00)
 labels={name:int(v,16)for v,name in re.findall(r'^\s*([0-9A-F]{8})\s+([ls]__\w+)',(out/'music.map').read_text(),re.M)}
 assert labels['s__CODE']+labels['l__CODE']<0x800,labels
 assert labels['s__DATA']+labels['l__DATA']<0x1e00,labels
 image=bytearray(8192)
 for line in(out/'music.ihx').read_text().splitlines():
  r=bytes.fromhex(line[1:]);assert sum(r)&255==0
  if r[3]==0:a=int.from_bytes(r[1:3],'big');assert a+r[0]<=8192;image[a:a+r[0]]=r[4:4+r[0]]
 addresses=(addresses_dir/'addresses.bin').read_bytes();count=len(addresses)//2
 assert image[0x800:0x800+count]==addresses[1::2]
 assert image[0x900:0x900+count]==bytes(v*2 for v in addresses[0::2])
 image[0x1f00:]=bytes([0xa5])*256;(out/'music.bin').write_bytes(image)
 return image,labels

def main():
 apply();p=argparse.ArgumentParser();p.add_argument('--prepare',action='store_true');a=p.parse_args();OUT.mkdir(parents=True,exist_ok=True);GEN.mkdir(parents=True,exist_ok=True)
 if a.prepare or not reference_current():original()
 music=convert();
 from menu_background import FONT
 words=[]
 for code in range(32,96):
  for row in FONT.get(chr(code),[0]*7)+[0]:
   value=sum(((row>>(4-i))&1)<<(24-4*i)for i in range(5));words.extend([value>>16,value&65535])
 (GEN/'menu_font.h').write_text('static const u16 menu_font[]={'+','.join(map(str,words))+'};\n')
 image,labels=z80();base=BASE/'stunts-svp-horizon-lut.bin';manifest=json.loads((BASE/'manifest.json').read_text())['files'];assert sha(base)==manifest[base.name]['sha256'] and sha(BASE/'live.elf')==manifest['live.elf']['sha256']
 raw=bytearray(base.read_bytes());s=symbols(BASE/'live.elf');header=['#include "menu_font.h"','#define MUSIC_MENU_RAM '+hex(s['editor_workspace']['address'])+'UL','static const u8 music_image[8192]={'+','.join(map(str,image))+'};']
 # Three ordinary free banks; preserve every linked section and protected page.
 ranges=[(0x54140,0xa0000),(0xe66e8,0x100000),(0x273cc,0x40000)];bank=0;cursor=ranges[0][0];streams=[]
 for song in music['songs']:
  for case in song['cases']:
   data=(GEN/(song['id']+'-'+case['region']+'.stream')).read_bytes()
   if cursor+len(data)>ranges[bank][1]:bank+=1;cursor=ranges[bank][0]
   assert cursor+len(data)<=ranges[bank][1] and not any(raw[cursor:cursor+len(data)])
   raw[cursor:cursor+len(data)]=data;streams.append(dict(song=song['id'],region=case['region'],address=cursor,bytes=len(data)));cursor=(cursor+len(data)+1)&~1
 header+=['static const u8 *const music_streams[]={'+','.join('(const u8*)'+hex(x['address'])+'UL'for x in streams)+'};','static const u32 music_sizes[]={'+','.join(str(x['bytes'])+'UL'for x in streams)+'};','static const char *const music_names[]={"TITLE / INTRO","SELECTION / MENU","RACE END","VICTORY"};']
 (GEN/'music_test_assets.h').write_text('\n'.join(header)+'\n')
 linker=GEN/'menu.ld';linker.write_text('''OUTPUT_ARCH(m68k)
ENTRY(music_menu)
SECTIONS {
 .text 0x8000 : { *(.text*) *(.rodata*) }
 .data : { *(.data*) }
 .bss : { *(.bss*) *(COMMON) }
 /DISCARD/ : { *(.comment*) *(.eh_frame*) }
}
ASSERT(SIZEOF(.text) <= 0x8000, "music menu exceeds free low bank")
ASSERT(SIZEOF(.data) == 0, "no initialized mutable globals")
ASSERT(SIZEOF(.bss) == 0, "no extra static RAM")
''')
 args=[PREFIX+'gcc','-m68000','-mshort','-Os','-fwrapv','-ffreestanding','-fno-builtin','-fomit-frame-pointer','-nostdlib','-Isrc','-I'+str(GEN),'-Wl,-T,'+str(linker)+',--build-id=none,-Map='+str(OUT/'menu.map')]
 for name,original_name in [('original_audio_init','audio_init'),*[(n,n)for n in ['menu_active','menu_track_index','menu_car_index','menu_opponent_index','editor_custom_active']]]:args+=['-Wl,--defsym='+name+'='+hex(s[original_name]['address'])]
 run([*args,'src/music_test.c','src/pad.c','-lgcc','-o',OUT/'menu.elf']);run([PREFIX+'objcopy','-O','binary',OUT/'menu.elf',OUT/'menu.bin']);code=(OUT/'menu.bin').read_bytes();assert not any(raw[0x8000:0x8000+len(code)]);raw[0x8000:0x8000+len(code)]=code
 entry=symbols(OUT/'menu.elf')['music_menu']['address'];at=s['menu_choose']['address'];raw[at:at+6]=bytes.fromhex('4ef9')+struct.pack('>I',entry)
 struct.pack_into('>H',raw,0x18e,sum(v[0]for v in struct.iter_unpack('>H',raw[0x200:]))&65535);rom=OUT/'stunts-svp-h40-music.bin';rom.write_bytes(raw);assert len(raw)==0x200000
 report=dict(format='h40-music-test-v1',rom_sha256=sha(rom),rom_bytes=len(raw),base_rom_sha256=sha(base),source_tree_sha256=source_tree_sha256(),menu_code_and_embedded_driver_bytes=len(code),music_stream_bytes=sum(x['bytes']for x in streams),added_rom_payload_bytes=len(code)+sum(x['bytes']for x in streams),music_stream_alignment_bytes=sum(x['bytes']&1 for x in streams),added_rom_allocated_bytes=len(code)+sum(x['bytes']+(x['bytes']&1)for x in streams),remaining_linkable_bytes=921104-len(code)-sum(x['bytes']+(x['bytes']&1)for x in streams),music_z80_code_bytes=labels['l__CODE'],music_z80_lookup_bytes=512,music_z80_lookup_addresses=[0x800,0x900],music_z80_data_bytes=labels['l__DATA'],music_image_bytes=8192,z80_ring_bytes=4096,main_static_ram_added_bytes=0,menu_workspace_address=s['editor_workspace']['address'],status_address=0xff00c0,menu_hook_address=at,menu_entry=entry,streams=streams,game_symbols={n:s[n]['address']for n in ['state','menu_active','menu_car_index','menu_track_index','scene_first_person','cockpit_active']},conversion=music)
 (OUT/'build.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items()if k!='conversion'},indent=2))
if __name__=='__main__':main()
