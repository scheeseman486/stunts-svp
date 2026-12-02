#!/usr/bin/env python3
"""Build private whole-renderer controls for shared-SVP horizon timing.

No production source hooks are enabled and no canonical ROM is replaced.
"""
import argparse,hashlib,json,os,re,shutil,struct,subprocess,sys
from pathlib import Path
from project_paths import ROOT,BUILD,GENERATED,ARTIFACTS,source_tree_sha256
from build_resources import apply
from capture_policy import require_source
from build_simulation import PREFIX
from editor_baked_validation import symbols
from rom_layout import sections,usage
from svp_horizon_source import generate
import svp_horizon_fine_adapter as adapter

THEMES=['DESERT','TROPICAL','ALPINE','CITY','COUNTRY']
BASE=ARTIFACTS/'baselines/panorama-before-reconstruction'
OUT=BUILD/'svp-horizon-fine';GEN=GENERATED/'validation/svp-horizon-fine';EVIDENCE=ARTIFACTS/'evidence/svp-horizon-fine'
KERNEL_SOURCE=ROOT/'tools/svp_horizon_fine_fixture/transform.svp'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text())
def run(args,**kw):return subprocess.run(list(map(str,args)),cwd=ROOT,check=True,**kw)
def save(p,value):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value,indent=2)+'\n')

def assemble():
    p=OUT/'transform.bin'
    r=run([ROOT/'.cache/tooling/ssp16asm/release/ssp16asm',KERNEL_SOURCE,p],text=True,capture_output=True)
    assert 'Application error'not in r.stdout,r.stdout
    (OUT/'transform-assembly.log').write_text(r.stdout+r.stderr)
    labels={k:int(v,16)for k,v in re.findall(r'(?m)^(\w+) -> ([0-9A-Fa-f]+)$',r.stdout)}
    assert labels['horizon_transform']==0 and labels['horizon_end']<0x3f0
    raw=bytearray(p.read_bytes());at=(labels['edge_patch_shift']+1)*2;assert struct.unpack_from('>H',raw,at)[0]==0;struct.pack_into('>H',raw,at,0x8000+labels['edge_shift']+1);p.write_bytes(raw)
    save(GEN/'kernel.json',labels);return bytes(raw),labels

def install(raw,kernel,labels,worker_start=0x4000,slots_start=0x47e0):
    raw=bytearray(raw);before=bytes(raw)
    from rom_layout import svp_program_word
    start,end=worker_start,worker_start+(labels['horizon_end']+1)*2
    worker_word=svp_program_word(start,end-start)
    assert end<=slots_start
    svp_program_word(slots_start,8)
    assert not any(raw[start:end])and raw[0x1e50:0x1e52]==b'\0\0'
    # Explicit 3000 packing is unused by the playable renderer (which invokes
    # automatic pack-after-raster directly). Reuse its existing selector. This
    # adds NO instructions to ordinary commands, including the untilted path.
    assert struct.unpack_from('>9H',raw,0x610*2)==(0x0830,0xe800,0x0ffd,0x0830,5,0x4c00,0x463,0x1c00,0x0330)
    struct.pack_into('>H',raw,0x611*2,worker_word);struct.pack_into('>H',raw,0x614*2,8)
    raw[start:end]=kernel[:end-start]
    hs,he=labels['edge_raster_hook']*2,labels['edge_raster_hook_end']*2;assert not any(raw[hs:he]);raw[hs:he]=kernel[hs:he]
    raw[0x1e50:0x1e52]=struct.pack('>H',labels['horizon_end']+1)
    assert not any(raw[slots_start:slots_start+8])
    table=labels['horizon_wheel_slots']*2
    raw[slots_start:slots_start+8]=kernel[table:table+8]
    check=bytearray(raw)
    for lo,hi in [(start,end),(hs,he),(0x1e50,0x1e52),(slots_start,slots_start+8),(0xc22,0xc24),(0xc28,0xc2a)]:check[lo:hi]=before[lo:hi]
    assert check==before
    return raw,dict(command_hook_bytes=he-hs,transform_bytes=end-start,wheel_slot_table_bytes=8,overlay_length_bytes=2,overlay_words=labels['horizon_end']+1,total_added_svp_bytes=10+end-start+he-hs,selector_operand_words=[0x611,0x614],ordinary_dispatch_added_instructions=0)

