"""Lossless palette-aware editor pattern sharing, with exact indexed proofs."""
import numpy as np

ROAD_COLORS=((8,15),(6,15),(15,7))

def flip(pattern,flags):
    pixels=np.frombuffer(pattern,np.uint8).reshape(8,8)
    if flags&0x0800:pixels=pixels[:,::-1]
    if flags&0x1000:pixels=pixels[::-1,:]
    return pixels.tobytes()

def canonical(pattern):
    # Flips are self-inverse. The same flags recover the requested orientation
    # from its stored canonical orientation. Prefer no flip for symmetric art.
    return min((flip(pattern,flags),flags) for flags in (0,0x0800,0x1000,0x1800))

def optimize(original,foreground,types):
    old={p:i for i,p in enumerate(original)};candidates={}
    def decode(q,bank):
        a=np.frombuffer(q,np.uint8);x,y=ROAD_COLORS[bank]
        return np.where(a==11,x,np.where(a==13,y,a)).astype(np.uint8).tobytes()
    def add(q):
        if q in candidates:return
        covers={}
        for bank in range(3):
            target=old.get(decode(q,bank))
            if target is not None:covers.setdefault(target,bank)
        if len(covers)>1:candidates[q]=covers
    for raw in original:
        a=np.frombuffer(raw,np.uint8)
        for x,y in ROAD_COLORS:
            for mask in (1,2,3):
                q=np.where((a==x)&bool(mask&1),11,np.where((a==y)&bool(mask&2),13,a)).astype(np.uint8)
                add(q.tobytes())
    # Paired art also identifies edge pixels whose source colours merge in one
    # material. A colour-permutation-only canonicalizer would miss these.
    families={}
    for i,t in enumerate(types[:186]):
        if i and t['paint']<3:families.setdefault((t['high'],t['yaw'],t['multi']),{}).setdefault(t['paint'],i)
    family_count=0
    for ids in families.values():
        if set(ids)!={0,1,2}:continue
        a,b,c=[foreground[ids[i]] for i in range(3)]
        if a.shape!=b.shape or a.shape!=c.shape:continue
        same=(a==b)&(a==c);surface=(a==8)&(b==6)&(c==15);edge=(a==15)&(b==15)&(c==7)
        if not np.all(same|surface|edge):continue
        q=np.where(surface,11,np.where(edge,13,a)).astype(np.uint8);family_count+=1
        for y in range(0,q.shape[0],8):
            for x in range(0,q.shape[1],8):add(q[y:y+8,x:x+8].tobytes())
    remaining=set(range(1,len(original)));assigned={0:(bytes(64),0)};chosen=[]
    items=sorted(candidates.items())
    while items:
        q,covers=max(items,key=lambda item:len(remaining.intersection(item[1])))
        targets=remaining.intersection(covers)
        if len(targets)<2:break
        chosen.append(q)
        for i in targets:assigned[i]=(q,covers[i])
        remaining-=targets;items=[item for item in items if len(remaining.intersection(item[1]))>1]
    for i in remaining:assigned[i]=(original[i],0)
    palette_patterns=set(q for q,bank in assigned.values())
    orientations={q:canonical(q) for q in palette_patterns}
    patterns=[bytes(64)]+sorted({q for q,flags in orientations.values()}-{bytes(64)})
    indices={p:i for i,p in enumerate(patterns)};lookup={}
    for raw,i in old.items():
        q,bank=assigned[i];stored,flags=orientations[q]
        assert decode(flip(stored,flags),bank)==raw
        lookup[raw]=indices[stored]|bank<<13|flags
    report={'original_patterns':len(original),'shared_patterns':len(patterns),'patterns_saved':len(original)-len(patterns),
            'bytes_saved':32*(len(original)-len(patterns)),'art_palette_banks':3,'ui_and_cursor_palette_bank':3,
            'patterns_after_palette_sharing':len(palette_patterns),'flip_patterns_saved':len(palette_patterns)-len(patterns),
            'flip_bytes_saved':32*(len(palette_patterns)-len(patterns)),'horizontal_and_vertical_flip_sharing':True,
            'source_patterns_by_flip_flags':{f'{flags:04x}':sum((name&0x1800)==flags for name in lookup.values()) for flags in (0,0x0800,0x1000,0x1800)},
            'variable_palette_entries':{'11':[8,6,15],'13':[15,15,7]},'paired_material_families':family_count,
            'all_original_patterns_reconstructed_exactly':True,'common_art_colours_unchanged':True}
    return patterns,lookup,report
