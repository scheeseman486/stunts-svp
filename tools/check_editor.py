"""Editor model, storage power-loss, native VDP and real GX input/save checks."""
import argparse,hashlib,json,struct,subprocess,zipfile,os
from pathlib import Path
import numpy as np
from PIL import Image
from build_resources import command
from project_paths import ROOT,BUILD,ARTIFACTS,GENERATED,source_tree_sha256
from capture_policy import require_source
from prepare_editor import prepare

def run(args,**kwargs):return subprocess.run(command(args),cwd=ROOT,check=True,**kwargs)
def png(prefix):
    require_source('emulator-framebuffer')
    im=Image.open(prefix.with_suffix('.ppm'));im.save(prefix.with_suffix('.png'));im.resize((im.width*3,im.height*3),Image.Resampling.NEAREST).save(prefix.with_name(prefix.name+'-3x.png'))

def pixels(vram,palette):
    """Decode the two editor planes; no display or OS capture involved."""
    packed=np.frombuffer(vram,np.uint8)[:49152].reshape(1536,8,4)
    patterns=np.empty((1536,8,8),np.uint8)
    patterns[:,:,::2]=packed>>4;patterns[:,:,1::2]=packed&15
    colours=np.frombuffer(palette,'>u2')
    image=np.zeros((28,40,8,8),np.uint16)
    for base in (0xe000,0xc000):
        names=np.frombuffer(vram[base:base+4096],'>u2').reshape(32,64)[:28,:40]
        tiles=patterns[names&2047]
        tiles=np.where((names&0x0800)[:,:,None,None]!=0,tiles[:,:,:,::-1],tiles)
        tiles=np.where((names&0x1000)[:,:,None,None]!=0,tiles[:,:,::-1,:],tiles)
        rgb=colours[((names>>13)&3)[:,:,None,None]*16+tiles]
        image=np.where(tiles!=0,rgb,image)
    return image.transpose(0,2,1,3).reshape(224,320)

