#ifndef STUNTS_SIMULATION_H
#define STUNTS_SIMULATION_H
#include "engine/types.h"
#include "engine/wheel_pose.h"
typedef struct {
    s16 x, y, z, yaw, pitch, roll;
    u16 speed;
    u8 gear, crash;
    u16 fraction_x, fraction_z, surface;
    s16 wheel_coords[12];
    WheelPose wheels;
} SimulationPose;
void simulation_initialize(void);
void simulation_step(void);
void simulation_pose(SimulationPose *pose);
u16 simulation_frame(void);
u16 simulation_rate(void);
void simulation_input(u16 controls);
#endif
