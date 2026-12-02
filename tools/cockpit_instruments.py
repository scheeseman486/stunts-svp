"""Generate COUN sprite frames from original gauge tables and wheel masks.

Production inputs are the DOS archive, the typed car initializer and authored
layout/calibration. No exported PNG, compiler output or editor workspace is an
input. Images are packed in VDP sprite column order for direct ROM DMA.
"""
import json,struct,subprocess,tempfile,zipfile
from project_paths import ROOT
from inspect_assets import resources

COUN_CALIBRATION = {
    'panel_origin': [51, 163],
    'horizontal_scale': [4, 5],
    'palette': 2,
    'colour': 10,
    'source': 'STDACOUN.PVS',
    'description': 'Original COUN ins2 coordinates, horizontally fitted to authored panel; original wheel AND masks clip prepared needles.',
}

def line(a,b):
    x,y=a;ex,ey=b;dx,dy=abs(ex-x),-abs(ey-y);sx=1 if x<ex else -1;sy=1 if y<ey else -1;err=dx+dy
    while True:
        yield x,y
        if (x,y)==(ex,ey):break
        e=err*2
        if e>=dy:err+=dy;x+=sx
        if e<=dx:err+=dx;y+=sy

def masks():
    with zipfile.ZipFile(ROOT/'DOS/STUNTS11.zip')as z:
        name=next(n for n in z.namelist()if n.upper().endswith('/STDACOUN.PVS')or n.upper()=='STDACOUN.PVS')
        packed=z.read(name)
    with tempfile.TemporaryDirectory(prefix='coun-masks-')as d:
        from pathlib import Path
        a,b=Path(d)/'a',Path(d)/'b';a.write_bytes(packed)
        subprocess.run([ROOT/'third_party/stunpack/src/stunpack','-q',a,b],check=True,stdout=subprocess.DEVNULL)
        shapes=dict(resources(b.read_bytes()))
    result=[set()]
    for key in ['inm1','inm3']:
        data=shapes[key];w,h,_,_,ox,oy=struct.unpack_from('<HHhhhh',data);raw=data[16:];layout=data[14]>>4 if data[15]&240==0 else 0
        blocked=set()
        for y in range(h):
            for x in range(w):
                at=[y*w+x,x*h+y,x*h+y//2+(y&1)*((h+1)//2),w*((h+1)//2)+x*(h//2)+y//2 if y&1 else x*((h+1)//2)+y//2][layout]
                if raw[at]!=255:blocked.add((ox+x,oy+y))
        result.append(blocked)
    return result

def knob_axis(v,anchors):
    anchors=sorted(set(anchors));v=max(anchors[0][0],min(anchors[-1][0],v))
    for (a,x),(b,y)in zip(anchors,anchors[1:]):
        if a<=v<=b:return x+((v-a)*(y-x)+(b-a)//2)//(b-a)
    return anchors[0][1]

def prepare(directory,project,first_slot):
    config=COUN_CALIBRATION
    simd=json.loads((directory/'T0C02/initial.json').read_text())['values']['simd_player']
    num,den=config['horizontal_scale'];ox,oy=config['panel_origin']
    def point(x,y):return (ox+(x*num+den//2)//den,oy+y)
    blocked=[{point(x,y)for x,y in m}for m in masks()]
    images={};rows=[];tables={};maxbytes={};reference={}
    rows.append('typedef struct {const u16 *image;u16 bytes,shape,x,y;} CockpitNeedle;\n')
    for name,prefix in [('speed','spd'),('rpm','rev')]:
        count=simd[prefix+'numpoints'];centre=point(*(simd[prefix+'center'][k]for k in ['px','py']));entries=[];ref=[];maximum=0
        for pose in range(3):
            for i in range(count):
                end=point(*(v&255 for v in simd[prefix+'points'][i*2:i*2+2]))
                pixels=set(line(centre,end))-blocked[pose]
                assert pixels
                x,y=min(p[0]for p in pixels),min(p[1]for p in pixels)
                w=(max(p[0]for p in pixels)-x+8)//8;h=(max(p[1]for p in pixels)-y+8)//8
                assert 1<=w<=4 and 1<=h<=4
                words=[0]*(w*h*16)
                for px,py in pixels:
                    px-=x;py-=y;at=(px//8*h+py//8)*16+py%8*2+px%8//4
                    words[at]|=config['colour']<<((3-px%4)*4)
                key=tuple(words)
                if key not in images:
                    label='cockpit_needle_image_'+str(len(images));images[key]=label
                    rows.append('static const u16 '+label+'[]={'+','.join(map(str,words))+'};\n')
                size=len(words)*2;maximum=max(maximum,size);shape=(w-1)<<10|(h-1)<<8
                entries.append('{'+f'{images[key]},{size},{shape},{x},{y}'+'}')
                ref.append(dict(x=x,y=y,w=w,h=h,pixels=sorted(pixels),image=struct.pack('>'+str(len(words))+'H',*words).hex()))
        rows.append('static const CockpitNeedle cockpit_'+name+'_frames[]={'+','.join(entries)+'};\n')
        rows.append(f'#define COCKPIT_{name.upper()}_COUNT {count}\n')
        tables[name]=count;maxbytes[name]=maximum;reference[name]=ref
    speed=first_slot;rpm=speed+maxbytes['speed']//32;end=rpm+maxbytes['rpm']//32
    assert first_slot>=128 and end<=256,('Cockpit pool exhausted',first_slot,end)
    def physical(i):return 1152+i-128
    for name,slot in [('speed',speed),('rpm',rpm)]:
        rows.append(f'#define COCKPIT_{name.upper()}_TILE {physical(slot)}\n')
    rows.append(f'#define COCKPIT_NEEDLE_PALETTE {0x8000|config["palette"]<<13}\n')
    knob=project['gearKnob'];assert 0<=knob['bank']<4 and len(knob['patterns'])==4
    rows.append(f'#define COCKPIT_KNOB_ATTRIBUTE {0x8000 | knob["bank"]<<13 | 0xff40//32}\n')
    raw=bytes.fromhex(''.join(knob['patterns']));rows.append('static const u16 cockpit_knob[]={'+','.join(map(str,struct.unpack('>64H',raw)))+'};\n')
    # Piecewise tables preserve the original simulation's axis-at-a-time shift
    # progression, including dropped render frames, at the authored endpoints.
    kp=simd['knob_points'];positions=knob['positions'];n=positions['N']
    xs=[(kp[i]['px'],positions[str(i)]['x'])for i in range(1,6)]
    ys=[(kp[i]['py'],positions[str(i)]['y'])for i in range(1,6)]+[(kp[0]['py'],n['y'])]
    # Repeated source coordinates must describe the same authored grid line.
    for anchors in [xs,ys]:assert all(len({b for a,b in anchors if a==v})==1 for v,_ in anchors)
    rows.append('static const u16 cockpit_knob_x[]={'+','.join(str(knob_axis(i,xs))for i in range(64))+'};\n')
    rows.append('static const u16 cockpit_knob_y[]={'+','.join(str(knob_axis(i,ys))for i in range(64))+'};\n')
    for key in ['N','R']:rows.append(f'#define COCKPIT_KNOB_{key} {positions[key]["x"]<<8|positions[key]["y"]}\n')
    reference.update(config=config,speed_tile=physical(speed),rpm_tile=physical(rpm),knob=knob,knob_x=[knob_axis(i,xs)for i in range(64)],knob_y=[knob_axis(i,ys)for i in range(64)])
    (directory/'cockpit-instruments-reference.json').write_text(json.dumps(reference)+'\n')
    # Keep gauge art in a spare SVP-safe ROM bank, leaving CPU code headroom.
    source=''.join(rows).replace('[]={','[] __attribute__((section(".rom_extra_mid")))={')
    return source,dict(states=tables,unique_images=len(images),image_bytes=sum(len(k)*2 for k in images),max_dma_bytes=sum(maxbytes.values()),vram_bytes=(end-first_slot)*32,first_slot=first_slot,end_slot=end,knob_bytes=128)