def palette_proof(native,assets):
    from dos_font import decode
    with zipfile.ZipFile(ROOT/'DOS/STUNTS11.zip') as dos:
        _,glyphs=decode(dos.read('FONTDEF.FNT'))
    delete_x=np.unpackbits(np.array(glyphs[ord('X')],np.uint8)).reshape(8,8).astype(bool)
    icon_y=71+3*12 # The frozen native dialog fixtures select slot four.
    baseline=ARTIFACTS/'baselines/editor-before-palettes'
    manifest=json.loads((baseline/'manifest.json').read_text())
    archive=baseline/'native-states.zip'
    assert hashlib.sha256(archive.read_bytes()).hexdigest()==manifest['archive_sha256']
    checked=identical=padded=0
    with zipfile.ZipFile(archive) as z:
        old_palette=z.read('palette.bin');new_palette=(assets/'palette.bin').read_bytes()
        for name in z.namelist():
            if not name.endswith('.vram'):continue
            before=pixels(z.read(name),old_palette)
            after=pixels((native/name).read_bytes(),new_palette)
            dialog=int(name.split('-dialog-')[1].split('.')[0]) if '-dialog-' in name else 0
            boxes={1:(80,48,160,132),2:(52,32,216,160),3:(52,32,216,160),4:(52,54,216,120),5:(52,64,216,96),6:(52,64,216,96),7:(48,64,224,100),8:(48,72,224,80),9:(48,56,224,128)}
            revised={1:(80,48,160,104),4:(52,54,216,104),5:(52,64,216,80),6:(52,64,216,72),
                     7:(48,72,224,72),8:(48,80,224,64),9:(48,56,224,128)}
            changed=np.zeros((224,320),bool)
            if dialog:
                x,y,w,h=boxes[dialog]
                left,top,right,bottom=x//8*8,y//8*8,(x+w+7)//8*8,(y+h+7)//8*8
                if dialog in revised:
                    changed[top:bottom,left:right]=True
                    x,y,w,h=revised[dialog]
                    left,top,right,bottom=x//8*8,y//8*8,(x+w+7)//8*8,(y+h+7)//8*8
                    changed[top:bottom,left:right]=True
                else:
                    old_border=np.zeros_like(changed)
                    old_border[y:y+h,x:x+w]=True
                    old_border[y+1:y+h-1,x+1:x+w-1]=False
                    outside=np.zeros_like(changed)
                    outside[top:bottom,left:right]=True
                    outside[y:y+h,x:x+w]=False
                    changed=outside|old_border
                inset=np.zeros_like(changed)
                inset[top:bottom,left:right]=True
                inset[top+4:bottom-3,left+4:right-3]=False
                red=np.zeros_like(changed)
                red[top+4:bottom-3,left+4:right-3]=True
                red[top+5:bottom-4,left+5:right-4]=False
                changed|=inset|red
                if dialog in (2,3):
                    changed[168:190,60:260]=True
                    assert np.all(after[icon_y:icon_y+8,248:256][delete_x]==0x000a),name+' Delete icon must be red'
                    changed[icon_y:icon_y+8,248:256]|=delete_x
                assert not np.any(after[inset]),name+' dialog padding must be black'
                assert np.all(after[red]==0x000a),name+' dialog outline must be red'
            assert np.array_equal(before[~changed],after[~changed]),name+' changed artwork outside the verified dialog regions'
            padded+=bool(changed.any());identical+=np.array_equal(before,after)
            checked+=1
    assert checked==manifest['states']
    return {'reference_states_checked':checked,'pixel_identical_states':int(identical),'dialog_padding_states':padded,'unchanged_pixels_outside_dialog_changes':True,'dialog_padding_is_black':True,'dialog_outline_is_red':True,**json.loads((assets/'assets.json').read_text())['palette_sharing']}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--host-only',action='store_true');parser.add_argument('--case');args=parser.parse_args()
    require_source('project-renderer')
    if not args.host_only:require_source('emulator-framebuffer')
    out=BUILD/'editor';out.mkdir(exist_ok=True);assets=prepare();native=out/'native';native.mkdir(exist_ok=True)
    from editor_original_rules import prepare as original_rules
    original_rule_sources=original_rules(assets)
    run(['cc','-std=c99','-O2','-Wall','-Wextra','-Wno-misleading-indentation','-fsanitize=undefined','-fno-sanitize-recover=all','-Isrc','-DH40_OPTIONS','tools/test_save_store.c','src/save_store.c','-o',out/'test-save'])
    storage=json.loads(subprocess.check_output([out/'test-save'],text=True))
    run(['cc','-std=c99','-O2','-Wall','-Wextra','-Wno-misleading-indentation','-fsanitize=undefined','-fno-sanitize-recover=all','-Isrc','-I'+str(assets),'tools/test_editor.c','src/editor_model.c','src/editor_render.c','src/save_store.c',assets/'editor_assets.c','-o',out/'test-editor'])
    full_slots=GENERATED/'validation/editor/full-slots.srm';full_slots.parent.mkdir(parents=True,exist_ok=True)
    model=json.loads(subprocess.check_output([out/'test-editor',native,full_slots,assets/'baked-reference.bin'],text=True))
    model['exact_baked_tiles']=json.loads((assets/'baked-packing.json').read_text())
    report={'storage':storage,'native':model,'assets':json.loads((assets/'assets.json').read_text()),'placement_oracle_sources':original_rule_sources,'palette':palette_proof(native,assets),'runtime':[],'source_tree_sha256':source_tree_sha256()}
    evidence=ARTIFACTS/'evidence/editor-runtime';evidence.mkdir(parents=True,exist_ok=True)
    if not args.host_only:
        from gx_build import link_frontend
        from build_simulation import PREFIX
        game=BUILD/'opponent-play/game';symbols=subprocess.check_output([PREFIX+'nm',game/'live.elf'],text=True)
        sym={p[-1]:int(p[0],16) for line in symbols.splitlines() if len(p:=line.split())==3}
        fields=['track','entry','name','active','dirty','focus','page','px','py','button','column','row','vx','vy','selected','terrain','dialog','choice','slot','caret','pending','redraw','accepted','saved_slot','message','placement_error']
        source='#include "editor.h"\nconst u16 layout[] __attribute__((section(".editorlayout")))={'+','.join('__builtin_offsetof(Editor,'+f+')' for f in fields)+'};\n'
        (out/'layout.c').write_text(source)
        run([PREFIX+'gcc','-m68000','-mshort','-mstrict-align','-Isrc','-c',out/'layout.c','-o',out/'layout.o'])
        run([PREFIX+'objcopy','-O','binary','--only-section=.editorlayout',out/'layout.o',out/'layout.bin'])
        offsets=dict(zip(fields,struct.unpack('>'+str(len(fields))+'H',(out/'layout.bin').read_bytes())))
        e={k:sym['editor']+v for k,v in offsets.items()}
        link_frontend(ROOT/'tools/gx_editor.c',out/'gx-editor')
        def step(pad,address,value,width=2,mouse=0,x=0,y=0):return [pad,address,value,width,mouse,x,y]
        enter=[step(0,sym['menu_active'],1),step(32,sym['editor_active'],1)]
        # Route through whole part owners. Continuation cells are no longer
        # independent controller stops, so the old six-down fixture is invalid.
        import re
        from collections import deque
        asset_source=(assets/'editor_assets.c').read_text()
        def values(symbol):return list(map(int,re.findall(r'\d+',asset_source.split('const u8 '+symbol)[1].split('=',1)[1].split(';',1)[0])))
        catalogue=values('editor_picker');multi=values('editor_multi')
        def owner(page,x,y):
            ox,oy=x,y
            if page!=10:
                for r in range(max(0,y-1),y+1):
                    for c in range(max(0,x-1),x+1):
                        ident=catalogue[page*36+r*6+c]
                        if 0<ident<186 and x<=c+bool(multi[ident]&2) and y<=r+bool(multi[ident]&1):ox,oy=c,r
            return ox,oy
        def advance(state,pad):
            page,x,y=state
            if y==6:
                if pad==4:page=max(0,page-1)
                if pad==8:page=min(10,page+1)
                if pad==1:x,y=owner(page,x,5)
            else:
                x,y=owner(page,x,y);ident=catalogue[page*36+y*6+x];m=0 if page==10 or ident>=186 else multi[ident]
                if pad==4:x=max(0,x-1)
                if pad==8 and x+1+bool(m&2)<6:x+=1+bool(m&2)
                if pad==1:y=max(0,y-1)
                if pad==2:y=min(6,y+1+bool(m&1))
                if y<6:x,y=owner(page,x,y)
            return page,x,y
        def route(start,target):
            pending=deque([(start,[])]);seen={start}
            while pending:
                state,path=pending.popleft()
                if state==target:return path
                for pad in (1,2,4,8):
                    nxt=advance(state,pad)
                    if nxt in seen:continue
                    seen.add(nxt);i=next(i for i in range(3)if state[i]!=nxt[i]);pending.append((nxt,path+[step(pad,e[['page','px','py'][i]],nxt[i])]))
            raise AssertionError(('unreachable picker owner',start,target))
        terrain_selection=[step(32,e['focus'],1)]+route((0,0,0),(10,1,0))+[step(64,e['terrain'],1)]
        save=enter+terrain_selection+[step(64,e['track']+901+12*30+12,1,1)]
        buttons=[step(32,e['focus'],1),step(32,e['focus'],2)]
        select_load=[step(2,e['button'],1)]
        select_save=[*select_load,step(2,e['button'],3)]
        select_help=[step(1,e['button'],4)]
        save += buttons+select_save
        save_ordinary_end=len(save)
        save += [step(64,e['dialog'],3),step(64,e['dialog'],4),step(1,e['name'],ord('W'),1),step(128,e['dialog'],0)]
        legacy_save=enter+[step(32,e['focus'],1)]+[step(2,e['py'],i)for i in range(1,7)]+[step(8,e['page'],i)for i in range(1,11)]+[step(1,e['py'],i)for i in range(5,-1,-1)]+[step(8,e['px'],1),step(64,e['terrain'],1)]+save[len(enter)+len(terrain_selection):][:2]+[step(8,e['button'],i)for i in (1,2,3)]+save[save_ordinary_end:]
        def legacy_lines(name,region):
            lines=(out/(region+'-'+name+'.steps')).read_text().splitlines()
            if name=='save':
                # Frozen older ROMs still stop on continuation cells. Perform
                # the same terrain/save operation using their original inputs.
                lines=lines[:1]+[' '.join(f'{v:x}'if i<3 else str(v)for i,v in enumerate(row))for row in legacy_save]
            return lines
        load=enter+buttons+select_load+[step(64,e['dialog'],2),step(64,e['track']+901+12*30+12,1,1)]
        delete=enter+buttons+select_load+[step(64,e['dialog'],2),step(32,e['dialog'],6),step(64,e['dialog'],2)]
        mouse=enter+[step(0,e['dialog'],1,mouse=1,x=230,y=166),step(0,e['track']+900,4,1,mouse=1,x=130,y=132)]
        refresh=enter+[step(0,e['vx'],21,mouse=1,x=167,y=174),step(0,e['vy'],21,mouse=1,x=183,y=164),step(0,e['vx'],0,mouse=1,x=35,y=174),step(0,e['vy'],0,mouse=1,x=183,y=26)]
        stock_race=[step(0,sym['menu_active'],1),step(64,sym['menu_active'],0)]
        editor_race=enter+[step(128,sym['editor_custom_active'],1),step(0,sym['menu_active'],1),step(64,sym['menu_active'],0)]
        help_race=enter+buttons+select_help+[step(64,e['dialog'],9),step(16,e['dialog'],0),step(128,sym['editor_custom_active'],1),step(0,sym['menu_active'],1),step(64,sym['menu_active'],0)]
        cursor=enter+[step(8,e['column'],i) for i in (13,14,15)]+[step(4,e['column'],i) for i in (14,13,12)]
        scroll=enter+[step(8,e['column'],i) for i in range(13,22)]+[step(2,e['row'],i) for i in range(13,22)]+[step(4,e['column'],i) for i in range(20,10,-1)]+[step(1,e['row'],i) for i in range(20,10,-1)]
        paint=enter+[step(1,e['row'],11),step(64,e['track']+(29-11)*30+12,1,1),step(16,e['track']+(29-11)*30+12,0,1)]
        help_reopen=enter+buttons+select_help
        help_reopen += [step(64,e['dialog'],9),step(16,e['dialog'],0)]*3
        help_reopen += [step(32,e['focus'],0),step(1,e['row'],11),step(64,e['track']+(29-11)*30+12,1,1),step(32,e['focus'],1),step(32,e['focus'],2)]
        help_reopen += [step(64,e['dialog'],9),step(16,e['dialog'],0)]*2
        # Exercise another prepared family before reopening Help.
        help_reopen += [step(1,e['button'],3),step(64,e['dialog'],3),step(16,e['dialog'],0)]
        help_reopen += [step(2,e['button'],4),step(64,e['dialog'],9),step(16,e['dialog'],0),step(64,e['dialog'],9)]
        gates=enter+[step(64,e['placement_error'],4),step(1,e['row'],11),step(64,e['track']+(29-11)*30+12,1,1)]+terrain_selection+[step(64,e['placement_error'],2)]
        main_menu=[step(0,sym['menu_active'],1)]+[step(2,sym['menu_track_index'],i) for i in (1,2,3,4,5,6,0)]+[step(8,sym['menu_column'],1)]+[step(2,sym['menu_car_index'],i) for i in (10,0,1,2)]+[step(16,sym['menu_column'],2)]+[step(2,sym['menu_opponent_index'],i) for i in (1,2,3,4,5,0)]
        picker=enter+[step(32,e['focus'],1)]
        current=(0,0,0)
        for page in range(11):
            visited=set()
            for y in range(6):
                for x in (range(6)if y%2==0 else range(5,-1,-1)):
                    ox,oy=owner(page,x,y);target=(page,ox,oy)
                    if target in visited:continue
                    visited.add(target);picker+=route(current,target);current=target
        assert len(picker)<512,len(picker)
        # Select a two-by-two piece, then scroll its larger outline over the map.
        large=next((page,x,y,int(catalogue[page*36+y*6+x])) for page in range(10) for y in range(6) for x in range(6) if catalogue[page*36+y*6+x]<186 and multi[catalogue[page*36+y*6+x]]==3)
        page,x,y,piece=large
        large_scroll=enter+[step(32,e['focus'],1)]+route((0,0,0),(page,x,y))+[step(64,e['selected'],piece)]+scroll[2:]
        large_scroll_start=len(large_scroll)-len(scroll[2:])-1
        horizon_choices=enter+[step(32,e['focus'],1),step(32,e['focus'],2),step(64,e['dialog'],1)]+[step(2,e['choice'],i) for i in (4,5,0,1,2,3)]+[step(1,e['choice'],i) for i in (2,1,0,5,4,3)]+[step(16,e['dialog'],0)]
        slot_choices=enter+buttons+select_load+[step(64,e['dialog'],2)]+[step(2,e['choice'],i) for i in range(1,8)]+[step(1,e['choice'],i) for i in range(6,-1,-1)]+[step(16,e['dialog'],0)]
        name_choices=enter+buttons+select_save+[step(64,e['dialog'],3),step(64,e['dialog'],4)]+[step(8,e['caret'],i) for i in range(1,8)]+[step(4,e['caret'],i) for i in range(6,-1,-1)]+[step(1,e['name'],ord('W'),1)]
        button_navigation=enter+buttons+[
            step(pad,e['button'],button) for pad,button in
            [(1,4),(1,3),(8,5),(8,3),(4,5),(1,2),(4,1),(8,2),
             (2,5),(2,4),(2,0),(2,1),(2,3),(2,4)]]
        for region in ['ntsc','pal']:
            saved=None
            cases=[('main-menu',main_menu,None,0),('enter',enter,None,0),('cursor',cursor,None,0),('paint',paint,None,0),('scroll',scroll,None,0),('refresh',refresh,None,1),('gates',gates,None,0),('picker',picker,None,0),('large-scroll',large_scroll,None,0),('horizon-choices',horizon_choices,None,0),('slot-choices',slot_choices,'full',0),('name-choices',name_choices,None,0),('save',save,None,0),('load',load,'save',0),('delete',delete,'save',0),('mouse',mouse,None,1),('race-stock',stock_race,None,0),('race-editor',editor_race,None,0)]
            cases.append(('help-reopen',help_reopen,'full',0))
            cases.append(('button-navigation',button_navigation,None,0))
            cases.append(('race-help',help_race,None,0))
            for name,steps,input_save,variant in cases:
                if args.case and name!=args.case and not(args.case=='race' and name.startswith('race-')):continue
                prefix=evidence/(region+'-'+name);script=out/(region+'-'+name+'.steps')
                header=[sym['editor'],sym['editor_active'],sym['editor_frames'],sym['editor_input'],sym['menu_input'],e['redraw'],sym['editor_error'],sym['editor_buffered_events'],sym['editor_baked_decodes'],sym['editor_baked_misses'],sym['editor_baked_hits']]
                script.write_text(' '.join(f'{v:x}' for v in header)+'\n'+'\n'.join(' '.join(f'{v:x}' if i<3 else str(v) for i,v in enumerate(s)) for s in steps)+'\n')
                save_path=str(full_slots) if input_save=='full' else str(evidence/(region+'-'+input_save+'.srm')) if input_save else '-'
                mode=f"race:{sym['state']:x}:80" if name.startswith('race-') else 'ui'
                env=dict(os.environ,EDITOR_RENDER_DUMPS='1')if name=='help-reopen'else None
                result=subprocess.run([out/'gx-editor',game/'stunts-svp-play.bin',region,script,prefix,save_path,mode,str(variant)],text=True,capture_output=True,timeout=180,env=env)
                if result.returncode:raise RuntimeError(name+f' exit {result.returncode}: '+result.stdout+'\n'+result.stderr)
                row=json.loads(result.stdout)
                assert row['editor_frames']<=row['frames'],(name,region,'Editor sampled more than once per physical refresh')
                assert not row['unsafe_svp_commands']and row['editor_svp_commands']==row['verified_svp_jobs'],(name,region,'Unqualified editor SVP command')
                assert not row['unsafe_menu_patches'],(name,region,'Menu patch escaped VBlank')
                assert not row['unsafe_batches'],(name,region,'VRAM batch escaped VBlank')
                if not name.startswith('race-'):assert not row['blackouts'],(name,region,'Editor disabled display during redraw')
                ordinary_start={'picker':2,'large-scroll':large_scroll_start,'cursor':2,'paint':2,'scroll':2,'refresh':2,'gates':2,'horizon-choices':5,'slot-choices':6,'name-choices':9}
                ordinary=[r for r in row['renders'] if r['input_step']>=ordinary_start.get(name,65535)]
                if name=='save':ordinary=[r for r in row['renders'] if 2<=r['input_step']<save_ordinary_end]
                for render in ordinary:
                    sprite_only=name in ['picker','save','gates'] and not render['commits'] and not render['refreshes_crossed']
                    assert sprite_only or (render['commits']==1 and render['refreshes_crossed']==1),(name,region,'Ordinary update missed its next refresh',render)
                row['one_frame_updates_checked']=len(ordinary)
                if name=='main-menu':assert row['menu_patches']==len(steps)-1,(region,'Missing menu selection patches')
                # Fast updates need no queued event; cold preparation still records queued input when it occurs.
                if name=='scroll':
                    palette=(assets/'palette.bin').read_bytes()
                    assert np.array_equal(pixels(prefix.with_suffix('.vram').read_bytes(),palette),pixels((native/'scroll-runtime.vram').read_bytes(),palette)),(region,'Scrolled VDP map differs from a fresh render')
                if name=='mouse':
                    with zipfile.ZipFile(ROOT/'DOS/STUNTS11.zip') as archive:expected=bytearray(archive.read('DEFAULT.RPL')[26:1828])
                    expected[900]=4
                    assert prefix.with_suffix('.track').read_bytes()==expected,(region,'Dialog click painted through onto the map')
                if name=='gates':
                    with zipfile.ZipFile(ROOT/'DOS/STUNTS11.zip') as archive:expected=bytearray(archive.read('DEFAULT.RPL')[26:1828])
                    expected[(29-11)*30+12]=1
                    assert prefix.with_suffix('.track').read_bytes()==expected,(region,'Rejected placement changed track data')
                if name=='help-reopen':
                    palette=(assets/'palette.bin').read_bytes();reference=pixels((native/'page-00-dialog-09.vram').read_bytes(),palette)
                    previous=None;opened=closed=0
                    for index,render in enumerate(row['renders'],1):
                        actual=pixels(Path(str(prefix)+f'-render-{index:03d}.vram').read_bytes(),palette)
                        action=steps[render['input_step']] if render['input_step']<len(steps)else None
                        if action and action[1]==e['dialog']and action[2]==9:
                            assert np.array_equal(actual[56:184,48:272],reference[56:184,48:272]),(region,'Help reopen pixels',opened)
                            saved=previous;opened+=1
                        elif action and action[1]==e['dialog']and action[2]==0 and opened>closed:
                            assert saved is not None and np.array_equal(actual,saved),(region,'Help close background',closed)
                            closed+=1
                        previous=actual
                    assert opened==7 and closed==6,(region,opened,closed)
                    row['exact_help_opens']=opened;row['exact_help_closes']=closed
                row.update(case=name,region=region);report['runtime'].append(row);png(prefix);print(row,flush=True)
            if not args.case or args.case=='race':
                stock=(evidence/(region+'-race-stock.states')).read_bytes();custom=(evidence/(region+'-race-editor.states')).read_bytes()
                assert len(stock)==len(custom)==80*1120,(len(stock),len(custom))
                assert stock==custom,region+' custom route physics differs from original stock initialization'
                assert stock==(evidence/(region+'-race-help.states')).read_bytes(),region+' race after SVP Help differs from stock initialization'
        report['rom_sha256']=hashlib.sha256((game/'stunts-svp-play.bin').read_bytes()).hexdigest()
        if not args.case:
            baseline=ARTIFACTS/'baselines/editor-before-redraw-fix'
            old_symbols=subprocess.check_output([PREFIX+'nm',baseline/'game.elf'],text=True)
            old={p[-1]:int(p[0],16) for line in old_symbols.splitlines() if len(p:=line.split())==3}
            globals_by_address={value:key for key,value in sym.items() if key in ['editor_active','editor_frames','editor_input','menu_input','editor_error','menu_active','editor_custom_active']}
            def previous_address(address):
                if address in [sym[k] for k in ['editor_buffered_events','editor_baked_decodes','editor_baked_misses','editor_baked_hits']]:return 0
                if address in globals_by_address:return old[globals_by_address[address]]
                if sym['editor']<=address<sym['editor']+3704:return old['editor']+address-sym['editor']
                raise AssertionError(f'Unmapped baseline watch address {address:x}')
            report['redraw_comparison']=[]
            for region in ['ntsc','pal']:
                for name in ['cursor','paint','save']:
                    lines=legacy_lines(name,region)
                    header=[previous_address(int(v,16)) for v in lines[0].split()]
                    body=[]
                    for line in lines[1:]:
                        words=line.split();words[1]=f'{previous_address(int(words[1],16)):x}';body.append(' '.join(words))
                    script=out/(region+'-before-'+name+'.steps');script.write_text(' '.join(f'{v:x}' for v in header)+'\n'+'\n'.join(body)+'\n')
                    result=subprocess.run([out/'gx-editor',baseline/'game.bin',region,script,evidence/(region+'-before-'+name),'-','ui','0'],text=True,capture_output=True,timeout=180)
                    if result.returncode:raise RuntimeError('baseline: '+result.stdout+'\n'+result.stderr)
                    before=json.loads(result.stdout);after=next(x for x in report['runtime'] if x['case']==name and x['region']==region)
                    old_max=max(x['ms'] for x in before['blackouts']);new_max=max(x['ms'] for x in after['renders'] if x['step']>2)
                    assert new_max<old_max*0.5,(name,region,'Redraw latency regression',old_max,new_max)
                    if name in ['cursor','paint']:assert new_max<75,(name,region,'Local edit exceeded 75 ms')
                    if name=='save':assert new_max<1000,(region,'Save/name redraw exceeded one second')
                    report['redraw_comparison'].append({'case':name,'region':region,'before_max_blackout_ms':old_max,'after_max_render_ms':new_max,'after_blackout_count':len(after['blackouts']),'before_frames':before['frames'],'after_frames':after['frames']})
            baseline=ARTIFACTS/'baselines/editor-before-scroll-fix'
            old_symbols=subprocess.check_output([PREFIX+'nm',baseline/'game.elf'],text=True)
            old={p[-1]:int(p[0],16) for line in old_symbols.splitlines() if len(p:=line.split())==3}
            report['scroll_refresh_comparison']=[]
            for region in ['ntsc','pal']:
                for name in ['cursor','paint','scroll','refresh','save']:
                    lines=legacy_lines(name,region)
                    header=[previous_address(int(v,16)) for v in lines[0].split()];body=[]
                    for line in lines[1:]:
                        words=line.split();words[1]=f'{previous_address(int(words[1],16)):x}';body.append(' '.join(words))
                    script=out/(region+'-previous-'+name+'.steps');script.write_text(' '.join(f'{v:x}' for v in header)+'\n'+'\n'.join(body)+'\n')
                    result=subprocess.run([out/'gx-editor',baseline/'game.bin',region,script,evidence/(region+'-previous-'+name),'-','ui','1' if name=='refresh' else '0'],text=True,capture_output=True,timeout=180)
                    if result.returncode:raise RuntimeError('previous editor: '+result.stdout+'\n'+result.stderr)
                    before=json.loads(result.stdout);after=next(x for x in report['runtime'] if x['case']==name and x['region']==region)
                    old_max=max(x['ms'] for x in before['renders'] if x['step']>2);new_max=max(x['ms'] for x in after['renders'] if x['step']>2)
                    if name=='scroll':assert new_max<old_max*0.5,(region,'Viewport scrolling did not improve sufficiently',old_max,new_max)
                    report['scroll_refresh_comparison'].append({'case':name,'region':region,'before_max_render_ms':old_max,'after_max_render_ms':new_max,'before_frames':before['frames'],'after_frames':after['frames']})
    (evidence/'validation.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))

if __name__=='__main__':main()
