"""Generate an actor-local DOS timestep without changing the 20 Hz race clock.

The pinned recovery stays read-only. Only DOS's existing vehicle-rate reads
are redirected; player steering, particles, cameras and crash/finish clocks
continue to read framespersec. The feature is opt-in for simulation probes
and enabled by the playable builders.
"""
import re
from project_paths import ROOT

CORE = ROOT / 'third_party/restunts-bb11/src/restunts/c'
PHYSICS_READS = {
    'statecar.c': 4,
    'stateply/stateply_motion.c': 1,
    'stateply/stateply_contact.c': 1,
}
FILES = ['opponent/opponent.c', *PHYSICS_READS]
PREFIX = '''#ifdef STUNTS_OPPONENT_HALF_RATE
#include "externs.h"
extern legacy_u16 stunts_opponent_step_active;
/* The global rate remains the race/player rate throughout the call. */
#define STUNTS_VEHICLE_HZ (stunts_opponent_step_active ? GAME_FRAME_RATE_LOW : framespersec)
#else
#define STUNTS_VEHICLE_HZ framespersec
#endif
'''


def overlay(name, text):
    if name in PHYSICS_READS:
        assert len(re.findall(r'\bframespersec\b', text)) == PHYSICS_READS[name], name
        return PREFIX + re.sub(r'\bframespersec\b', 'STUNTS_VEHICLE_HZ', text)
    if name != FILES[0]:
        return text
    start = text.index('void update_opponent_tick(void)\n{')
    end = text.index('\nstatic legacy_s16 player_steering_response', start)
    body = text[start:end]
    assert body.count('framespersec') == 1
    body = body.replace('framespersec', 'STUNTS_VEHICLE_HZ')
    body = body.replace('{\n', '''{
#ifdef STUNTS_OPPONENT_HALF_RATE
    /* game_frame is incremented before this call. Use completed pairs of
       player ticks, including across signed frame wrap and race resets. */
    if ((legacy_u16)state.game_frame & 1U) return;
    stunts_opponent_step_active = 1;
#endif
''', 1)
    # Route, collision and finish processing remain in native order. There
    # are no early exits in this body, so the context always unwinds.
    assert body.count('return;') == 1
    at = body.rindex('\n}')
    body = body[:at] + '''
#ifdef STUNTS_OPPONENT_HALF_RATE
    stunts_opponent_step_active = 0;
#endif
''' + body[at:]
    return PREFIX + '''#ifdef STUNTS_OPPONENT_HALF_RATE
legacy_u16 stunts_opponent_step_active;
#endif
''' + text[:start] + body + text[end:]


def verify_generated():
    for name in FILES:
        original = (CORE / name).read_text()
        generated = ROOT / 'generated/aligned-source/src/restunts/c' / name
        from shared_physics_overlay import overlay as shared_overlay
        from completion_service_overlay import overlay as completion_overlay
        assert generated.read_text() == completion_overlay(name, shared_overlay(name, overlay(name, original))), name
