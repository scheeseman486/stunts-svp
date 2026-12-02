/* Included after the H40 race adapter's render/publish helpers. */
#include "editor_track.h"
extern u16 menu_opponent_index;
u16 h40_replaying;
volatile u16 replay_freeze;
volatile H40UiDebug h40_ui_debug;

enum { REPLAY_PRACTICE_CACHE_INTERVAL = 8 };
typedef struct {
    ReplayPracticeSnapshot snapshots[2];
    u16 current, pending;
} ReplayPracticeCache;

static void replay_practice_cache_reset(ReplayPracticeCache *cache, u16 intro) {
    cache->current = cache->pending = 0;
    /* Playback sampling begins after the intro restores this same snapshot. */
    replay_practice_snapshot_capture(&cache->snapshots[0]);
    if (intro) race_intro_begin();
}

static void replay_play_intro_end(const ReplayPracticeSnapshot *base) {
    replay_practice_snapshot_restore(base);
    h40_race_intro_on = 0;
}

static void replay_practice_cache_update(ReplayPracticeCache *cache, u16 displayed) {
    if (cache->pending && replay_practice_snapshot_tick(&cache->snapshots[cache->current ^ 1]) <= displayed) {
        cache->current ^= 1;
        cache->pending = 0;
    }
}

/* Use the gameplay producer/consumer path. Scene preparation and geometry
   read their immutable frame while replay feeds the original tick inputs. */
typedef struct {
    ReplayView *view;
    ReplayReader *reader;
    ReplayPracticeCache *practice_cache;
    u32 deadline;
    u16 phase, cursor[4], pressed;
    volatile u16 stop, handoff, camera_action, camera_buttons;
} ReplayPlayback;
static ReplayPlayback *volatile replay_playback;

static u16 replay_apply_camera(ReplayView *view, u16 action, u16 buttons) {
    static const u16 directions[] = {PAD_UP, PAD_RIGHT, PAD_DOWN, PAD_LEFT};
    if (action == REPLAY_CAMERA) {
        if (++view->camera.mode == REPLAY_VIEW_COUNT) view->camera.mode = REPLAY_VIEW_CAR;
        scene_first_person = view->camera.mode == REPLAY_VIEW_CAR;
        return 1;
    }
    if (action == REPLAY_PLUS) buttons = PAD_A;
    if (action == REPLAY_MINUS) buttons = PAD_B;
    if (action >= REPLAY_UP && action <= REPLAY_LEFT) buttons = directions[action - REPLAY_UP];
    return replay_camera_adjust(&view->camera, buttons);
}

static u16 replay_take_camera(ReplayPlayback *play) {
    if (play->camera_action == REPLAY_IDLE) return 0;
    u16 mask;
    __asm__ volatile("move.w %%sr,%0\n move.w #0x2700,%%sr" : "=d"(mask) :: "memory", "cc");
    u16 action = play->camera_action, buttons = play->camera_buttons;
    play->camera_action = REPLAY_IDLE;
    __asm__ volatile("move.w %0,%%sr" :: "d"(mask) : "memory", "cc");
    if (play->stop || (action != REPLAY_CAMERA &&
                      play->view->camera.mode != h40_ui_debug.replay_camera)) return 0;
    return replay_apply_camera(play->view, action, buttons);
}

void replay_handoff_vblank(void) {
    ReplayPlayback *play = replay_playback;
    if (!play) return;
    play->pressed = replay_video_handoff_pad(play->view->input);
    u16 line = W(0xc00008) >> 8;
    if (line >= 224 && line <= 231) replay_video_refresh(play->view);
    CTRL = 0x8a00;
    CTRL = 0x8014;
}

