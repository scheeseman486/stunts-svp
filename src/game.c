/* Interactive DEFAULT-track prototype. Physics advances at its original rate;
   rendering yields refreshes under load so simulation time can catch up. */
#include "genesis.h"
#include "engine/scene.h"
#include "simulation/simulation.h"
#include "svp_geometry.h"
#include "pad.h"
#include "play_camera.h"
#include "audio.h"
#include "platform_debug.h"
#ifndef FRAME_SEQUENCE_START
#define FRAME_SEQUENCE_START 1
#endif
static u32 refresh_count(void) {
    u16 previous;
    u32 value;
    __asm__ volatile("move.w %%sr,%0\n move.w #0x2700,%%sr" : "=d"(previous)::"memory", "cc");
    value = video_refreshes;
    __asm__ volatile("move.w %0,%%sr" ::"d"(previous) : "memory", "cc");
    return value;
}
static u16 controls(u16 pad, u16 pressed) {
    u16 input = 0;
    if (pad & PAD_A)
        input |= 1;
    if (pad & PAD_B)
        input |= 2;
    if (pad & PAD_LEFT)
        input |= 8;
    if (pad & PAD_RIGHT)
        input |= 4;
#ifdef PLAY_CAMERA
    if (pressed & PAD_UP)
#else
    if (pressed & (PAD_UP | PAD_C))
#endif
        input |= 16;
    if (pressed & PAD_DOWN)
        input |= 32;
    return input;
}
static const Background *raster_background;
static u16 raster_sequence, raster_pending, raster_ready;
static u32 raster_started;
static u32 epoch, steps;
static u16 pad, previous, pressed, refresh_rate;
static u32 next_step_refresh;
static u16 step_rate, step_period, step_remainder, step_phase;
#ifdef PLAY_AUDIO
static void reset_audio(void) {
    AudioCarState sound;
    audio_reset(refresh_count());
    simulation_audio_state(&sound);
    audio_submit(&sound);
}
#endif
#ifdef PLAY_CAMERA
static u16 camera_edge;
#endif
u16 geometry_overlap_ticks;
#ifdef PIPELINE_PREPARE
static u16 prepared, prepared_tick;
#endif
/* Geometry and wheel uploads finish before this snapshot becomes DSP-owned.
   Simulation modifies only main-RAM state while raster reads immutable jobs. */
static void draw(u16 seq) {
    RenderStats stats;
    if (raster_pending || W(0x31f220)) {
        RESULT = 0x4641494c;
        MARK(255);
        for (;;) {
        }
    }
    stack_monitor_check();
#ifdef PIPELINE_PREPARE
    META[0] = prepared ? prepared_tick : simulation_frame();
#else
    META[0] = simulation_frame();
#endif
    META[1] = 0;
    META[2] = (seq & 1) ? 0x5000 : 0;
    META[3] = seq;
    MARK(10);
#ifdef PIPELINE_PREPARE
    if (prepared) {
        scene_finish(svp_submit, 0, &stats);
        prepared = 0;
    } else
#endif
        scene_render(simulation_frame(), 0, svp_submit, 0, &stats);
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
    META[13] = svp_frame_finish(seq, META[2], stats.commands, stats.horizon);
    MARK(11);
    raster_background = stats.background;
    raster_sequence = seq;
    raster_ready = 0;
    raster_pending = 1;
    raster_started = refresh_count();
    XST = seq;
}
static void raster_poll(void) {
    if (!raster_pending)
        return;
    if (refresh_count() - raster_started > 120) {
        RESULT = 0x4641494c;
        MARK(255);
        for (;;) {
        }
    }
    if (!raster_ready && (STATUS & 1)) {
        META[12] = XST;
        if (META[12] != raster_sequence) {
            RESULT = 0x4641494c;
            MARK(255);
            for (;;) {
            }
        }
        raster_ready = 1;
        MARK(12);
    }
    if (raster_ready && video_available()) {
        video_queue(raster_background);
        raster_pending = 0;
    }
}
/* SCENE_CPU_BEGIN */
#ifndef SCENE_CPU_REFERENCE
#ifdef STUNTS_COMPLETION_SERVICE
static u16 completion_budget, completion_busy;
u16 completion_service_calls, completion_service_queues;
/* The recovered simulation calls only at fixed phase/wheel boundaries. One
   invocation makes one nonblocking poll and can publish at most one frozen
   upload. It never samples controls, advances physics or enters H40. */
void stunts_completion_service(void) {
    if (!completion_budget || !raster_pending || completion_busy)
        return;
    /* Only pre-empt a long simulation phase when an upcoming VBlank can
       benefit. This is a foreground observation/queue window, never DMA or
       H40 admission; video_vblank retains all physical admission checks. */
    u16 line = W(0xc00008) >> 8;
    if (line < 192 || line >= 224)
        return;
    completion_budget--;
    completion_busy = 1;
    completion_service_calls++;
    raster_poll();
    if (!raster_pending) completion_service_queues++;
    completion_busy = 0;
}
#endif
#else /* SCENE_CPU_REFERENCE */

