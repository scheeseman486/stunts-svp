#include "genesis.h"
#include "engine/scene.h"
#include "svp_geometry.h"
#ifdef LIVE_SIMULATION
#include "simulation/simulation.h"
#endif
void main(void) {
    u16 frame, detail;
    RenderStats stats;
    RESULT = 0;
    svp_wait(0xb007);
    video_init();
    video_pipeline_start();
    for (detail = 0; detail < 2; detail++) {
#ifdef LIVE_SIMULATION
        simulation_initialize();
#endif
        for (frame = 0; frame < 12; frame++) {
            u16 seq = 1 + frame + detail * 12, bank = seq & 1, base = bank ? 0x5000 : 0;
            META[0] = frame;
            META[1] = detail;
            META[2] = base;
            META[3] = seq;
#ifdef LIVE_SIMULATION
            while (simulation_frame() < scene_frame(frame)) {
                MARK(30);
                simulation_step();
                MARK(31);
            }
#endif
            MARK(10);
            scene_render(scene_frame(frame), detail, svp_submit, 0, &stats);
            META[4] = stats.input_faces;
            META[5] = stats.polygons;
            META[6] = stats.spans;
            META[7] = stats.overflow;
            META[13] = stats.commands;
            META[14] = stats.horizon;
            META[8] = stats.point_pixels >> 16;
            META[9] = stats.point_pixels;
            if (stats.overflow || svp_error) {
                RESULT = 0x4641494c;
                MARK(255);
                for (;;) {
                }
            }
            META[13] = svp_frame_finish(seq, base, stats.commands, stats.horizon);
            MARK(11);
            XST = seq;
            svp_wait(seq);
            MARK(12);
            video_queue(stats.background);
        }
    }
    video_drain();
    L(0xff0004) = video_refreshes;
    L(0xff0008) = video_ticks;
    RESULT = 0x53565021;
    MARK(99);
    for (;;) {
    }
}