void replay_play_input_irq(void) {
    ReplayPlayback *play = replay_playback;
    if (!play || (CTRL & 8) || (W(0xc00008) >> 8) >= 2) return;
    CTRL = 0x8004;
    ReplayView *view = play->view;
    u16 action = replay_video_handoff_input(view, play->cursor, play->pressed);
    if (replay_freeze == 2) {
        if (view->pending == REPLAY_IDLE) view->pending = action;
        play->handoff = 1;
    } else if (!play->stop && (action == REPLAY_CAMERA || action == REPLAY_ADJUST_CAMERA ||
                               (action >= REPLAY_PLUS && action <= REPLAY_LEFT))) {
        if (play->camera_action == REPLAY_IDLE) {
            play->camera_buttons = view->camera_buttons;
            play->camera_action = action;
        }
    } else if (!play->stop && action != REPLAY_IDLE && action != REPLAY_PLAY) {
        view->pending = action;
        replay_freeze = 1;
        play->stop = 1;
    }
}

static u16 replay_play_step(void) {
    ReplayPlayback *play = replay_playback;
    ReplayView *view = play->view;
    if (h40_race_intro_on || play->stop || view->at == view->total || refresh_count() < play->deadline)
        return 0;
    simulation_input(replay_next_input(play->reader));
    simulation_step();
#ifdef PLAY_AUDIO
    if (!play->stop) submit_car_audio();
#endif
    view->at = simulation_frame();
    ReplayPracticeCache *cache = play->practice_cache;
    /* Keep a snapshot behind the visible frame. A newer capture
       becomes usable only after the renderer publishes through its tick. */
    replay_practice_cache_update(cache, h40_ui_debug.frame_tick);
    if (!cache->pending &&
        view->at - replay_practice_snapshot_tick(&cache->snapshots[cache->current]) >= REPLAY_PRACTICE_CACHE_INTERVAL) {
        replay_practice_snapshot_capture(&cache->snapshots[cache->current ^ 1]);
        cache->pending = 1;
    }
    play->deadline += refresh_rate == 60 || play->phase ? 3 : 2;
    play->phase ^= 1;
    return 1;
}

#ifndef NO_GEOMETRY_OVERLAP
static void replay_geometry_service(void) {
    replay_play_step();
}
#endif

static u16 replay_play_intro(ReplayPlayback *play, const ReplayPracticeSnapshot *base,
                             u16 sequence, u16 *phase) {
    IntroClock clock={refresh_count(),*phase};
    while (!play->stop && h40_race_intro_on) {
        u16 camera_changed = replay_take_camera(play);
        if (!race_intro_advance(&clock) && !camera_changed) {
            __asm__ volatile("stop #0x2000" ::: "memory");
            continue;
        }
        if (h40_race_intro_ready) replay_play_intro_end(base);
#ifdef PLAY_AUDIO
        if (!play->stop) submit_car_audio();
#endif
        sequence = sequence == 4094 ? 1 : sequence + 1;
        publish_still_frame(sequence);
    }
    *phase=clock.phase;
    play->deadline=refresh_count()+3;
    return sequence;
}

