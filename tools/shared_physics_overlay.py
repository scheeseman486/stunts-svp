"""Exact shared collision/wheel compilation and route traversal overlays.

No mutable world data is cached. Track edits are read by the same query calls.
All models retain the original handler bodies and all route sizes use the same
algorithm/capacities; only dispatch, compilation boundaries and scratch access
change. The pinned recovery remains read-only.
"""
import re

GROUPS = {
    'track/shared_collision.c': ['track/trackobj_road.c', 'track/trackobj_stunts.c', 'track/trackobj.c'],
    'stateply/shared_wheels.c': ['stateply/stateply_motion.c', 'stateply/stateply_contact.c', 'stateply/stateply.c'],
}
REMOVED = {p for group in GROUPS.values() for p in group} | {'extended/extended_race_route.c'}
FILES = ['track/trackobj.c', 'race/race_route.c', 'math/math.c', 'stateply/stateply_motion.c', 'physics/physics_collision.c']


def dispatch(text):
    table = text.split('static const struct TRACK_OBJECT_HANDLER track_object_handlers[] = {', 1)[1].split('};', 1)[0]
    pairs = re.findall(r'\{(PHYSICAL_MODEL_\w+), (\w+)\}', table)
    assert len(pairs) == 39 and len({p[0] for p in pairs}) == 39
    begin = text.index('\n\tfor (legacy_u16 index', text.index('void track_object_model('))
    end = text.index('\n}\n', begin)
    switch = '\n#ifdef STUNTS_COLLISION_FAST\n    switch(sample->physical_model) {\n'
    switch += ''.join(f'    case {model}: {fn}(sample); return;\n' for model, fn in pairs)
    switch += '    default: return;\n    }\n#else\n'
    return text[:begin] + switch + text[begin:end] + '\n#endif' + text[end:]


SEARCH = r'''
    /* Same ordered DFS, visited/sentinel rules, fork stack, wrap arithmetic,
       best-distance ties, and intermediate GAMESTATE bound writes. Locals
       avoid repeatedly spilling traversal state through the scratch object. */
    legacy_s16 current=*current_track,distance=0,best=0,best_distance=0;
    legacy_u16 pending=0;
    legacy_u8 sentinel_visited=0;
    for(legacy_u16 i=0;i<(legacy_u16)track_pieces_counter;i++) search->visited[i]=0;
    for(;;) {
        legacy_s16 next=penalty_route_next(current);
        legacy_s16 fresh=0;
        if(!(dual_way_switching_enabled==0 &&
             (distance==PENALTY_ROUTE_FINISH_REACHED || current==PENALTY_ROUTE_SENTINEL))) {
            if(next==PENALTY_ROUTE_SENTINEL) {
                if(!sentinel_visited) {sentinel_visited=1;fresh=1;}
            } else if(next>=0 && next<track_pieces_counter && !search->visited[next]) {
                search->visited[next]=1;fresh=1;
            }
        }
        if(!fresh) {
            if(!pending) {
                if(dual_way_switching_enabled==0 && best_distance==0 &&
                   match_previous_penalty_route(search,current_track,penalty_count))
                    return PENALTY_DETECTED;
                return finish_penalty_route(current_track,penalty_count,best,best_distance,
                                            search->column,search->row);
            }
            --pending;current=search->pending_track[pending];distance=search->pending_distance[pending];
            continue;
        }
        legacy_s16 possible=1;
        /* Classic bounds cover min or wrapped min+1 on each axis. This is
           only a necessary condition; the original exact test still decides
           every candidate. Sentinel/extended ownership keeps its native path. */
        if(!extended_track_active() && next>=0) {
            if((legacy_u8)((legacy_u8)search->row-(legacy_u8)track_route_rows[next])>1 ||
               (legacy_u8)((legacy_u8)search->column-(legacy_u8)track_route_columns[next])>1)
                possible=0;
        }
        if((dual_way_switching_enabled || next!=PENALTY_ROUTE_SENTINEL) && possible) {
            struct PENALTY_ROUTE_BOUNDS bounds;
            penalty_route_bounds(next,&bounds);
            if(penalty_route_contains(search,&bounds)) {
                if(penalty_route_alternate(current)!=PENALTY_ROUTE_SENTINEL) next=current;
                state.game_startcol=LEGACY_S8_FROM_BITS(bounds.minimum_column);
                state.game_startcol2=LEGACY_S8_FROM_BITS(bounds.maximum_column);
                state.game_startrow=LEGACY_S8_FROM_BITS(bounds.minimum_row);
                state.game_startrow2=LEGACY_S8_FROM_BITS(bounds.maximum_row);
                if(distance<=0) {*current_track=next;*penalty_count=distance;return PENALTY_DETECTED;}
                if(!best_distance || best_distance>distance) {best=next;best_distance=distance;}
            }
        }
        legacy_s16 alternate=penalty_route_alternate(current);
        if(alternate!=PENALTY_ROUTE_SENTINEL) {
            search->pending_track[pending]=alternate;search->pending_distance[pending]=distance;++pending;
        }
        if(next==0)distance=PENALTY_ROUTE_FINISH_REACHED;
        else if(distance!=PENALTY_ROUTE_FINISH_REACHED)distance=LEGACY_S16_WRAP_ADD(distance,1);
        current=next;
    }
'''