def relocate(raw,game,slot_word=0x23f0):
    raw=bytearray(raw);changes={}
    def asm(name,text):
        src=game/(name+'.svp');dest=game/(name+'.bin');src.write_text(text)
        result=run([ROOT/'.cache/tooling/ssp16asm/release/ssp16asm',src,dest],text=True,capture_output=True)
        assert 'Application error'not in result.stdout,result.stdout
        return dest.read_bytes()
    before=(game/'vehicle-kernels/vehicle-sort.bin').read_bytes()
    text=(game/'vehicle-kernels/vehicle-sort.svp').read_text()
    assert text.count('addi a, d800')==3 and text.count('ld ext6, da00')==1
    after=asm('horizon-sort',text.replace('addi a, d800','addi a, d400').replace('ld ext6, da00','ld ext6, d600'))
    assert len(after)==len(before) and raw[0x1b000:0x1b000+len(before)]==before
    raw[0x1b000:0x1b000+len(after)]=after;changes['sort_relocated_operands']=4
    text=(game/'viewport-kernels/viewport-wheel.svp').read_text()
    old='    mod always, shl\n'*7+'    addi a, db00\n'
    assert text.count(old)==1
    after=asm('horizon-wheel',text.replace(old,f'    addi a, {slot_word:04x}\n    ld a, (a)\n',1))
    before=(game/'viewport-kernels/viewport-wheel.bin').read_bytes()
    assert raw[0x19800:0x19a00]==before[0x19800:0x19a00]
    raw[0x19800:0x19a00]=after[0x19800:0x19a00]
    # Keep viewport/actor-cache hooks intact; only the stats destination moves.
    span=raw[0x1a800:0x1b000];needle=struct.pack('>H',0xdd00)
    positions=[m.start()for m in re.finditer(re.escape(needle),span)];assert len(positions)==1,positions
    at=0x1a800+positions[0];struct.pack_into('>H',raw,at,0xf93e)
    changes.update(wheel_lookup_reserved_bytes=512,wheel_lookup_added_rom_bytes=0,wheel_statistics_operand_byte=at)
    return raw,changes

def inputs():
    original=GENERATED/'opponent-play/catalog'
    if not(original/'menu_genesis.c').exists() or (original/'horizon-runtime.json').exists():
        from build_opponent_play import prepare
        prepare()
    from prepare_editor import prepare as prepare_editor
    prepare_editor()
    streams={};metadata={}
    for theme in THEMES:
        p=original/('background-'+theme);counts=read(p/'assets.json')['preshear']
        stream,meta=generate(p)
        n=struct.unpack_from('>H',stream,4)[0];assert all((v>>4)and(v&15)for v in stream[16:16+n*32]),'Background transparency invalidates edge sky elision'
        (GEN/(theme+'.source')).write_bytes(stream);streams[theme]=stream;metadata[theme]=meta
    # Derive the released compiler-tail address with target C layouts, without
    # relying on the host's int/pointer sizes or writing into a live editor.
    source='#include "'+str(ROOT/'src/editor_track.c')+'"\nconst unsigned short bench_layout[] __attribute__((section(".bench_layout"),used))={__builtin_offsetof(MutableTrack,branches),sizeof(MutableTrack),sizeof(EditorWorkspace)};\n'
    (GEN/'layout.c').write_text(source)
    run([PREFIX+'gcc','-m68000','-mshort','-mstrict-align','-O2','-Isrc','-Ithird_party/restunts-bb11/src/restunts/c','-Igenerated/editor','-c',GEN/'layout.c','-o',OUT/'layout.o'])
    run([PREFIX+'objcopy','-j','.bench_layout','-O','binary',OUT/'layout.o',OUT/'layout.bin'])
    layout=struct.unpack('>3H',(OUT/'layout.bin').read_bytes());assert layout[0]+1280<=layout[2] and layout[0]+896<=layout[1]
    for name,candidate in [('control',False),('transform',True)]:
        cat=GEN/name/'catalog';shutil.copytree(original,cat,dirs_exist_ok=True)
        (cat/'menu_genesis.c').write_text(adapter.genesis((original/'menu_genesis.c').read_text(),candidate,layout[0]))
        (cat/'menu_game.c').write_text(adapter.game((original/'menu_game.c').read_text()))
        (cat/'cockpit_background.h').write_text(adapter.header((original/'cockpit_background.h').read_text(),candidate))
        (cat/'menu_background.c').write_text(adapter.background((original/'menu_background.c').read_text(),streams))
    report=dict(source_tree_sha256=source_tree_sha256(),themes=metadata,source_bytes=sum(len(v)for v in streams.values()),layout=dict(route_tail_offset=layout[0],mutable_track_bytes=layout[1],workspace_bytes=layout[2],map_stage_bytes=1280),ram_ownership=dict(pattern_stage_words=[0xd800,0xe000],edge_pack_dead_words=[0x5a00,0x5ac0],edge_status_words=[0xf9fe,0xfa00],sort_links_words=[0xd400,0xd601],wheel_cache_words=[[0xf700,0xf780],[0xf780,0xf800],[0xf820,0xf8a0],[0xf960,0xf9e0]],wheel_stats_words=[0xf93e,0xf940],mailbox_words=[0xf9e0,0xfa00],map_stage_bytes=1280,protocol='Asynchronous SVP row gathering writes only D800..E000. Stage survives all subsequent geometry, sorting and raster until pattern DMA. Fine tilt uses a raw-raster flag and a ROM-only tail-chain to an edge worker, then the existing packer. Only transparent foreground pixels in the partial left column are filled. Parameters reuse 384 pack-dead cartridge-RAM bytes. Whole untilted raster dispatch retains its instruction count; no edge work runs there. Sort links reuse geometry-dead D400..D600; all actor/cloud caches unchanged. Untilted views issue no panorama SVP commands; phase-three restore is a direct CPU copy only when both VRAM phase slots have changed.'),scope='Generated input/ownership plan, not a performance qualification.')
    save(EVIDENCE/'inputs.json',report);print(json.dumps(report['themes']),flush=True)
    return report