static u16 replay_play(ReplayView *view, ReplayReader *reader, u16 sequence, u16 *frozen,
                       ReplayPracticeCache *practice_cache, u16 *intro_phase) {
    u32 refresh = refresh_count();
    ReplayPlayback play = {.view = view, .reader = reader, .practice_cache = practice_cache,
                           .deadline = refresh + 3,
                           .camera_action = REPLAY_IDLE};
    u16 camera_dirty = 0;
    u16 submitted = h40_ui_debug.frame_tick;
    replay_video_read_cursor(play.cursor);
    replay_playback = &play;
#ifndef NO_GEOMETRY_OVERLAP
    void (*saved_service)(void) = svp_geometry_service;
    svp_geometry_service = replay_geometry_service;
#endif
    if (h40_race_intro_on)
        sequence = replay_play_intro(&play, &practice_cache->snapshots[0], sequence, intro_phase);
    while (!play.stop) {
        raster_poll();
        if (play.stop) break;
        /* Take the request between scene jobs. The in-flight raster and DMA
           keep their camera snapshot and the replay reader keeps its tick. */
        if (replay_take_camera(&play)) {
            camera_dirty = 1;
#ifdef PIPELINE_PREPARE
            prepared = 0;
#endif
        }
        if (view->at == view->total && submitted == view->at && !camera_dirty) break;
        if (replay_play_step()) continue;
#ifdef PIPELINE_PREPARE
        if ((view->at != submitted || camera_dirty) && (!prepared || (u16)(view->at - prepared_tick) > 1)) {
            scene_prepare_serviced(view->at, 0, raster_poll);
            prepared_tick = view->at;
            prepared = 1;
        }
        if (prepared && !raster_pending && !play.stop) {
            submitted = prepared_tick;
#else
        if ((view->at != submitted || camera_dirty) && !raster_pending && !play.stop) {
            submitted = view->at;
#endif
            camera_dirty = 0;
            sequence = sequence == 4094 ? 1 : sequence + 1;
            draw(sequence);
        } else if (!raster_pending && !play.stop) {
            __asm__ volatile("stop #0x2000" ::: "memory");
        }
    }
#ifndef NO_GEOMETRY_OVERLAP
    svp_geometry_service = saved_service;
#endif
#ifdef PIPELINE_PREPARE
    prepared = 0;
#endif
    u16 mask;
    __asm__ volatile("move.w %%sr,%0\n move.w #0x2700,%%sr" : "=d"(mask) :: "memory", "cc");
    u16 stopped = play.stop;
    if (!stopped) {
        CTRL = 0x8004;
        replay_playback = 0;
    }
    __asm__ volatile("move.w %0,%%sr" :: "d"(mask) : "memory", "cc");
    if (stopped) {
        /* Finish any in-flight SVP job, but discard its publication. The
           next active scan already owns the cursor, even during this drain. */
        raster_drain();
        while (!play.handoff) {}
        replay_freeze = 0;
        CTRL = 0x8004;
        replay_playback = 0;
        view->camera.mode = h40_ui_debug.replay_camera;
        scene_first_person = view->camera.mode == REPLAY_VIEW_CAR;
#ifdef PLAY_AUDIO
        /* Finish the cursor handoff before waiting on the sound mailbox. */
        audio_mute();
#endif
        *frozen = 1;
        return h40_ui_debug.frame_sequence;
    }
#ifdef PLAY_AUDIO
    audio_mute();
#endif
    h40_ui_debug.replay_active = 2;
    raster_drain();
    video_drain();
    if (submitted != view->at) {
        sequence = sequence == 4094 ? 1 : sequence + 1;
        publish_still_frame(sequence);
    }
    return sequence;
}

static u16 replay_new_scene(u16 sequence, ReplayView *view) {
#ifdef PIPELINE_PREPARE
    prepared = 0;
#endif
    __asm__ volatile("move.w #0x2700,%%sr" ::: "memory","cc");
    /* A new viewer owns no in-flight transport or cursor handoff. */
    replay_playback = 0;
    replay_freeze = 0;
    u32 artwork = view ? replay_video_stage() : 0;
    menu_video_start();
    menu_pipeline_start();
    if (view) {
        h40_ui_debug.replay_active = 2;
        h40_ui_debug.frame_tick = view->at;
        h40_ui_debug.replay_camera = view->camera.mode;
        replay_video_open(view, artwork);
    }
    sequence = sequence >= 4093 ? 1 : (sequence & 1) ? sequence + 2 : sequence + 1;
    publish_still_frame(sequence);
    return sequence;
}

static void replay_seek_displayed(ReplayView *view, ReplayReader *reader, u16 tick,
                                  ReplayPracticeCache *cache) {
    if (view->at == tick) return;
    replay_practice_cache_update(cache, tick);
    replay_practice_snapshot_restore(&cache->snapshots[cache->current]);
    reader->tick = simulation_frame();
    while (reader->tick < tick) {
        simulation_input(replay_next_input(reader));
        simulation_step();
    }
}

static u16 run_replay_view(UiInput *input, u16 sequence, u16 total, u16 origin, u16 *destination,
                           const SaveReplay *saved) {
    ReplayReader reader = {0};
    ReplayView view = {0};
    ReplayPracticeCache practice_cache;
    u16 intro_phase=0;
    u16 input_height = input->height;
    input->height = 232;  /* The shared cursor clip now reaches the artwork at y=213. */
    view.input = input;
    view.total = total;
    view.origin = origin;
    u16 practice = origin == REPLAY_LIVE && replay_practice_active();
    *destination = REPLAY_EXIT;
    if (saved) {
        for (u16 i=0;i<saved->state_count;i++)
            view.bookmarks[i]=saved->state_ticks[saved->state_count-1-i];
    } else {
        replay_bookmark_ticks(view.bookmarks);
        view.at = replay_restore_checkpoint(&reader, 0);
    }
    replay_camera_reset(&view.camera);
    active_replay_camera = &view.camera;
    view.focus = REPLAY_PLAY;
    view.pending = view.pressed_art = REPLAY_IDLE;
    h40_replaying = 1;
    replay_practice_cache_reset(&practice_cache, !view.at && !practice);
    select_camera(PAUSE_HOOD);
    sequence = replay_new_scene(sequence, &view);
    h40_ui_debug.replay_active = 1;
    for (;;) {
        u16 action = view.pending;
        view.pending = REPLAY_IDLE;
        if (action == REPLAY_IDLE) action = replay_video_input(&view);
        u16 render = 0, redraw = 0;
        if (action == REPLAY_EXIT) break;
        if (action == REPLAY_PREVIOUS || action == REPLAY_STOP ||
            action == REPLAY_PLAY || action == REPLAY_NEXT) {
            redraw = REPLAY_TRANSPORT_ROWS;
            view.pressed_art = action;
            view.pressed_until = (u16)refresh_count() + (refresh_rate == 60 ? 11 : 9);
        }
        if (action == REPLAY_MENU) {
            u16 selected = replay_video_menu(&view);
            if (selected != REPLAY_IDLE) {
                *destination = selected;
                break;
            }
        } else if (action == REPLAY_CAMERA || action == REPLAY_ADJUST_CAMERA ||
                   (action >= REPLAY_PLUS && action <= REPLAY_LEFT)) {
            render = replay_apply_camera(&view, action, view.camera_buttons);
            if (action == REPLAY_CAMERA) redraw = REPLAY_CAMERA_ROWS;
        } else if (action == REPLAY_PLAY) {
            if (view.at < view.total) {
#ifdef PLAY_AUDIO
                /* Do the acknowledged reset before the VBlank transport draw.
                   Playback arms its line interrupt immediately after that draw. */
                audio_reset(refresh_count());
                if (h40_race_intro_on) submit_car_audio();
#endif
                view.playing = 1;
                replay_video_draw(&view, redraw);
                u16 frozen = 0;
                sequence = replay_play(&view, &reader, sequence, &frozen, &practice_cache, &intro_phase);
                view.playing = 0;
                if (frozen) continue;
            }
        } else if (action == REPLAY_START || replay_bookmark_slot(action) < REPLAY_CHECKPOINT_SLOTS ||
                   action == REPLAY_PREVIOUS || action == REPLAY_NEXT) {
            u16 slot = replay_bookmark_slot(action);
            if (action == REPLAY_PREVIOUS || action == REPLAY_NEXT) {
                u16 previous = action == REPLAY_PREVIOUS;
                u16 displayed = h40_ui_debug.frame_tick;
                for (u16 i = 0; i < REPLAY_CHECKPOINT_SLOTS && view.bookmarks[i]; ++i) {
                    if (previous ? view.bookmarks[i] < displayed : view.bookmarks[i] > displayed) {
                        slot = i;
                        if (previous) break;
                    }
                }
            }
            u16 target = slot < REPLAY_CHECKPOINT_SLOTS ? view.bookmarks[slot] : 0;
            if (practice && (action == REPLAY_START || action == REPLAY_PREVIOUS) && !target)
                target = view.bookmarks[0];
            if (!target && action != REPLAY_START && action != REPLAY_PREVIOUS) {
                replay_video_draw(&view, redraw);
                continue;
            }
            view.playing = 0;
            if (view.at != target || h40_race_intro_on || !target) {
                ReplayPracticeSnapshot *stored = 0;
                if (saved && target) {
                    stored=&practice_cache.snapshots[practice_cache.current ^ 1];
                    practice_cache.pending=0;
                    if (!replay_read_saved_checkpoint(saved,saved->state_count-1-slot,stored) ||
                        replay_practice_snapshot_tick(stored)!=target) {
                        replay_video_draw(&view,redraw);
                        continue;
                    }
                }
                h40_ui_debug.replay_active = 2;
                if (h40_race_intro_on) replay_play_intro_end(&practice_cache.snapshots[0]);
                if (stored) {
                    replay_practice_snapshot_restore(stored);
                    reader.tick=target;
                } else if (target || practice) {
                    replay_restore_checkpoint(&reader, practice ? 0 : slot);
                } else {
                    replay_reset_physics();
                    reader = (ReplayReader){0};
                }
                view.at = target;
                intro_phase = 0;
                replay_practice_cache_reset(&practice_cache, !target && !practice);
                render = 1;
            }
        }
        if (render) {
            sequence = sequence == 4094 ? 1 : sequence + 1;
            publish_still_frame(sequence);
        }
        if (render || action != REPLAY_IDLE)
            replay_video_draw(&view, redraw);
        h40_ui_debug.replay_active = 1;
    }
    if (h40_race_intro_on) replay_play_intro_end(&practice_cache.snapshots[0]);
    if (*destination == REPLAY_PRACTICE) {
        u16 tick = h40_ui_debug.frame_tick;
        replay_seek_displayed(&view, &reader, tick, &practice_cache);
        replay_record_practice(origin == REPLAY_FROM_OPTIONS);
        h40_ui_debug.practice_tick = tick;
    }
    h40_ui_debug.replay_active = 2;
    h40_replaying = 0;
    input->height = input_height;
    active_replay_camera = 0;
    return sequence;
}

static u16 prepare_practice(u16 sequence, u16 camera) {
    menu_state.result_pending = 0;
    menu_state.result_replay = RESULTS_REPLAY_INACTIVE;
    menu_state.saved_replay = SAVED_REPLAY_INACTIVE;
    select_camera(camera);
    sequence = replay_new_scene(sequence, 0);
#ifdef PLAY_AUDIO
    reset_audio();
#endif
    h40_ui_debug.resumed = simulation_frame();
    h40_ui_debug.replay_active = 0;
    return sequence;
}

static u16 run_replay(PauseInput *menu, u16 *sequence) {
    u16 total = replay_record_count();
    if (!total && !replay_practice_active()) return PAUSE_REPLAY;
    const u16 live_camera = h40_camera;
    ReplaySnapshot live;
    replay_snapshot_capture(&live);
    u16 destination;
    *sequence = run_replay_view(&menu->input, *sequence, total, REPLAY_LIVE, &destination, 0);
    if (destination == REPLAY_PRACTICE) {
        *sequence = prepare_practice(*sequence, live_camera);
        return PAUSE_PRACTICE;
    }
    if (destination == REPLAY_MAIN) {
        h40_ui_debug.replay_active = 0;
        return PAUSE_MAIN;
    }
    replay_snapshot_restore(&live);
    h40_ui_debug.back_tick = simulation_frame();
    select_camera(live_camera);
    *sequence = replay_new_scene(*sequence, 0);
    h40_ui_debug.replay_active = 0;
    return PAUSE_REPLAY;
}

static void replay_prepare_input(UiInput *input) {
    ui_input_reset(input, 256, 224);
    input->x = menu_state.cursor_x < 0 ? 0 :
        menu_state.cursor_x > 255 ? 255 : menu_state.cursor_x;
    input->y = menu_state.cursor_y;
    input->pad = pad_read();
    mouse_init();
}

static u16 view_saved_replay(u16 sequence, u16 *destination) {
    *destination = REPLAY_EXIT;
    MenuState selection = menu_state;
    u16 track = menu_track_index, car = menu_car_index, opponent = menu_opponent_index;
    u16 custom = editor_custom_active, camera = h40_camera;
    SaveReplay saved;
    u16 total = replay_saved_initialize(&saved);
    if (total) {
        menu_scene_reset();
        select_camera(PAUSE_HOOD);
        UiInput input;
        replay_prepare_input(&input);
        input.connected = (menu_state.result_replay_mouse & RESULTS_REPLAY_MOUSE_CONNECTED) != 0;
        input.buttons = menu_state.result_replay_mouse & 15;
        sequence = run_replay_view(&input, sequence, total, REPLAY_FROM_OPTIONS, destination, &saved);
        menu_state.cursor_x = input.x;
        menu_state.cursor_y = input.y;
        menu_state.result_replay_mouse = input.connected ?
            RESULTS_REPLAY_MOUSE_CONNECTED | input.buttons : 0;
    }
    if (*destination == REPLAY_PRACTICE)
        return prepare_practice(sequence, race_default_camera());
    menu_state.player_car = selection.player_car;
    menu_state.player_paint = selection.player_paint;
    menu_state.player_manual = selection.player_manual;
    menu_state.opponent = selection.opponent;
    menu_state.opponent_car = selection.opponent_car;
    menu_state.opponent_paint = selection.opponent_paint;
    menu_state.opponent_manual = selection.opponent_manual;
    menu_track_index = track;
    menu_car_index = car;
    menu_opponent_index = opponent;
    editor_custom_active = custom;
    select_camera(camera);
    h40_ui_debug.replay_active = 0;
    menu_state.saved_replay = *destination == REPLAY_MAIN ? SAVED_REPLAY_INACTIVE :
                              total ? SAVED_REPLAY_RETURN : SAVED_REPLAY_ERROR;
    return sequence;
}

static u16 choose_race(u16 sequence, u16 *practice) {
    *practice = 0;
    for (;;) {
        /* The menu borrows the route arena after finishing the CPU race. */
        editor_invalidate_stock_route();
        menu_choose();
        if (menu_state.saved_replay == SAVED_REPLAY_OPEN) {
            u16 destination;
            sequence = view_saved_replay(sequence, &destination);
            if (destination == REPLAY_PRACTICE) {
                *practice = 1;
                return sequence;
            }
            continue;
        }
        if (menu_state.result_replay != RESULTS_REPLAY_OPEN) return sequence;
        replay_reset_physics();
        menu_scene_reset();
        UiInput input;
        replay_prepare_input(&input);
        input.connected = (menu_state.result_replay_mouse & RESULTS_REPLAY_MOUSE_CONNECTED) != 0;
        input.buttons = menu_state.result_replay_mouse & 15;
        u16 destination;
        sequence = run_replay_view(&input, sequence, replay_record_count(), REPLAY_FROM_EVALUATION,
                                   &destination, 0);
        menu_state.cursor_x = input.x;
        menu_state.cursor_y = input.y;
        if (destination == REPLAY_PRACTICE) {
            *practice = 1;
            return prepare_practice(sequence, race_default_camera());
        }
        h40_ui_debug.replay_active = 0;
        if (destination == REPLAY_MAIN) {
            menu_state.result_pending = 0;
            menu_state.result_replay = RESULTS_REPLAY_INACTIVE;
        } else menu_state.result_replay = RESULTS_REPLAY_RETURN;
    }
}
