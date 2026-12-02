/* Sample the recovered DOS intro at its original high-detail tick rate.
   This headless extractor links the same opponent simulation as repldump. */
#include <stdio.h>
#include "intro_render.c"
#undef printf

void init_main(legacy_s16, legacy_s8 **);
legacy_u16 slow_video_mgmt, slow_video_mgmt_copy;
legacy_s16 intro_elapsed_ticks;
struct RECTANGLE frame_layer_rects[15], intro_redraw_cliprect;

/* Display setup has no bearing on the camera, route or star coordinates. */
void set_projection(legacy_s16 fx, legacy_s16 fy, legacy_s16 w, legacy_s16 h)
{
    (void)fx; (void)fy; (void)w; (void)h;
}
legacy_u32 timer_get_delta(void) { return 0; }
void update_opponent(void) { update_opponent_tick(); }

legacy_s16 stuntsmain(legacy_s16 argc, legacy_s8 **argv)
{
    struct INTRO_SESSION intro = {0};
    init_main(argc, argv);
    init_row_tables();
    init_trackdata();
    reset_race_loop_state();
    init_kevinrandom("kevin");
    intro_create_stars(intro.stars);
    for (unsigned i = 0; i < INTRO_STAR_COUNT; i++)
        printf("star %d %d %d\n", intro.stars[i].x, intro.stars[i].y, intro.stars[i].z);

    intro_prepare_session(&intro);
    for (unsigned i = 0; i < framespersec * INTRO_TOTAL_SECONDS; i++) {
        struct INTRO_VIEW view;
        intro_capture_view(&intro, &view);
        printf("view %d %d %d %d %d %d %d %d %d %d %d\n",
            view.camera.x, view.camera.y, view.camera.z, view.horizontal_angle, view.vertical_angle,
            view.car_position.x, view.car_position.y, view.car_position.z, view.car_rotation,
            view.draw_car, view.primary_logo);
        /* The original advance loop steps once elapsed time exceeds a tick. */
        intro_advance_session(&intro, timer_ticks_per_frame + !i);
    }
    return 0;
}
