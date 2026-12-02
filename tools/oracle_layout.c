#include <stddef.h>
#include <stdio.h>
#include "gamestate.h"
#define FIELD(type, member) printf("\"%s\":%zu,", #member, offsetof(struct type, member))
int main(void) {
    printf("{");
    FIELD(GAMESTATE, game_frame);
    FIELD(GAMESTATE, game_frames_per_sec);
    FIELD(GAMESTATE, game_jumpCount);
    FIELD(GAMESTATE, game_end_event);
    FIELD(GAMESTATE, playerstate);
    FIELD(GAMESTATE, opponentstate);
    FIELD(CARSTATE, car_position);
    FIELD(CARSTATE, car_rotate);
    FIELD(CARSTATE, car_actual_speed);
    FIELD(CARSTATE, car_current_gear);
    FIELD(CARSTATE, car_is_braking);
    FIELD(CARSTATE, car_is_accelerating);
    FIELD(CARSTATE, car_steeringAngle);
    FIELD(CARSTATE, car_sumSurfAllWheels);
    FIELD(CARSTATE, car_surfaceWhl);
    FIELD(CARSTATE, car_collision_latch);
    FIELD(CARSTATE, car_crashBmpFlag);
    printf("\"state_bytes\":%zu,\"car_bytes\":%zu}\n", sizeof(struct GAMESTATE), sizeof(struct CARSTATE));
}
