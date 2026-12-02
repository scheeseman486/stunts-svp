"""Adapt original route-building scratch allocation without a DOS heap."""
import re
from project_paths import ROOT,GENERATED

def prepare(core):
    out=GENERATED/'editor';out.mkdir(parents=True,exist_ok=True)
    def includes(text,folder):
        return re.sub(r'#include "([^"]+)"',lambda m:'#include "'+str((folder/m[1]).resolve())+'"',text)
    text=(core/'track/track_setup.c').read_text()
    text=includes(text,core/'track')
    # Keep names private so diagnostic/original objects can coexist unchanged.
    text=text.replace('track_setup(', 'editor_compile_track(')
    text=text.replace('mmgr_alloc_resbytes(', 'editor_track_allocate(').replace('mmgr_release(', 'editor_track_release(')
    at=text.index('/* Arriving')
    text=text[:at]+'''extern legacy_s8 *editor_track_allocate(const legacy_s8 *,legacy_s32);
extern void editor_track_release(legacy_s8 *);
'''+text[at:]
    # The standard object is excluded by the live linker; retain all helper names.
    (out/'editor_route.c').write_text(text)
    source=(core/'car/carsetup.c').read_text()
    # Function is located after adhesion declarations in current recovery.
    a=source.index('static legacy_s16 opponent_route_is_terminal');b=source.index('void load_opponent_data(void)',a)
    terminal=source[a:b]
    a=b;b=source.index('#ifdef RESTUNTS_HEADLESS',a)
    route=source[a:b]
    route=route.replace('void load_opponent_data(void)','legacy_s16 editor_compile_opponent(const legacy_u8 *speed_data)')
    a=route.index('\tlegacy_u8 far *speed_data;');b=route.index('\tlegacy_u32 best_distance',a)
    route=route[:a]+route[b:]
    route=route.replace('\tfor (;;) {','\tlegacy_u32 iterations=0;\n\tfor (;;) {\n\t\tif(++iterations>65536UL||track_index>=901||path_count>=901||pending_count>=258)return 0;',1)
    route=route.replace('\tmmgr_release(resource);','\treturn best_distance<OPPONENT_ROUTE_DISTANCE_LIMIT;')
    write='''static void opponent_route_write(legacy_u16 i,legacy_u16 v) {
    LEGACY_WRITE_U16_LE((legacy_u8 *)opponent_route_track_indices+(legacy_u32)i*2,v);
}
'''
    header='''#include "externs.h"
#define OPPONENT_ROUTE_PATH_CAPACITY 902U
#define OPPONENT_ROUTE_BRANCH_CAPACITY 258U
#define OPPONENT_ROUTE_DISTANCE_CAPACITY 259U
#define OPPONENT_ROUTE_DISTANCE_LIMIT 999999UL
'''
    (out/'editor_opponent_route.c').write_text(header+write+terminal+route)
    return [out/'editor_route.c',out/'editor_opponent_route.c',core/'extended/extended_track_setup.c',core/'extended/extended_gameinit.c',core/'replinit.c']
