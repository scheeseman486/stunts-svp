#!/usr/bin/env python3
"""Qualify baked UI packing against the frozen uncompressed production ROM."""
import gzip,hashlib,json,os,subprocess,zipfile
from pathlib import Path
import numpy as np
from project_paths import ROOT,BUILD,GENERATED,ARTIFACTS,source_tree_sha256
from build_resources import apply
from build_simulation import PREFIX
from capture_policy import require_source
from check_editor import pixels
from rom_layout import sections

BASE=ARTIFACTS/'baselines/editor-before-baked-packing'
OUT=BUILD/'editor/baked-packing'
EVIDENCE=ARTIFACTS/'evidence/editor-baked-packing'


def read(path):return json.loads(path.read_text())
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def symbols(path):
    output=subprocess.check_output([PREFIX+'nm','-S','--defined-only',path],text=True)
    return {p[3]:dict(address=int(p[0],16),bytes=int(p[1],16))for line in output.splitlines()if len(p:=line.split())==4}


def main():
    apply();require_source('emulator-framebuffer');digest=source_tree_sha256()
    OUT.mkdir(parents=True,exist_ok=True);EVIDENCE.mkdir(parents=True,exist_ok=True)
    current=read(ARTIFACTS/'evidence/editor-runtime/validation.json');before=read(BASE/'validation.json')
    game=BUILD/'opponent-play/game';metadata=read(game/'build-play.json')
    assert current['source_tree_sha256']==digest and current['rom_sha256']==sha(game/'stunts-svp-play.bin')
    assert before['rom_sha256']==sha(BASE/'game.bin')
    assert len(current['runtime'])==40 and len(before['runtime'])==36
    old,new=symbols(BASE/'game.elf'),symbols(game/'live.elf')
    packing=read(GENERATED/'editor/baked-packing.json')
    assert old['editor_baked_patterns']['bytes']==packing['raw_bytes']
    assert 'editor_baked_patterns'not in new
    assert new['editor_baked_offsets']['bytes']+new['editor_baked_bases']['bytes']==packing['directory_bytes']
    assert new['editor_baked_data']['bytes']==packing['payload_bytes']
    allocated=lambda p:sum(s['size']for s in sections(p.read_bytes()))
    old_total,new_total=allocated(BASE/'game.elf'),allocated(game/'live.elf')
    gross=packing['raw_bytes']-packing['packed_bytes'];net=old_total-new_total
    storage=dict(**packing,gross_data_saved_bytes=gross,linked_rom_saved_bytes=net,
        adapter_callers_and_link_alignment_bytes=gross-net,adapter_function_bytes=new['editor_baked_read']['bytes'],
        before_allocated_elf_rom_bytes=old_total,after_allocated_elf_rom_bytes=new_total,
        before_main_ram_bytes=read(BASE/'build.json')['main_ram_bytes'],after_main_ram_bytes=metadata['main_ram_bytes'],
        rom_file_bytes=(game/'stunts-svp-play.bin').stat().st_size,
        scope='All allocated ELF ROM sections including initialized RAM load data; full linked delta counts decoder, caller changes, counters and section alignment. Both ROM files stay padded to 2 MiB; board DRAM placement and cache capacities unchanged.')
    assert net>0 and storage['rom_file_bytes']==2097152
    identical_native=identical_runtime=0
    palette=(GENERATED/'editor/palette.bin').read_bytes()
    with zipfile.ZipFile(BASE/'states.zip')as z:
        for name in z.namelist():
            if name.startswith('native/'):
                actual=BUILD/'editor'/name
                assert np.array_equal(pixels(z.read(name),palette),pixels(actual.read_bytes(),palette)),name
                identical_native+=1
        timing=[]
        for after in current['runtime']:
            name,region=after['case'],after['region']
            previous=next((c for c in before['runtime']if(c['case'],c['region'])==(name,region)),None)
            if previous is None:
                assert (name=='help-reopen' and after['exact_help_opens']==7 and after['exact_help_closes']==6)or(name=='race-help' and after['race_records']==80)
                continue
            if not name.startswith('race-')and name!='main-menu':
                stem=region+'-'+name
                assert np.array_equal(pixels(z.read('runtime/'+stem+'.vram'),z.read('runtime/'+stem+'.cram')),
                    pixels((ARTIFACTS/'evidence/editor-runtime'/(stem+'.vram')).read_bytes(),(ARTIFACTS/'evidence/editor-runtime'/(stem+'.cram')).read_bytes())),stem
                identical_runtime+=1
            maximum=lambda c,key:max((r[key]for r in c['renders']),default=0)
            timing.append(dict(case=name,region=region,
                before_max_render_ms=maximum(previous,'ms'),after_max_render_ms=maximum(after,'ms'),
                before_max_prepare_ms=maximum(previous,'prepare_ms'),after_max_prepare_ms=maximum(after,'prepare_ms'),
                one_frame_updates_checked=after['one_frame_updates_checked'],
                baked_decodes=sum(r['baked_decodes']for r in after['renders']),
                baked_misses=sum(r['baked_misses']for r in after['renders']),baked_hits=sum(r['baked_hits']for r in after['renders']),
                renders=after['renders']))
    taps=[]
    for label in ['before','after']:
        for region in ['ntsc','pal']:
            for name,start in [('cursor',2),('paint',2),('scroll',2),('horizon-choices',5),('slot-choices',6),('name-choices',9)]:
                folder=OUT/label;folder.mkdir(exist_ok=True);prefix=folder/(region+'-'+name)
                script=(BASE/'steps'if label=='before'else BUILD/'editor')/(region+'-'+name+'.steps')
                rom=BASE/'game.bin'if label=='before'else game/'stunts-svp-play.bin'
                save=GENERATED/'validation/editor/full-slots.srm'if name=='slot-choices'else '-'
                args=[BUILD/'editor/gx-editor',rom,region,script,prefix,save,'ui','0']
                result=subprocess.run(list(map(str,args)),text=True,capture_output=True,timeout=180,env=dict(os.environ,EDITOR_ONE_REFRESH='1'))
                assert result.returncode==0,(label,region,name,result.stdout,result.stderr)
                row=json.loads(result.stdout);assert row['passed']and not row['blackouts']and not row['unsafe_batches']
                ordinary=[r for r in row['renders']if r['input_step']>=start]
                assert ordinary and all(r['commits']==1 and r['refreshes_crossed']==1 for r in ordinary),(label,region,name,ordinary)
                events={e['step']:e for e in row['input_events']}
                latencies=[]
                for render in ordinary:
                    event=events[render['input_step']]
                    assert event['first_frame']and event['visible_frame']
                    latency=event['visible_frame']-event['first_frame']
                    assert 0<=latency<=1,(label,region,name,event)
                    latencies.append(latency)
                taps.append(dict(build=label,case=name,region=region,one_refresh_inputs=len(latencies),maximum_visible_refreshes=max(latencies),result=row))
                print(label,region,name,'one-refresh inputs',len(latencies),flush=True)
    assert source_tree_sha256()==digest,'Sources changed during qualification'
    report=dict(passed=True,source_tree_sha256=digest,before_rom_sha256=before['rom_sha256'],rom_sha256=current['rom_sha256'],storage=storage,
        exact_native_states=identical_native,exact_runtime_screens=identical_runtime,
        one_frame_updates_checked=sum(c['one_frame_updates_checked']for c in current['runtime']),
        one_refresh_taps=taps,timing_and_cache=timing,
        validation_scope='Pinned Genesis Plus GX PAL/NTSC. Original 36 scenarios plus repeated Help and racing-after-Help in both regions, and paired single-physical-refresh pad taps. Original native/runtime UI pixels compare with frozen uncompressed data; Help compares with a fresh reference. Every editor DSP job checks exact results and DRAM ownership. Cold opens reported separately from ordinary-update deadlines; no hardware qualification.')
    (EVIDENCE/'validation.json').write_text(json.dumps(report,indent=2)+'\n')
    (EVIDENCE/'runtime-validation.json.gz').write_bytes(gzip.compress(json.dumps(current).encode(),mtime=0))
    print(json.dumps(dict(storage=storage,exact_native_states=identical_native,exact_runtime_screens=identical_runtime,one_frame_updates_checked=report['one_frame_updates_checked']),indent=2))


if __name__=='__main__':main()
