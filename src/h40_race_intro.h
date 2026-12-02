#ifndef STUNTS_H40_RACE_INTRO_H
#define STUNTS_H40_RACE_INTRO_H
#include "engine/geometry.h"

extern u16 h40_race_intro_on, h40_race_intro_ready;
extern Vec3 race_intro_origin;
void simulation_race_intro_begin(void);
u16 simulation_race_intro_step(void);
u16 simulation_race_intro_angle(void);
#endif
