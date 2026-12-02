"""Regenerable native-DOS UI and VDP-ready assets for the standalone ROM."""
import hashlib, json, math, struct
from collections import Counter
from pathlib import Path
import numpy as np
from PIL import Image
from capture_policy import run_capture
from portrait_study import load, convert
from portrait_codec import encode, decode, pack
from export_cockpits import decode as shape
from project_paths import ROOT, GENERATED

OUT = GENERATED / 'portrait-test'
BUDGETS = [0, 1, 2, 4]


def digest(data): return hashlib.sha256(data).hexdigest()


def dos_reference(opponent, view):
    from dos_session import DebugSession
    from oracle_interactive import DEBUGGER, source_drive, symbol

    path = OUT / 'dos' / f'{opponent}-{view}.png'
    if path.exists(): return np.asarray(Image.open(path).convert('RGB')).copy()
    run = ROOT / 'work/portrait-test-dos' / f'{opponent}-{view}'
    run.mkdir(parents=True, exist_ok=True)
    (run / 'captures').mkdir(exist_ok=True)
    drive = source_drive(run)
    with DebugSession(DEBUGGER, run, drive, program='GAME.EXE /ns', cycles=200000, max_seconds=180) as d:
        # The control connection can arrive before or after DEBUGBOX reaches
        # MZ entry. Do not accidentally resume an already-paused executable.
        d.wait_stopped(timeout=60);regs=d.registers()
        exe=(drive/'GAME.EXE').read_bytes()
        ip,cs=struct.unpack_from('<HH',exe,0x14)
        if (regs['EIP'],regs['CS']-regs['ES']-16)!=(ip,cs):
            d.command('RUN');d.wait_stopped(timeout=60);regs=d.registers()
        assert (regs['EIP'],regs['CS']-regs['ES']-16)==(ip,cs),regs
        base = regs['ES'] + 16
        seg, off = symbol('run_menu')
        d.command(f'BP {base+seg:04X}:{off:04X}')
        d.command('GPUU RUNMS 5000'); d.wait_stopped(timeout=60)
        d.command('GPUU KEY ENTER DOWN')
        for _ in range(10):
            d.command('RUN'); d.wait_stopped(timeout=60); regs = d.registers()
            if (regs['CS'], regs['EIP']) == (base+seg, off): break
        else: raise RuntimeError('DOS menu not reached')
        d.command('GPUU KEY ENTER UP'); d.command('BPDEL *')
        ds = regs['DS']
        def write(name, value, size=2, offset=0):
            at = symbol(name)[1] + offset
            d.command(f'SM {ds:04X}:{at:04X} ' + ' '.join(f'{b:02X}' for b in value.to_bytes(size,'little')))
        write('gameconfig', opponent, 1, 6)
        write('g_kevinrandom_seed',int.from_bytes(bytes.fromhex('0123456789ab'),'little'),6)
        if view:
            for ident, value in [('gState_total_finish_time',1449 if view==1 else 0),
                ('gState_144',1600 if view==1 else 1404),('gState_pEndFrame',1449),
                ('gState_oEndFrame',1404),('gState_topSpeed',32256),('gState_jumpCount',2)]: write(ident,value)
        seg, off = symbol('end_hiscore' if view else 'run_opponent_menu')
        d.command(f'SR CS {base+seg:04X} EIP {off:04X}')
        d.command('GPUU RUNMS 1000'); d.wait_stopped(timeout=60)
        previous = set((run/'captures').glob('*.png'))
        run_capture(lambda:d.command('GPUU SHOT'),source='emulator-framebuffer')
        d.command('GPUU RUNMS 100'); d.wait_stopped(timeout=60)
        files = set((run/'captures').glob('*.png')) - previous
        assert len(files)==1
        image = Image.open(files.pop()).convert('RGB').resize((320,200),Image.Resampling.NEAREST)
        path.parent.mkdir(parents=True,exist_ok=True); image.save(path)
    a = np.asarray(image).copy()
    assert a[80,40].mean()>200 if not view else a[150,10].mean()>60
    return a


def tile_bytes(a):
    a = a.ravel(); return ((a[::2]<<4)|a[1::2]).tobytes()


def tile_pool(planes):
    pool, lookup, maps = [bytes(32)], {bytes(32):0}, []
    for pose in planes:
        names = []
        for plane, bank in pose:
            for y in range(0,plane.shape[0],8):
                for x in range(0,plane.shape[1],8):
                    a = plane[y:y+8,x:x+8]
                    data, flip = min((tile_bytes(b),flag) for b,flag in
                        [(a,0),(a[:,::-1],0x800),(a[::-1],0x1000),(a[::-1,::-1],0x1800)])
                    if data not in lookup: lookup[data]=len(pool);pool.append(data)
                    names.append(lookup[data]|flip|(bank<<13))
        maps.append(names)
    assert len(pool)<2048
    return b''.join(pool), maps


