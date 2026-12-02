#!/usr/bin/env python3
"""Compile a self-contained sound-RAM image; emit its generated ROM include."""
import argparse
import hashlib
import json
import re
import subprocess
import os
import tempfile
from project_paths import ROOT, GENERATED
from z80_toolchain import Z80Toolchain
from prepare_audio import prepare
from audio_patch import tables

def write_generated(path,text):
    # Concurrent target builds share converted tables, never partial headers.
    if path.exists() and path.read_text()==text:return
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,
                                     prefix='.'+path.name,suffix='.tmp',delete=False) as f:
        f.write(text);temporary=f.name
    os.replace(temporary,path)

def assets():
    source=prepare()
    out=GENERATED/'audio-z80';out.mkdir(parents=True,exist_ok=True)
    text=(source/'audio_assets.h').read_text().split('static const u16 audio_frequencies',1)[0]
    records=json.loads((source/'inventory.json').read_text())['instruments']
    assert all(not records[i]['original_instrument'][17] for i in [0,4,5,7,8])
    assert [i for i in [4,5,7,8] if records[i]['original_instrument'][40]==0x90]==[5]
    assert all(max(int.from_bytes(bytes(records[i]['original_instrument'][n:n+2]),'little') for n in [28,30,32,34,36,38])<32768 for i in [0,4,5,7,8])
    pitches=[]
    notes=[81,86,91,96,102,108,114,121,128,136,144,153]
    for record in records:
        p=record['original_instrument'] or [0]*94
        n=(record['sequence']['note']+(p[16] if p[16]<128 else p[16]-256))&255
        pitches.append((((n//12)&7)<<10)|notes[n%12])
    # Keep only the five reachable instruments; original IDs stay stable.
    prefix=['/* Generated original SFX parameters; unused music/start/stop voices omitted. */']
    for i in [0,4,5,7,8]:
        prefix.append('static const u8 instrument_'+str(i)+'[53]={'+','.join(map(str,records[i]['original_instrument'][:53]))+'};')
    prefix.append('static const u8 * const audio_instruments[9]={'+','.join('instrument_'+str(i) if i in [0,4,5,7,8] else '0' for i in range(9))+'};')
    prefix.append('static const u16 audio_note_durations[9]={'+','.join(str(r['sequence']['duration']) for r in records)+'};')
    prefix.append('static const u16 audio_note_pitches[9]={'+','.join(map(str,pitches))+'};')
    # Runtime logic reads only bytes 0..52; translated operator data lives in tables.
    text='\n'.join(prefix)+'\n'+tables(records)
    for raw in range(5958):
        numerator=raw<<16;block=0
        while numerator>511*50000: numerator>>=1;block+=1
        selected=4 if raw>3118 else 3 if raw>1559 else 2 if raw>779 else 1 if raw>389 else 0
        assert block==selected and numerator//50000==((raw*4096//3125)>>selected)
    ratios=[(n*4096)//3125 for n in range(6017)]
    ratio_coarse=[];ratio_steps=[]
    for base in range(0,6016,32):
        ratio_coarse.append(ratios[base])
        mask=sum((ratios[base+n+1]-ratios[base+n]-1)<<n for n in range(32))
        assert all(ratios[base+n]==ratios[base]+n+(mask&((1<<n)-1)).bit_count() for n in range(32))
        ratio_steps.append(mask)
    text+='static const u16 ratio_coarse[188]={'+','.join(map(str,ratio_coarse))+'};\n'
    text+='static const u32 ratio_steps[188]={'+','.join(str(n)+'UL' for n in ratio_steps)+'};\n'
    coarse=[];masks=[]
    for clock in [53693175/7,53203424/7]:
        table=[round(i*4*3579545/clock) for i in range(1024)]
        for block in range(64):
            base=block*16;coarse.append(table[base]);mask=0
            for bit in range(15):
                step=table[base+bit+1]-table[base+bit]
                assert step in [1,2];mask|=(step-1)<<bit
            masks.append(mask)
            for n in range(16):
                assert table[base+n]==table[base]+n+(mask&((1<<n)-1)).bit_count()
    text+='static const u16 frequency_coarse[128]={'+','.join(map(str,coarse))+'};\n'
    text+='static const u16 frequency_steps[128]={'+','.join(map(str,masks))+'};\n'
    text+='static const u8 population[256]={'+','.join(str(n.bit_count()) for n in range(256))+'};\n'
    text+='static const u16 prefix_masks[16]={'+','.join(str((1<<n)-1) for n in range(16))+'};\n'
    text+='''static u16 z80_frequency(u16 region,u16 fn) {
        u8 index=(fn>>4)+(region?64:0),n=fn&15;
        u16 mask=frequency_steps[index]&prefix_masks[n];
        return frequency_coarse[index]+n+population[(u8)mask]+population[mask>>8];
    }
'''
    text+='static const u8 byte_prefix[8]={0,1,3,7,15,31,63,127};\n'
    text+='''static u16 engine_ratio(u16 raw) {
        u8 n=raw&31;
        const u8 *mask=(const u8 *)(ratio_steps+(raw>>5));
        u16 value=ratio_coarse[raw>>5]+n;
        while(n>=8){value+=population[*mask++];n-=8;}
        return value+population[*mask&byte_prefix[n]];
    }
'''
    write_generated(out/'audio_z80_assets.h',text)
    return out

def build(output):
    output.mkdir(parents=True,exist_ok=True)
    data=assets();compiler=Z80Toolchain();version=compiler.version
    crt=output/'crt.rel';sound=output/'sound.rel';image_path=output/'sound.ihx'
    compiler.assemble(ROOT/'src/z80/crt.S',crt)
    compiler.compile(ROOT/'src/z80/sound.c',sound,includes=[ROOT/'src',data])
    def symbols():
        return {name:int(value,16) for value,name in re.findall(r'^\s*([0-9A-F]{8})\s+([ls]__\w+)',(output/'sound.map').read_text(),re.M)}
    compiler.link(image_path,[sound,crt],data=0x4000)
    m=symbols();home=0x40+m['l__CODE'];initializer=home+m['l__HOME']
    start=(initializer+m['l__INITIALIZER']+1)&~1
    compiler.link(image_path,[sound,crt],data=start,home=home,initializer=initializer)
    m=symbols();end=m['s__INITIALIZED']+m['l__INITIALIZED']
    assert end<=0x1e00, ('Sound program overlaps mailbox',hex(end))
    image=bytearray(8192)
    for line in (output/'sound.ihx').read_text().splitlines():
        record=bytes.fromhex(line[1:]);assert sum(record)&255==0
        size=record[0];addr=int.from_bytes(record[1:3],'big');kind=record[3]
        if kind==0:
            assert addr+size<=0x1e00
            image[addr:addr+size]=record[4:4+size]
        else: assert kind==1
    image[m['s__INITIALIZED']:end]=image[initializer:initializer+m['l__INITIALIZER']]
    image[0x1f00:]=bytes([0xa5])*256
    (output/'sound.bin').write_bytes(image)
    literal = image[:0x1f00].rstrip(b'\0')
    assert len(literal) <= 0x1e00
    assert literal.ljust(0x1f00, b'\0') + bytes([0xa5])*256 == image

    def declaration(data):
        lines = [','.join(str(v) for v in data[n:n+32])+',' for n in range(0,len(data),32)]
        return f'static const u8 z80_sound_image[{len(data)}]={{\n'+'\n'.join(lines)+'\n};\n'

    header = ('/* Generated RAM-resident Z80 SFX driver. */\n'
              '#ifdef H40_OPTIONS\n'+declaration(literal)+
              '#else\n'+declaration(image)+'#endif\n')
    write_generated(output/'sound_driver.h',header)
    report=dict(ram_image_sha256=hashlib.sha256(image).hexdigest(),program_end=end,
                data_start=m['s__DATA'],code_bytes=m['l__CODE']+m['l__HOME'],data_bytes=m['l__DATA']+m['l__INITIALIZED'],
                mailbox=0x1e00,stack_bottom=0x1f00,stack_bytes=256,rom_reads=False,compiler='SDCC 4.2.0 #13081')
    write_generated(output/'driver.json',json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
    return output

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=__import__('pathlib').Path,default=ROOT/'build/audio-z80/driver')
    build(parser.parse_args().output)
