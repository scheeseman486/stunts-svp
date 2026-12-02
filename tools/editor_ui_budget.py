"""Conservative pinned-pattern bounds for every prepared editor menu family.

Saved names are symbolic: each affected cell/selection context is counted as a
unique pattern. Fixed cells are compared by their exact 4bpp source pixels.
"""
import itertools


def prepared_budget(pages, bases, atlas, ui, glyphs, editor_rows, art_count):
    resident={bytes(64),*ui}
    def pixels(token):
        if token&0x8000:
            name=token&0x7fff
            return bytes(64) if not name else ui[(name&2047)-art_count]
        return atlas[token]
    def tokens(kind,count):
        return {pixels(n) for p in pages[bases[kind]:bases[kind]+count] for n in p[4] if n!=65535}-resident
    def maximum(kind,count):
        return max(len({pixels(n) for n in p[4]}-resident) for p in pages[bases[kind]:bases[kind]+count])
    # These controls can coexist with a maximum 32x32 XOR selection (16 cells).
    background=sum(maximum(k,c) for k,c in [('HSCROLL',22),('VSCROLL',22),('PICKERSELECT',11),('STATUS',191),('BUTTON',6)])+16
    assert background<=64
    # Use the emitted patterns for fixed ink, including the Delete icon.
    # A saved name can generate a unique pattern in every focus context.
    contexts={}
    for ty,band in enumerate(editor_rows,8):
        rows=[i for i in range(8) if ty*8<79+i*12 and ty*8+8>71+i*12]
        for states in itertools.product(range(3),repeat=len(rows)):
            a,*rest=states
            modes=band[a*3+(rest[0] if rest else 0)][:1+len(rows)]
            fixed=set()
            unknown=0
            for mode in modes:
                for tx,token in enumerate(mode,7):
                    if 11<=tx<20 and 2 in states:
                        unknown+=1
                    else:
                        fixed.add(pixels(token))
            contexts[ty,states]=(fixed-resident,unknown)
    families={};worst_states={}
    for kind in ('LOAD','SLOTS'):
        header=tokens(kind,8)|(tokens('LOAD_HINT',2) if kind=='LOAD' else set())
        bound=0;worst=()
        for states in itertools.product(range(3),repeat=8):
            fixed=set(header);unknown=0
            for ty in range(8,21):
                rows=[i for i in range(8) if ty*8<79+i*12 and ty*8+8>71+i*12]
                ready,symbolic=contexts[ty,tuple(states[i] for i in rows)]
                fixed.update(ready);unknown+=symbolic
            total=len(fixed)+unknown
            if total>bound:bound=total;worst=states
        families[kind]=bound;worst_states[kind]=list(worst)
    for kind,count in [('HORIZON',5),('TERRAIN',5),('CHANGED',2),('UNSAVED',2)]:families[kind]=len(tokens(kind,count))
    # All four caret-neighbour contexts for each current character stay pinned.
    glyph_bound=sum(max(len({pixels(n) for context in column for n in context[ch]}-resident) for ch in range(37)) for column in glyphs)
    families['NAME']=len(tokens('NAME',16))+glyph_bound+4 # mutable slot number
    result={'background_dynamic_bound':background,'prepared_family_bounds':families,
            'prepared_family_bound':max(families.values()),'slot_state_combinations_checked':3**8,
            'worst_slot_states':worst_states,'unknown_name_cells_counted_unique':True,
            'name_glyph_context_bound':glyph_bound,'staged_upload_bound':64}
    result['dynamic_slots_required']=result['prepared_family_bound']+background+64
    return result
