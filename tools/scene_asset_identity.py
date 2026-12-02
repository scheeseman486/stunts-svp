"""Exact asset identity across compiler reordering, using declared ELF relocations."""
import hashlib
import struct
from pathlib import Path

def elf(path):
    data=Path(path).read_bytes()
    assert data[:6]==b'\x7fELF\x01\x02' and struct.unpack_from('>H',data,18)[0]==4
    offset=struct.unpack_from('>I',data,32)[0]
    size,count,names=struct.unpack_from('>HHH',data,46)
    sections=[struct.unpack_from('>10I',data,offset+i*size)for i in range(count)]
    strings=sections[names];strings=data[strings[4]:strings[4]+strings[5]]
    names=[strings[s[0]:strings.index(0,s[0])].decode()for s in sections]
    symbols=[]
    for section in sections:
        if section[1]!=2:continue
        strings=sections[section[6]];strings=data[strings[4]:strings[4]+strings[5]]
        for offset in range(section[4],section[4]+section[5],section[9]):
            name,value,size,info,other,index=struct.unpack_from('>IIIBBH',data,offset)
            symbols.append(dict(name=strings[name:strings.index(0,name)].decode(),value=value,size=size,type=info&15,section=index))
    return data,sections,names,symbols

def assets(path):
    data,sections,names,symbols=elf(path)
    index=names.index('.assets');result={}
    for symbol in symbols:
        if symbol['section']!=index or symbol['type']!=1 or not symbol['size']:continue
        name=symbol['name'];assert name not in result,name
        result[name]=(symbol['value'],symbol['size'])
    return result

def identity(reference,current,current_rom=None):
    reference,current=Path(reference),Path(current)
    before=(reference/'stunts-svp-play.bin').read_bytes()
    after=(current/'stunts-svp-play.bin').read_bytes()if current_rom is None else current_rom
    # All fixed SSP code/tables and lower read-only banks remain byte exact.
    assert before[0x200:0xa0000]==after[0x200:0xa0000],'Fixed SVP/lower-bank data changed'
    old,new=assets(reference/'live.elf'),assets(current/'live.elf')
    fence=None
    if old.keys()!=new.keys():
        from perimeter_fence import asset_delta
        fence=asset_delta(current,old,new,before,after)
    else:
        assert old.keys()==new.keys(),'Asset inventory changed'
    trimmed=[]
    for name in old:
        if old[name][1]==new[name][1]:continue
        if fence and name in ('track_meshes','track_radii','track_lod_cost'):continue
        assert name in ('menu_patches_DESERT','background_patches'),('Asset size changed',name)
        from background_row_policy import source_proof, compact_patch_identity
        source_proof()
        a,n=old[name];b,m=new[name]
        compact_patch_identity(before[a:a+n],after[b:b+m])
        trimmed.append(name)
    for inventory in [old,new]:
        ordered=sorted(inventory.values())
        assert all(a+n<=b for(a,n),(b,m)in zip(ordered,ordered[1:])),'Overlapping asset objects'
    pointers=set()
    for path in reference.glob('*.o'):
        data,sections,names,symbols=elf(path)
        if '.assets'not in names:continue
        index=names.index('.assets')
        owners=[s for s in symbols if s['section']==index and s['type']==1 and s['size']]
        for section in sections:
            if section[1]!=4 or section[7]!=index:continue
            for offset in range(section[4],section[4]+section[5],section[9]):
                location,info,addend=struct.unpack_from('>IIi',data,offset)
                assert info&255==1,'Unexpected asset relocation type'
                owner=[s for s in owners if s['value']<=location and location+4<=s['value']+s['size']]
                assert len(owner)==1
                s=owner[0];assert s['name']in old
                pointers.add((s['name'],location-s['value']))
    masked_old=bytearray(before[0xa0000:0x100000]);masked_new=bytearray(after[0xa0000:0x100000]);digest=hashlib.sha256()
    for name in sorted(old):
        a,n=old[name];b,m=new[name]
        x=bytearray(before[a:a+n]);y=bytearray(after[b:b+m])
        if fence and name in ('track_meshes','track_radii','track_lod_cost'):
            y=y[:n]
            if name=='track_lod_cost':
                for offset,value in fence['lod_restore'].items():y[offset:offset+2]=value
        if name in trimmed:
            # Reconstruct precisely the former stored representation. The
            # initialization map is still checked as an ordinary exact asset.
            y=bytearray(b''.join(bytes(x[:1152])+y[i*640:(i+1)*640]for i in range(52)))
        canonical=[]
        for owner,offset in sorted(pointers):
            if owner!=name:continue
            value=struct.unpack_from('>I',x,offset)[0]
            target=[(key,value-address)for key,(address,size)in old.items()if address<=value<address+size]
            assert len(target)==1,(name,offset,hex(value))
            key,delta=target[0]
            assert struct.unpack_from('>I',y,offset)[0]==new[key][0]+delta,('Asset pointer changed',name,offset,key)
            canonical.append(f'{offset}:{key}+{delta}')
            x[offset:offset+4]=y[offset:offset+4]=bytes(4)
        assert x==y,('Asset values changed',name)
        digest.update(name.encode()+b'\0'+bytes(x)+'\n'.join(canonical).encode()+b'\0')
        masked_old[a-0xa0000:a-0xa0000+n]=bytes(n)
        masked_new[b-0xa0000:b-0xa0000+m]=bytes(m)
    if fence:
        for name in fence['extras']:
            address,size=new[name];masked_new[address-0xa0000:address-0xa0000+size]=bytes(size)
    assert not any(masked_old) and not any(masked_new),'Unaccounted asset-bank bytes'
    return dict(passed=True,objects=len(old),declared_pointer_relocations=len(pointers),asset_bytes=sum(n for a,n in old.values()),
        semantic_sha256=digest.hexdigest(),fixed_svp_and_lower_banks_byte_identical=True, reconstructed_background_patches=trimmed,
        perimeter_fence_assets=sorted(fence['extras'])if fence else [],
        raw_asset_bank_byte_identical=before[0xa0000:0x100000]==after[0xa0000:0x100000])

def qualify(reference,current):
    result=identity(reference,current)
    self_check=identity(reference,reference);assert self_check['raw_asset_bank_byte_identical']
    inventory=assets(Path(current)/'live.elf')
    data=(Path(current)/'stunts-svp-play.bin').read_bytes()
    # A scalar change and a wrong-but-valid relocated pointer must both fail.
    scalar='original_wheel_sine' if 'original_wheel_sine' in inventory else 'menu_rig_0'
    for name,kind in [(scalar,'scalar'),('menu_rigs','pointer')]:
        address,size=inventory[name];broken=bytearray(data)
        broken[address+(1 if kind=='scalar'else 3)]^=1
        try:identity(reference,current,broken)
        except AssertionError:pass
        else:raise AssertionError('Asset negative control escaped: '+kind)
    result['negative_controls_rejected']=['scalar','pointer']
    return result