#endif /* SCENE_CPU_REFERENCE */
/* SCENE_CPU_END */
static void raster_drain(void) {
    while (raster_pending)
        raster_poll();
}
static void sample_controls(u16 defer_camera) {
    pad = pad_read();
#ifdef PLAY_CAMERA
    if ((pad & ~previous) & PAD_C)
        camera_edge ^= 1;
    if (!defer_camera && camera_edge) {
        camera_edge = 0;
        scene_first_person ^= 1;
#ifdef PIPELINE_PREPARE
        prepared = 0;
#endif
    }
#endif
    pressed |= pad & ~previous;
    previous = pad;
}
static void advance_deadline(void) {
    next_step_refresh += step_period;
    step_phase += step_remainder;
    if (step_phase >= step_rate) {
        step_phase -= step_rate;
        next_step_refresh++;
    }
}
static void initialize_deadline(void) {
    step_rate = simulation_rate();
    step_period = refresh_rate / step_rate;
    step_remainder = refresh_rate % step_rate;
    step_phase = step_rate - 1;
    next_step_refresh = 0;
    advance_deadline();
}
static void advance_simulation(u16 geometry) {
    simulation_input(controls(pad, pressed));
    pressed = 0;
    u16 overlapping = !geometry && raster_pending && W(0x31f220);
    if (geometry)
        MARK(63);
    MARK(30);
/* SCENE_CPU_BEGIN */
#ifndef SCENE_CPU_REFERENCE
#ifdef STUNTS_COMPLETION_SERVICE
    completion_budget = 16;
#endif
    simulation_step();
#ifdef STUNTS_COMPLETION_SERVICE
    completion_budget = 0;
#endif
#else /* SCENE_CPU_REFERENCE */
    simulation_step();
#endif /* SCENE_CPU_REFERENCE */
/* SCENE_CPU_END */
#ifdef PLAY_AUDIO
    AudioCarState sound;
    simulation_audio_state(&sound);
    audio_submit(&sound);
#endif
    if (geometry) {
        geometry_overlap_ticks++;
        MARK(64);
    }
    if (overlapping)
        MARK(46);
    if (overlapping && W(0x31f220))
        MARK(47);
    MARK(31);
    stack_monitor_check();
    steps++;
    advance_deadline();
}
static void geometry_service(void) {
    /* Exact ceil((steps+1)*refresh_rate/step_rate), maintained once per tick.
       The frequent wait hook needs no multiply or long division. */
    if (refresh_count() - epoch < next_step_refresh)
        return;
    sample_controls(1);
    /* Start is handled by main after this frozen submission has completed. */
    if (!(pressed & PAD_START))
        advance_simulation(1);
}
void main(void) {
    u32 rendered = 0;
#ifdef PIPELINE_PREPARE
    u32 prepared_steps = 0;
#endif
    u16 seq = FRAME_SEQUENCE_START;
    refresh_rate = (*(volatile u8 *)0xa10001 & 0x40) ? 50 : 60;
    RESULT = 0;
    stack_monitor_init();
    svp_wait(0xb007);
    video_init();
    pad_init();
#ifdef PLAY_AUDIO
    audio_init(refresh_rate);
#endif
    simulation_initialize();
    video_pipeline_start();
    epoch = refresh_count();
    initialize_deadline();
#ifdef PLAY_AUDIO
    reset_audio();
#endif
#ifndef NO_GEOMETRY_OVERLAP
    svp_geometry_service = geometry_service;
#endif
    draw(seq);
    RESULT = 0x504c4159;
    for (;;) {
        sample_controls(0);
        if (pressed & PAD_START) {
            raster_drain();
            video_drain();
            simulation_initialize();
            epoch = refresh_count();
            steps = rendered = 0;
            initialize_deadline();
#ifdef PLAY_AUDIO
            reset_audio();
#endif
#ifdef PIPELINE_PREPARE
            prepared = 0;
#endif
            pressed = 0;
        }
        raster_poll();
        /* The maintained deadline is exactly ceil((steps+1)*refresh_rate /
           step_rate). Reuse it here as in the geometry wait hook, avoiding
           long multiplication/division on every render-pipeline poll. */
        if (refresh_count() - epoch >= next_step_refresh) {
            advance_simulation(0);
            continue;
        }
#ifdef PIPELINE_PREPARE
        if (steps != rendered && (!prepared || (u16)(simulation_frame() - prepared_tick) > 1)) {
            /* Geometry has already consumed all posed vertices. Raster reads
               its frozen screen-space jobs, so only CPU scene work runs here. */
            MARK(55);
            scene_prepare_serviced(simulation_frame(), 0, raster_poll);
            prepared_tick = simulation_frame();
            prepared_steps = steps;
            prepared = 1;
            MARK(56);
        }
        if (prepared && !raster_pending) {
#else
        if (steps != rendered && !raster_pending) {
#endif
            seq = seq == 4094 ? 1 : seq + 1;
            draw(seq);
#ifdef PIPELINE_PREPARE
            rendered = prepared_steps;
#else
            rendered = steps;
#endif
        } else if (!raster_pending)
            __asm__ volatile("stop #0x2000" ::: "memory");
    }
}