def build():
    from prepare_game_inputs import prepare as prepare_inputs
    prepare_inputs()
    if not(BUILD/'track/stunts-svp-track.bin').exists():
        run([sys.executable,'tools/build_scene.py','--scene','track'])
    data=inputs();kernel,labels=assemble()
    for name in ['control','transform']:
        # The private candidate intentionally has a different background format;
        # replace only its fixed-table validator with a format-specific assertion.
        script='''import sys\nfrom pathlib import Path\nsys.path.insert(0,'tools')\nimport background_row_policy\nfrom editor_baked_validation import symbols\ndef validate(path,**kw):\n s=symbols(Path(path));assert not any(n.startswith(('menu_common_','menu_banks_','menu_maps_','menu_patches_'))for n in s)\n assert len([n for n in s if n.startswith('horizon_')and n.split('_')[-1]in ['DESERT','TROPICAL','ALPINE','CITY','COUNTRY']])==5\n return dict(format='svp-horizon-uncompressed-v1',expanded_tables=0)\n'''
        script+='background_row_policy.validate_linked_patches=validate\n'
        script+="import build_live\nold_run=build_live.subprocess.run\ndef compile_menu(command,**kwargs):\n return old_run([str(Path('"+str(GEN/name/'catalog')+"')/'opponent_menu.c')if str(x)==str(Path('"+str(ROOT)+"')/'src/menu.c')else x for x in command],**kwargs)\nbuild_live.subprocess.run=compile_menu\nbuild_live.main()\n"
        args=['--play','--rate','20','--road-detail','near','--road-stipple','--menu-catalog',GEN/name/'catalog','--output',OUT/name]
        with(OUT/(name+'-build.log')).open('w')as log:run([sys.executable,'-c',script,*args],stdout=log,stderr=log)
        rom=OUT/name/'stunts-svp-play.bin'
        if name in ['control','transform']:
            if name=='control':
                from svp_horizon_bench import assemble as old_assemble,install as old_install
                import svp_horizon_bench as old
                prior=(old.OUT,old.GEN);old.OUT=OUT/'coarse-kernel';old.GEN=GEN/'coarse-kernel';old.OUT.mkdir(exist_ok=True);old.GEN.mkdir(exist_ok=True)
                old_kernel,old_labels=old_assemble();old.OUT,old.GEN=prior
                raw,control_code=old_install(rom.read_bytes(),old_kernel,old_labels);(OUT/'coarse-transform.bin').write_bytes(old_kernel)
            else:raw,code=install(rom.read_bytes(),kernel,labels)
            if name=='transform':
                # Same instruction count on level raster: only the existing
                # mask operand changes, reserving bit 0800 for raw completion.
                region=raw[0x640*2:0x680*2];needle=struct.pack('>H',0xf000);at=region.index(needle)+0x640*2;assert region.count(needle)==1;struct.pack_into('>H',raw,at,0xf800);assert struct.unpack_from('>H',raw,at+4)[0]>=0x640;struct.pack_into('>H',raw,at+4,labels['edge_raster_hook'])
            raw,relocation=relocate(raw,OUT/name)
            if name=='transform':code.update(relocation)
            struct.pack_into('>H',raw,0x18e,sum(v[0]for v in struct.iter_unpack('>H',raw[0x200:]))&65535);rom.write_bytes(raw)
    old=sum(s['size']for s in sections((BASE/'live.elf').read_bytes()));control=sum(s['size']for s in sections((OUT/'control/live.elf').read_bytes()));new=sum(s['size']for s in sections((OUT/'transform/live.elf').read_bytes()))
    oldsymbols=symbols(BASE/'live.elf');removed=sum(oldsymbols['menu_'+kind+'_'+theme]['bytes']for theme in THEMES for kind in ['common','banks','maps','patches'])
    bankfree=sum(v['capacity_bytes']-v['allocated_bytes']for v in usage((OUT/'transform/live.elf').read_bytes()).values())
    ram=read(OUT/'transform/build-play.json')['main_ram_bytes'];before=read(BASE/'build.json')['main_ram_bytes']
    retained=ARTIFACTS/'benchmarks/svp-horizon';expanded=sum(v['size']for v in sections((retained/'control-live.elf').read_bytes()));old_coarse=sum(v['size']for v in sections((retained/'transform-live.elf').read_bytes()))
    storage=dict(baseline_allocated_elf_bytes=old,retained_expanded_control_allocated_elf_bytes=expanded,control_allocated_elf_bytes=control,candidate_allocated_elf_bytes=new,removed_expanded_bytes=removed,uncompressed_tiles_and_indices_bytes=data['source_bytes'],cpu_adapter_and_link_effects_bytes=removed-data['source_bytes']-(expanded-new),fine_cpu_and_link_increment_bytes=new-control,rebuilt_control_fixture_link_delta_bytes=control-old_coarse,**code,fine_increment_bytes=new-control+code['total_added_svp_bytes']-control_code['total_added_svp_bytes'],net_rom_saved_including_code_bytes=expanded-new-code['total_added_svp_bytes'],benchmark_scaffolding_link_effect_bytes=expanded-old,total_test_rom_difference_from_production_bytes=old-new-code['total_added_svp_bytes'],usable_bank_free_bytes=bankfree-code['total_added_svp_bytes'],main_ram_before_bytes=before,main_ram_after_bytes=ram,main_ram_delta_bytes=ram-before,rom_file_bytes=(OUT/'transform/stunts-svp-play.bin').stat().st_size)
    report=dict(passed=True,source_tree_sha256=source_tree_sha256(),production_rom_sha256=sha(BASE/'game.bin'),control_rom_sha256=sha(OUT/'control/stunts-svp-play.bin'),transform_rom_sha256=sha(OUT/'transform/stunts-svp-play.bin'),storage=storage,scope='Private paired cheap seven-phase SVP control and fine-H-scroll candidate. Total savings compare the retained expanded control allocation with this candidate and charge all new adapter/test-fixture growth, plus fixed SVP additions. Fine increment compares the two freshly rebuilt canonical controls. Private, actual whole-renderer test ROMs. Full ELF allocation delta plus added fixed SVP code and wheel-slot indices, including CPU benchmark adapters. No stored derived pixel patterns. Asynchronous transformation; no next-frame geometry buffer gate. No production integration or canonical ROM replacement. Timing qualification is separate.')
    save(EVIDENCE/'build.json',report);print(json.dumps(storage),flush=True)

def main():
    apply();require_source('emulator-framebuffer')
    p=argparse.ArgumentParser();p.add_argument('--phase',choices=['build','inputs'],default='build');a=p.parse_args()
    for folder in [OUT,GEN,EVIDENCE]:folder.mkdir(parents=True,exist_ok=True)
    build()if a.phase=='build'else inputs()

if __name__=='__main__':main()
