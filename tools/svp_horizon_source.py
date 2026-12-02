"""One uncompressed, deduplicated canonical tile dictionary per horizon.

Other ROM words are indices/layout only. Every tilt is independently checked
against the old seven-phase pixel reference; no derived pixels are serialized.
"""
import struct
from background_preshear import tile_number

def words(raw):return list(struct.unpack('>'+str(len(raw)//2)+'H',raw))
def binary(values):return struct.pack('>'+str(len(values))+'H',*values)

def generate(directory):
    import json
    counts=json.loads((directory/'assets.json').read_text())['preshear'];c=counts['common_tiles'];v=counts['mutable_tiles']
    common=(directory/'preshear-common.bin').read_bytes();banks=(directory/'preshear-banks.bin').read_bytes();maps=words((directory/'preshear-maps.bin').read_bytes())
    # Canonical source is the original untilted horizon, with sky/ground only
    # once. Never derive a dictionary from any nonzero phase.
    native=(directory/'patterns.bin').read_bytes();tiles=[]
    for i in range(0,len(native),32):
        t=native[i:i+32]
        if t!=bytes(32) and t not in tiles:tiles.append(t)
    ids={t:i for i,t in enumerate(tiles)}
    assert len(tiles)==json.loads((directory/'assets.json').read_text())['tiles']
    common_ids=[ids[common[i*32:(i+1)*32]]for i in range(c)]
    native_slots={tile_number(i):i for i in range(319)}
    groups=[None]*v
    def original_tile(y,x):
        if y<0:return tiles[0]
        if y>=40:return tiles[1]
        slot=native_slots[maps[y*64+x]]
        return common[slot*32:(slot+1)*32]if slot<81 else banks[3*3808+(slot-81)*32:3*3808+(slot-80)*32]
    for y in range(40):
      for x in range(52):
        slot=native_slots[maps[y*64+x]]
        if slot<81:continue
        assert x&1
        triple=tuple(ids[original_tile(y+d,x)]for d in [-1,0,1]);index=slot-81
        # The signature deduplication may merge different adjacent canonical
        # tiles outside the maximum three-row reach. Select one exact witness.
        if groups[index] is None:groups[index]=triple
        for phase in range(7):
            delta=phase-3;raw=b''.join(tiles[t]for t in triple);start=(8-delta)*4
            assert raw[start:start+32]==banks[phase*3808+index*32:phase*3808+(index+1)*32]
    assert all(g is not None for g in groups)
    recipe=[maps[(16+y)*64+x]for y in range(5)for x in range(52)]
    recipe=[0x8000|native_slots[t]-81 if native_slots[t]>=81 else t for t in recipe]
    header=[0x4854,1,len(tiles),c,v,0,0,0]
    # Offset units are pairs of 16-bit words. This supports explicit bank carry
    # on both pinned SSP implementations without relying on processor C/V.
    offsets=[t*8 for t in common_ids]+[t*8 for g in groups for t in g]
    raw=binary(header)+b''.join(tiles)+binary(offsets+recipe)
    return raw,dict(unique_tiles=len(tiles),pixel_bytes=len(tiles)*32,index_bytes=len(offsets+recipe)*2,header_bytes=16,source_bytes=len(raw),common=c,mutable=v,stored_derived_pixel_bytes=0,stored_phase_banks=0,stored_expanded_origin_maps=0)
