"""Compile the recovered DOS terrain predicates unchanged in host editor tests."""
import hashlib,re
from prepare_track import SOURCE

def prepare(out):
    paths=[SOURCE/'menu/menu_track_editor_map.c',SOURCE/'menu/menu_track_editor_internal.h',SOURCE/'trkutil.c']
    mapping,internal,util=[p.read_text() for p in paths]
    def definition(text,marker):
        start=text.index(marker);brace=text.index('{',start);depth=1;end=brace+1
        while depth:
            depth+=(text[end]=='{')-(text[end]=='}');end+=1
        return text[start:end]
    macros=[line for text in (internal,util) for line in text.splitlines()
            if re.match(r'#define (TRACK_EDITOR_WATER_|HILLROAD_)',line)]
    names=['TRACK_EDITOR_VALIDATION_OK','TRACK_EDITOR_ERROR_INVALID_WATER_TILE','TRACK_EDITOR_ERROR_INVALID_HILL_TILE','TRACK_EDITOR_ERROR_INVALID_TERRAIN_TILE']
    macros += ['#define '+name+' '+re.search(r'\b'+name+r'\s*=\s*(\d+)',internal)[1] for name in names]
    tables=[definition(util,'static const legacy_u8 '+name)+';' for name in ('hillroad_pieces[','hillroad_shapes[')]
    functions=[definition(util,'legacy_u8 subst_hillroad_track('),definition(mapping,'static legacy_u8 track_editor_water_tile_allowed('),definition(mapping,'static legacy_u8 track_editor_terrain_error(')]
    header='''/* Generated only for tests, from the pinned recovered DOS source. */
typedef u8 legacy_u8;typedef u16 legacy_u16;
static legacy_u8 oracle_tile;
static legacy_u8 track_editor_map_tile(u8 column,u8 row){(void)column;(void)row;return oracle_tile;}
'''
    tail='''
static unsigned original_allowed(unsigned id,unsigned terrain) {
    oracle_tile=id;
    return !id||terrain==0||terrain==6||track_editor_terrain_error(0,0,terrain,id)==TRACK_EDITOR_VALIDATION_OK;
}
'''
    (out/'editor_original_rules.h').write_text(header+'\n'.join(macros+tables+functions)+tail)
    return {str(p.relative_to(SOURCE)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
