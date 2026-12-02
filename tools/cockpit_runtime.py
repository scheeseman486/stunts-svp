"""Prepare the playable cockpit: invariant RLE16, literal animation, ownership.

No input artwork is modified. The centred-wheel layer import is the same one
used by the workshop. Every slot touched by any pose is kept literal, including
the original dash underneath a translucent wheel patch.
"""
import hashlib,json,struct,subprocess
from project_paths import COCKPIT_RUNTIME_FILES, ROOT, GENERATED

SOURCE=ROOT/'cockpits/layouts/COUN/COUN.cockpit'
LEGACY_SOURCE=SOURCE.with_name('static.cockpit.json')
LAYERS=ROOT/'cockpits/layouts/COUN/steering.layers.json'

def rle(words):
    """Word packets: 1..127 literals, or 0x80|count plus one repeated word."""
    result=[];i=0
    while i<len(words):
        end=i+1
        while end<len(words) and words[end]==words[i] and end-i<127:end+=1
        if end-i>=3:result.extend([0x80|end-i,words[i]]);i=end;continue
        start=i;i=end
        while i<len(words) and i-start<127:
            if i+2<len(words) and words[i]==words[i+1]==words[i+2]:break
            i+=1
        result.append(i-start);result.extend(words[start:i])
    return result

def unrle(data,count):
    result=[];i=0
    while len(result)<count:
        token=data[i];i+=1;n=token&127
        assert n and len(result)+n<=count
        if token&128:result.extend([data[i]]*n);i+=1
        else:result.extend(data[i:i+n]);i+=n
    assert i==len(data)
    return result

def physical(i):return 512+i if i<128 else 1152+i-128
def words(pattern):return list(struct.unpack('>16H',bytes.fromhex(pattern)))
def declaration(name,values):return 'static const u16 '+name+'[]={'+','.join(map(str,values))+'};\n'

