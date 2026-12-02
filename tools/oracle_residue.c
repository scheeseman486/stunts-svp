/* Observation wrapper: retain the portable engine's explicit legacy residue. */
#include <stdio.h>
#include <stdlib.h>
#include "gamestate.h"
#include "residue.h"

extern legacy_u16 __real_gamestate_serialize(legacy_u8 *,const struct GAMESTATE *);
extern legacy_s16 __real_resolve_car_collision_speeds(struct CARSTATE *,struct CARSTATE *);
static legacy_u16 collision_calls;

legacy_s16 __wrap_resolve_car_collision_speeds(struct CARSTATE *first,struct CARSTATE *second) {
    collision_calls++;
    return __real_resolve_car_collision_speeds(first,second);
}

static void word(FILE *output,legacy_u16 value) {
    if(fputc(value&255,output)==EOF || fputc(value>>8,output)==EOF) exit(90);
}

legacy_u16 __wrap_gamestate_serialize(legacy_u8 *destination,const struct GAMESTATE *state) {
    static FILE *output;
    legacy_u16 length=__real_gamestate_serialize(destination,state);
    const char *path=getenv("STUNTS_ORACLE_RESIDUE");
    if(path) {
        if(!output) {output=fopen(path,"wb");if(!output)exit(91);}
        word(output,state->game_frame);
        for(unsigned i=0;i<4;i++)word(output,legacy_execution_residue.wheel_plane_angles[i]);
        for(unsigned i=0;i<4;i++)word(output,legacy_execution_residue.wheel_angle_stack_words[i]);
        for(unsigned i=0;i<4;i++)word(output,legacy_execution_residue.grip_stack_words[i]);
        word(output,legacy_execution_residue.penalty_route_word);
        word(output,legacy_render_player_headings_active);
        word(output,legacy_closed_hihat_offset);
        word(output,collision_calls);
        if(fflush(output))exit(92);
    }
    return length;
}
