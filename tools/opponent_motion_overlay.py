"""Interpolate presentation from existing original state, never physics bodies."""

def simulation(text):
    needle='static u16 controls;'
    assert text.count(needle)==1
    text=text.replace(needle,'#include "engine/opponent_motion.h"\n'+needle)
    at=text.index('void simulation_opponent_pose(')
    prefix,body=text[:at],text[at:]
    needle='    u16 i;'
    assert body.count(needle)==1
    body=body.replace(needle,needle+'''
    s32 x = state.opponentstate.car_position.lx;
    s32 y = state.opponentstate.car_position.ly;
    s32 z = state.opponentstate.car_position.lz;
    const OpponentMotion previous = {
        state.opponentstate.car_previous_position.lx,
        state.opponentstate.car_previous_position.ly,
        state.opponentstate.car_previous_position.lz,
        /* The clock also advances before driving begins. Until input starts
           physics, previous_position still contains the initialization pose. */
        0, (u16)state.game_frame != 0 && state.game_inputmode != GAME_INPUT_MODE_WAITING
    };
    opponent_motion_position(&previous, (u16)state.game_frame,
        state.opponentstate.car_crashBmpFlag, &x, &y, &z);''')
    for axis in ['x','y','z']:
        body=body.replace('state.opponentstate.car_position.l'+axis,axis)
        # Restore the source reads in the local initializers.
        body=body.replace('s32 '+axis+' = '+axis+';',
                          's32 '+axis+' = state.opponentstate.car_position.l'+axis+';')
    return prefix+body

def reference(text):
    # Independent host oracle: decode current/previous position from the
    # unmodified original state, then use 64-bit midpoint arithmetic.
    needle='    return 0;\n}\n#endif'
    assert text.count(needle)==1
    code='''    /* DOS serialized GAMESTATE.game_inputmode is byte 1013. */
    if (tick && !(tick & 1) && state[1013] != 0) {
        const unsigned char *b = state + 546, *a = b + 12;
        long long x0=read32(a), y0=read32(a+4), z0=read32(a+8);
        long long x1=read32(b), y1=read32(b+4), z1=read32(b+8);
        if (!b[201] && llabs(x1-x0)<=65536 && llabs(y1-y0)<=65536 && llabs(z1-z0)<=65536) {
            s32 x=(x0+x1)>>1, y=(y0+y1)>>1, z=(z0+z1)>>1;
            reference_opponent.x=x>>6; reference_opponent.y=y>>6; reference_opponent.z=z>>6;
            reference_opponent.fraction_x=x&63; reference_opponent.fraction_z=z&63;
        }
    }
'''
    return text.replace(needle,code+needle)