def prepare(directory, compact_transition=False):
    directory.mkdir(parents=True,exist_ok=True)
    source=SOURCE if compact_transition else LEGACY_SOURCE
    data=json.loads(subprocess.check_output(['node',ROOT/'tools/cockpit_runtime_assets.cjs',source,LAYERS,"production" if compact_transition else "legacy"],cwd=ROOT,text=True))
    poses=['centre','left','right','centre+gearbox','left+gearbox','right+gearbox'];states=data['states'];count=max(len(states[s]['patterns'])for s in poses)
    mutable={i for i in range(count) if len({states[s]['patterns'][i]if i<len(states[s]['patterns'])else None for s in poses})>1}
    invariant=[i for i in range(count)if i not in mutable]
    order=invariant+sorted(mutable);remap={old:new for new,old in enumerate(order)}
    for state in states.values():
        old=state['patterns']
        state['patterns']=[old[i]if i<len(old) and old[i]is not None else '00'*32 for i in order]
        state['map']=[(v&0xf800)|remap[v&2047]for v in state['map']]
    mutable=set(range(len(invariant),count))
    # A shared centre slot may back many cells. Classify slots, not just the
    # mask rectangles; otherwise later mutation can corrupt an invariant cell.
    static=[];raw=[]
    for i,p in enumerate(states['centre']['patterns']):
        if p is None:continue
        (raw if i in mutable else static).append((physical(i)*32,words(p)))
    rows=['/* Generated from the saved project and editable wheel layers. */\n']
    static_directory=[];compressed=[];static_words=[]
    # Group adjacent immutable slots. Keeping a directory entry for each tile
    # would consume more bytes than compression saves on small patterns.
    groups=[]
    for address,ws in static:
        if groups and groups[-1][0]+len(groups[-1][1])*2==address:groups[-1][1].extend(ws)
        else:groups.append((address,ws[:]))
    for address,ws in groups:
        if compact_transition:
            static_directory.extend([address,len(static_words),len(ws)])
            static_words.extend(ws)
        else:
            packed=rle(ws);assert unrle(packed,len(ws))==ws
            static_directory.extend([address,len(compressed),len(ws)]);compressed+=packed
    rows.append(declaration('cockpit_static_directory',static_directory))
    if not compact_transition:
        rows.append(declaration('cockpit_static_rle',compressed))
    vdp=data['export'];view=data['project']['view']
    names=[]
    for i,v in enumerate(states['centre']['map']):
        x=i%32*8;y=i//32*8
        names.append(0 if view['x']<=x<view['x']+view['w'] and view['y']<=y<view['y']+view['h'] else (v&0xf800)|physical(v&2047))
    if compact_transition:
        from portrait_codec import decode, encode, pack
        atlas = pack(static_words + names)
        transition = encode(atlas)
        assert decode(transition,len(atlas)//2) == atlas
        assert len(atlas) <= 608*32
        rows += [declaration('cockpit_transition_packed',[v for v, in struct.iter_unpack('>H', transition)]),
                 f'#define COCKPIT_TRANSITION_WORDS {len(atlas)//2}\n',
                 f'#define COCKPIT_NAMES_WORD {len(static_words)}\n']
        static_compressed_bytes=len(transition)
        map_compressed_bytes=0  # names share the same stream
    else:
        packed=rle(names);assert unrle(packed,896)==names
        rows.append(declaration('cockpit_names_rle',packed))
        static_compressed_bytes=len(compressed)*2
        map_compressed_bytes=len(packed)*2
    cram=[]
    for run in vdp['cramWrites']:cram.extend([run['startWord'],len(run['words']),*run['words']])
    rows += [declaration('cockpit_cram',cram),declaration('cockpit_dot',words(vdp['steeringDot']['pattern'])),
             declaration('cockpit_dot_xy',[p['x']<<8|p['y']for p in vdp['steeringDot']['positions']])]
    changed_cells=[i for i in range(896)if len({states[s]['map'][i]for s in poses})>1]
    first_row=min(changed_cells)//32;last_row=max(changed_cells)//32+1
    assert first_row>=18,'Animated wheel map overlaps the world band'
    # A dense mutable bank and a dense map strip replace dozens of sparse
    # transfer setups. All three raw destinations are directly readable ROM.
    pose_patterns=[];pose_names=[]
    for n,pose in enumerate(poses):
        patterns=[w for i in sorted(mutable)for w in words(states[pose]['patterns'][i])]
        names=[]
        for y in range(first_row,last_row):
            for half in range(2):
                for x in range(32):
                    v=states[pose]['map'][y*32+x];names.append((v&0xf800)|physical(v&2047))
        rows += [declaration('cockpit_pose_patterns_'+str(n),patterns),declaration('cockpit_pose_names_'+str(n),names)]
        pose_patterns.append('cockpit_pose_patterns_'+str(n));pose_names.append('cockpit_pose_names_'+str(n))
    first=min(mutable);second=min(count,128) if first<128 else count
    first_bytes=(second-first)*32;second_bytes=(count-second)*32
    assert first_bytes+second_bytes+len(names)*2+4*80+128<=4000
    transitions={a+'-'+b:dict(bytes=first_bytes+second_bytes+len(names)*2,runs=2+bool(second_bytes))for a in poses for b in poses if a!=b}
    rows += ['static const u16 *const cockpit_pose_patterns[]={'+','.join(pose_patterns)+'};\n',
             'static const u16 *const cockpit_pose_names[]={'+','.join(pose_names)+'};\n',
             f'#define COCKPIT_STATIC_RUNS {len(groups)}\n',
             f'#define COCKPIT_RAW_ADDRESS {physical(first)*32}\n#define COCKPIT_RAW_BYTES {first_bytes}\n',
             f'#define COCKPIT_RAW_SECOND_BYTES {second_bytes}\n',
             f'#define COCKPIT_POSE_NAMES_ADDRESS {0xc000+first_row*128}\n#define COCKPIT_POSE_NAMES_BYTES {len(names)*2}\n',
             f'#define COCKPIT_VIEW_LEFT {view["x"]}\n#define COCKPIT_VIEW_WIDTH {view["w"]}\n']
    from cockpit_instruments import prepare as instruments
    instrument_source,instrument_manifest=instruments(directory,data['project'],count)
    rows.append(instrument_source)
    timer = vdp['raceTimer']
    rows.append(f'#define COCKPIT_TIMER_X {timer["x"]}\n#define COCKPIT_TIMER_Y {timer["y"]}\n')
    from cockpit_timer import glyphs
    timer_slot=instrument_manifest['end_slot']
    font=glyphs(ROOT)
    assert timer_slot+4<=256,'Timer exceeds cockpit pattern pool'
    # Scene palette is resident and immutable. Choose black and brightest ink.
    palette=data['project']['palettes'][0]
    black=next(i for i in range(1,16) if palette[i]==0)
    ink=max(range(1,16),key=lambda i:sum((palette[i]>>shift)&7 for shift in (0,3,6)))
    # Each output tile contains fragments of up to two six-pixel glyphs.
    # Bake the combinations in ROM so VBlank only copies four selected tiles.
    for tile,name,pairs in [(0,'minutes',[(a,b) for a in range(11) for b in range(10)]),
                            (1,'colon_left',[(b,10) for b in range(10)]),
                            (2,'colon_right',[(10,b) for b in range(6)]),
                            (3,'seconds',[(a,b) for a in range(6) for b in range(10)])]:
        table=[]
        for a,b in pairs:
            glyph_indices=[11]*6
            idx=min(3,(tile*8)//6)
            glyph_indices[idx:idx+2]=[11 if tile==0 and a==10 else a,b]
            code=''
            for y in range(8):
                for x in range(tile*8,tile*8+8):
                    glyph=glyph_indices[x//6]
                    shadow=x and y and font[glyph_indices[(x-1)//6]][y-1]&(128>>((x-1)%6))
                    code+=format(ink if font[glyph][y]&(128>>(x%6)) else black if shadow else 0,'x')
            table.extend(words(code))
        rows.append(declaration('timer_'+name,table).replace('[]={','[] __attribute__((section(".rom_extra_mid")))={'))
    rows.append(f'#define COCKPIT_TIMER_TILE {physical(timer_slot)}\n')
    instrument_manifest['timer_pattern_bytes']=4*32

    (directory/'cockpit_assets.h').write_text(''.join(rows))
    manifest=dict(format='stunts-playable-cockpit-v1',car='COUN',camera='first-person',view=view,counts=data['counts'],
        slots=count,mutable_slots=sorted(mutable),static_slots=[i for i,p in enumerate(states['centre']['patterns'])if p is not None and i not in mutable],
        static_tile_bytes=len(static)*32,static_compressed_bytes=static_compressed_bytes,static_directory_bytes=len(static_directory)*2,
        map_bytes=1792,map_compressed_bytes=map_compressed_bytes,initial_raw_bytes=len(mutable)*32,
        raw_pose_pattern_bytes=len(mutable)*32*len(poses),raw_pose_map_bytes=len(names)*2*len(poses),animated_cells=changed_cells,
        raw_overlay_dot_bytes=32,transitions=transitions,instruments=instrument_manifest,
        source_sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()for p in [source,LAYERS,ROOT/'DOS/STUNTS11.zip',ROOT/'tools/cockpit_runtime_assets.cjs',*(ROOT/name for name in COCKPIT_RUNTIME_FILES)]})
    (directory/'cockpit-runtime.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (directory/'cockpit-runtime-reference.json').write_text(json.dumps(data)+'\n')
    return manifest