def route(text):
    start = text.index('static legacy_s16 search_penalty_route(')
    begin = text.index('\n{', start) + 2
    end = text.index('\n}\n', begin)
    text = text[:begin] + '\n#ifdef STUNTS_COLLISION_FAST\n' + SEARCH + '#else\n' + text[begin:end] + '\n#endif' + text[end:]
    return '#ifdef STUNTS_COLLISION_FAST\n#include "../extended/extended_race_route.c"\n#endif\n' + text


def overlay(name, text):
    if name == FILES[0]:
        return dispatch(text)
    if name == FILES[1]:
        return route(text)
    if name == 'physics/physics_collision.c':
        start = text.index('legacy_s16 scale_position_delta(')
        brace = text.index('\n{', start) + 2
        end = text.index('\n}\n', brace)
        fast = r'''
#if defined(STUNTS_COLLISION_FAST) && defined(__m68k__)
    {
    legacy_s32 delta = LEGACY_S32_WRAP_SUB(current,previous);
    if(!delta || !factor || !divisor)return 0;
    if(delta==(legacy_s32)(legacy_s16)delta) {
        if(factor==divisor)return (legacy_s16)delta;
        legacy_s32 product=(legacy_s16)delta;
        __asm__("muls.w %1,%0" : "+d"(product) : "dm"(factor) : "cc");
        legacy_s32 quotient=product;
        legacy_s16 overflow;
        __asm__("moveq #0,%1\n divs.w %2,%0\n bvc.s 1f\n moveq #1,%1\n1:"
                : "+d"(quotient), "=&d"(overflow) : "dm"(divisor) : "cc");
        if(!overflow)return (legacy_s16)quotient;
        return LEGACY_S16_FROM_BITS((legacy_u16)LEGACY_S32_DIV_OR_ZERO(product,(legacy_s32)divisor));
    }
    }
#endif
'''
        return text[:brace] + fast + text[brace:end] + text[end:]
    functions = []
    if name == 'math/math.c':
        functions = ['position_to_word', 'mat_mul_vector', 'mat_mul_vector2', 'mat_multiply']
    elif name == 'stateply/stateply_motion.c':
        functions = ['physics_position_to_vector']
    for function in functions:
        # GCC emits calls to local section symbols inside a defining unit;
        # objcopy weakening the public symbol cannot redirect those calls.
        # Omit the portable definition only in the fast 68000 build so every
        # call resolves to the existing independently-qualified exact helper.
        pattern = r'(?m)^([A-Za-z_][^\n=;{}]*\b' + function + r'\s*\()'
        matches = list(re.finditer(pattern, text))
        assert len(matches) == 1, (name, function, len(matches))
        begin = matches[0].start()
        brace = text.index('{', matches[0].end())
        depth = 1
        end = brace + 1
        while depth:
            depth += (text[end] == '{') - (text[end] == '}')
            end += 1
        text = (text[:begin] + '#if !defined(STUNTS_COLLISION_FAST) || !defined(__m68k__)\n' +
                text[begin:end] + '\n#endif' + text[end:])
    return text



def prepare(core):
    for name, members in GROUPS.items():
        text = '/* Generated compilation boundary; original bodies stay in their own files. */\n'
        text += ''.join('#include "' + p.rsplit('/', 1)[1] + '"\n' for p in members)
        target = core / name
        if not target.exists() or target.read_text() != text:
            target.write_text(text)