def source_indices(raw, patterns, width, height, poses):
    pool = np.frombuffer(raw[:patterns*32],np.uint8).reshape(patterns,32)
    pool = np.stack((pool>>4,pool&15),axis=-1).reshape(patterns,8,8)
    maps = np.frombuffer(raw[patterns*32:],'>u2').reshape(poses,2,height//8,width//8)
    output = np.zeros((poses,height,width),np.uint8)
    for f in range(poses):
        for plane in maps[f]:
            for y in range(height//8):
                for x in range(width//8):
                    n = int(plane[y,x]); a=pool[n&2047]
                    if n&0x800:a=a[:,::-1]
                    if n&0x1000:a=a[::-1]
                    dest=output[f,y*8:y*8+8,x*8:x*8+8]; mask=a!=0
                    dest[mask]=a[mask]+((n>>13)&3)*15
    return output


def make_assets(opponents=range(1,7)):
    OUT.mkdir(parents=True,exist_ok=True)
    capture_key={name:digest((ROOT/name).read_bytes()) for name in
        ['DOS/STUNTS11.zip','third_party/restunts/stunts/game.exe']}
    from oracle_interactive import DEBUGGER
    capture_key['debugger']=digest(DEBUGGER.read_bytes());capture_key['capture_method']=2
    stamp=OUT/'dos-inputs.json'
    if not stamp.exists() or json.loads(stamp.read_text())!=capture_key:
        # Only this tool's generated reference images are invalidated.
        for path in (OUT/'dos').glob('*.png'):path.unlink()
        stamp.write_text(json.dumps(capture_key,indent=2)+'\n')
    collections, vga, fonts, inputs = load()
    all_scenes=[]
    # UI bank 2 includes opaque black/white and the original system colours.
    system = np.rint(vga[[0,1,2,3,4,6,7,8,9,10,11,12,13,14,15]].astype(float)*7/255).astype(np.int16)
    # Share UI colours across scenes so preparing a menu cannot recolour the
    # currently displayed one. Each UI tile uses a single palette bank.
    training=[]
    for opponent in opponents:
        for view in range(3):
            image=dos_reference(opponent,view).copy()
            key=f'OPP{opponent}{"LOSE" if view==1 else "WIN"}.PVS'
            shapes=([shape(collections['SDOSEL.PVS'][f'opp{opponent}'])] if not view else
                [shape(value) for k,value in sorted(collections[key].items()) if k.startswith('op')])
            w=max(a['width'] for a in shapes);h=max(a['height'] for a in shapes)
            x,y=(112,6) if not view else (312-w,(99-shapes[0]['height'])//2)
            image[max(0,y):y+h,x:x+w]=0;training.append(image.reshape(-1,3))
    entries=Image.fromarray(np.concatenate(training).reshape(1,-1,3)).quantize(colors=14).getpalette()[:42]
    extra=np.rint(np.array(entries).reshape(14,3)*7/255).astype(np.int16)
    extra=np.vstack((extra,[[7,7,7]]));palette=np.vstack((np.zeros((1,3),np.int16),system,extra))
    overlay=bytearray(bytes(32));sprite_lookup={bytes(32):0}
    widths,glyphs=fonts['FONTN']
    status_tile=len(overlay)//32
    for label in ['FIXED','IRQ1','IRQ2','IRQ4']:
        a=np.zeros((8,32),np.uint8);xx=0
        for ch in label:
            for gy,bits in enumerate(glyphs[ord(ch)]):
                for gx in range(8):
                    if bits&(128>>gx) and xx+gx<32:a[gy,xx+gx]=15
            xx+=widths[ord(ch)]
        for ex in range(0,32,8):overlay.extend(tile_bytes(a[:,ex:ex+8]))
    for opponent in opponents:
        for view in range(3):
            ident=f'{opponent}-{view}'; directory=OUT/ident;directory.mkdir(exist_ok=True)
            for attempt in range(3):
                try:
                    original=dos_reference(opponent,view);break
                except TimeoutError:
                    if attempt==2:raise
                    print('Retrying private DOS debugger startup',ident,flush=True)
            key=f'OPP{opponent}{"LOSE" if view==1 else "WIN"}.PVS'
            shapes=([shape(collections['SDOSEL.PVS'][f'opp{opponent}'])] if not view else
                [shape(value) for k,value in sorted(collections[key].items()) if k.startswith('op')])
            frames=[vga[s['pixels']] for s in shapes]
            w=max(f.shape[1] for f in frames);h=max(f.shape[0] for f in frames)
            x,y=(112,18) if not view else (312-w,(99-shapes[0]['height'])//2+12)
            # A shared screen-space band origin keeps HINT at a constant 16-line
            # cadence while preserving every unaligned DOS picture position.
            tx,ty=x//8*8,16;tw=(x+w+7)//8*8-tx;th=(y+h+7)//8*8-ty
            native=np.zeros((224,320,3),np.uint8);native[12:212]=original
            widths,glyphs=fonts['FONTN']
            for text,yy in [('SVP H40 - A: palette  Start: selection',2),
                ('Left/Right: driver   B: player wins   C: player loses',214)]:
                xx=6
                for ch in text:
                    for gy,bits in enumerate(glyphs[ord(ch)]):
                        for gx in range(8):
                            if bits&(128>>gx) and xx+gx<320:native[yy+gy,xx+gx]=255
                    xx+=widths[ord(ch)]
            visible=np.zeros((th,tw),bool)
            visible[y-ty:y-ty+h,x-tx:x-tx+w]=True
            if not view:
                crop=original[6:6+h,112:112+w].astype(float)
                photo=frames[0].astype(float)
                visible[y-ty:y-ty+h,x-tx:x-tx+w]&=np.max(np.abs(crop-photo),axis=-1)<=3
            # UI edge pixels inside the portrait tiles become high-priority
            # sprites. Both BG planes then have an uncontested portrait bank.
            rgb=np.rint(native.astype(float)*7/255).astype(np.int16)
            edge=np.zeros((th,tw),np.uint8)
            dist=((rgb[ty:ty+th,tx:tx+tw,None,:]-system)**2).sum(-1)
            edge[~visible]=dist.argmin(-1)[~visible]+1
            base=rgb.copy();base[ty:ty+th,tx:tx+tw]=0
            ui_pool=[bytes(32)];lookup={bytes(32):0};names=[0]*4096
            banks=[np.vstack((np.zeros((1,3),np.int16),col)) for col in (system,extra[:-1])]
            for yy in range(0,224,8):
                for xx in range(0,320,8):
                    cell=base[yy:yy+8,xx:xx+8];choices=[]
                    for bank,col in enumerate(banks):
                        dist=((cell[...,None,:]-col)**2).sum(-1)
                        choices.append((int(dist.min(-1).sum()),bank,dist.argmin(-1).astype(np.uint8)))
                    _,bank,pix=min(choices,key=lambda a:a[0])
                    data,flip=min((tile_bytes(a),flag)for a,flag in
                        [(pix,0),(pix[:,::-1],0x800),(pix[::-1],0x1000),(pix[::-1,::-1],0x1800)])
                    if data not in lookup:lookup[data]=len(ui_pool);ui_pool.append(data)
                    names[2048+yy//8*64+xx//8]=lookup[data]|flip|((bank+2)<<13)
            ui_patterns=b''.join(ui_pool);ui_maps=[names]
            sprites=[]
            for ey in range(0,th,8):
                for ex in range(0,tw,8):
                    block=edge[ey:ey+8,ex:ex+8]
                    if not block.any():continue
                    data=tile_bytes(block)
                    if data not in sprite_lookup:sprite_lookup[data]=len(overlay)//32;overlay.extend(data)
                    sprites.append([ty+ey+128,0,sprite_lookup[data]|0xc000,tx+ex+128])
            status_sprite=len(sprites)
            sprites.append([128,0x0c00,status_tile|0xe000,408])
            sat=[]
            for i,s in enumerate(sprites):s[1]|=i+1 if i+1<len(sprites) else 0;sat+=s
            sat += [0]*(320-len(sat))
            assert len(sprites)<=80,(ident,'sprite count',len(sprites))
            assert len(ui_patterns)+8192+640<=0xa000,(ident,'ui RAM')
            ui_raw=ui_patterns+pack(ui_maps[0])+pack(sat)
            ui_packed=encode(ui_raw);assert decode(ui_packed,len(ui_raw)//2)==ui_raw
            (directory/'ui.raw').write_bytes(ui_raw);(directory/'ui.wzc').write_bytes(ui_packed)
            ui_cram=[]
            for start in (1,16):
                ui_cram.append(0)
                ui_cram += [int(b<<9|g<<5|r<<1) for r,g,b in palette[start:start+15]]
            variants=[]
            initial_palette=None
            for budget in BUDGETS:
                aligned=[]
                for frame in frames:
                    a=np.zeros((th,tw,3),np.uint8)
                    a[y-ty:y-ty+frame.shape[0],x-tx:x-tx+frame.shape[1]]=frame
                    aligned.append(a)
                m,images,_,raw,palettes=convert(aligned,2,16 if budget else 0,budget,initial_palette=initial_palette,contiguous_updates=True)
                if not budget:initial_palette=palettes[0]
                indices=source_indices(raw,m['patterns'],m['width'],m['height'],len(frames))
                pose_planes=[]
                for f,idx in enumerate(indices):
                    window=idx[:th,:tw]
                    pose_planes.append([(np.where((window>p*15)&(window<=(p+1)*15),window-p*15,0).astype(np.uint8),p) for p in range(2)])
                patterns,maps=tile_pool(pose_planes);clip_raw=patterns+pack([n for row in maps for n in row])
                assert len(clip_raw)<=0xf000,(ident,budget,len(clip_raw))
                data=encode(clip_raw);assert decode(data,len(clip_raw)//2)==clip_raw
                tag=f'clip-{budget}';(directory/(tag+'.wzc')).write_bytes(data);(directory/(tag+'.raw')).write_bytes(clip_raw)
                variants.append(dict(budget=budget,words=len(clip_raw)//2,packed_words=len(data)//2,
                    patterns=len(patterns)//32,palettes=palettes,poses=len(frames),tag=tag))
            scene=dict(id=ident,opponent=opponent,view=view,x=x,y=y,w=w,h=h,tx=tx,ty=ty,tw=tw,th=th,
                ui_patterns=len(ui_patterns)//32,overlay_patterns=0,
                overlay_base=0,bank_a=0x8000,bank_b=0xc000,
                status_sprite=status_sprite,
                ui_words=len(ui_raw)//2,ui_packed_words=len(ui_packed)//2,ui_palette=ui_cram,
                sequence=([1] if not view else list(collections[f'OPP{opponent}.PRE']['lose' if view==1 else 'winn'].rstrip(b'\0'))),variants=variants)
            (directory/'scene.json').write_text(json.dumps(scene,indent=2)+'\n');all_scenes.append(scene)
            print('Prepared',ident,'UI',len(ui_patterns),'clip max',max(v['words']*2 for v in variants),flush=True)
    (OUT/'sprites.raw').write_bytes(overlay)
    # Stable IDs let the 68000 cache dictionary tiles while both old and new
    # frames remain pinned. Sprite patterns are immutable in low VRAM.
    ids={};frame_sets=[];ui_frequency=Counter()
    for scene in all_scenes:
        directory=OUT/scene['id'];ui_ids=None
        for tag,count in [('ui',scene['ui_patterns'])]+[(v['tag'],v['patterns'])for v in scene['variants']]:
            raw=(directory/(tag+'.raw')).read_bytes();local=[]
            for at in range(0,count*32,32):
                tile=raw[at:at+32]
                if tile not in ids:ids[tile]=len(ids)
                local.append(ids[tile])
            (directory/(tag+'.ids')).write_bytes(pack(local))
            if tag=='ui':
                ui_ids=set(local);ui_frequency.update(ui_ids-{0})
            else:
                v=next(v for v in scene['variants']if v['tag']==tag)
                assert v['poses']<=8
                masks=[0]*count
                for pose,row in enumerate(np.frombuffer(raw[count*32:],'>u2').reshape(v['poses'],-1)):
                    frame_sets.append(ui_ids|{local[int(n)&2047]for n in row})
                    for name in row:masks[int(name)&2047]|=1<<pose
                (directory/(tag+'.masks')).write_bytes(pack(masks))
    common=set(sorted(ui_frequency,key=lambda i:(-ui_frequency[i],i))[:112])
    by_id={value:key for key,value in ids.items()};ordered=sorted(common)
    (OUT/'common.ids').write_bytes(pack(ordered));(OUT/'common.raw').write_bytes(b''.join(by_id[i]for i in ordered))
    maximum=max(len(a|b)for i,a in enumerate(frame_sets)for b in frame_sets[i:])
    dynamic=max(len((a|b)-common)for i,a in enumerate(frame_sets)for b in frame_sets[i:])
    capacity=1691-len(overlay)//32-len(common)
    assert dynamic<=capacity,('double-frame tile cache',dynamic,capacity)
    assert len(ids)<65535
    catalog=dict(scenes=all_scenes,inputs=inputs,converter_sha256=digest(Path(__file__).read_bytes()),
        sprite_patterns=len(overlay)//32,global_patterns=len(ids),cache_capacity=capacity,common_patterns=len(common),max_pair_patterns=maximum,max_dynamic_pair_patterns=dynamic)
    (OUT/'catalog.json').write_text(json.dumps(catalog,indent=2)+'\n')
    return catalog

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--opponents',type=int,default=6);a=p.parse_args()
    make_assets(range(1,a.opponents+1))
