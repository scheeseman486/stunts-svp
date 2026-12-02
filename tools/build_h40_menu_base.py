#!/usr/bin/env python3
"""Build the real game/editor backing the optional shared H40 frontend.

The ordinary production/reference build is unchanged. Generated sources carry
menu selections into original initializers and select the existing actor rigs.
"""
import argparse,json,sys,subprocess,hashlib,re
from pathlib import Path
from project_paths import COCKPIT_RUNTIME_FILES, ROOT, BUILD, GENERATED, source_tree_sha256
from build_resources import apply
import build_opponent_play as play
import convert_models as converter
from menu_paint import PaintCatalog

RACE_CONFIG=r'''
#include "menu_state.h"
extern void h40_geometry_reset(void);
static void h40_apply_selection(void) {
    h40_geometry_reset();
    if(menu_state.magic!=MENU_STATE_MAGIC)return;
    gameconfig.game_playertransmission=menu_state.player_manual?0:1;
    state.playerstate.car_transmission=gameconfig.game_playertransmission;
    gameconfig.game_playermaterial=menu_state.player_paint;
    gameconfig.game_opponenttype=menu_state.opponent;
    gameconfig.game_opponentmaterial=menu_state.opponent_paint;
    gameconfig.game_opponenttransmission=menu_state.opponent_manual?0:1;
    if(!menu_state.opponent) {
        gameconfig.game_opponentcarid[0]=-1;
        return;
    }
    const void *const *car=menu_initial_by_car[menu_state.opponent_car];
    const void *const *pair=menu_initial_by_pair[menu_track_index*MENU_CAR_COUNT+menu_state.opponent_car];
    const struct GAMEINFO *config=pair[0];
    _memcpy(gameconfig.game_opponentcarid,(void*)config->game_playercarid,4);
    _memcpy(&simd_opponent,(void*)car[1],sizeof(simd_opponent));
    struct CARSTATE *o=&state.opponentstate;
    legacy_s16 route=o->car_route_index;
    legacy_s8 point=o->car_route_point_index;
    /* The DOS AI initializes its own automatic gearbox independently of the
       menu's stored opponent transmission preference. Preserve that policy. */
    init_carstate_from_simd(o,&simd_opponent,1,o->car_previous_position.lx,
        o->car_previous_position.ly,o->car_previous_position.lz,o->car_rotate.x);
    o->car_route_index=route;o->car_route_point_index=point;
}
'''

RESULT_CAPTURE=r'''
static void h40_result_outcome(void) {
    u16 player=menu_state.player_finish,opponent=menu_state.opponent_finish;
    menu_state.result_view=!menu_state.opponent||(!player&&!opponent)?0:
        player&&(!opponent||player<=opponent)?1:2;
    if(menu_state.opponent&&!player&&!opponent&&state.game_pEndFrame==state.game_oEndFrame)menu_state.result_view=3;
    menu_state.result_actions=menu_state.opponent?0:2;
}
u16 h40_result_ready(u16 skip_end_delay) {
    if (!state.game_end_event ||
        (!skip_end_delay && state.game_frame_in_sec < state.game_frames_per_sec))
        return 0;
    menu_state.player_finish=(u16)state.game_total_finish;
    menu_state.opponent_finish=(u16)state.game_opponent_finish_time;
    menu_state.penalty=(u16)state.game_penalty;
    menu_state.top_speed=state.game_topSpeed;
    menu_state.impact_speed=state.game_impactSpeed;
    menu_state.jumps=(u16)state.game_jumpCount;
    menu_state.result_distance=(u32)state.game_travDist;
    menu_state.result_duration=(u16)(state.game_pEndFrame+elapsed_time1);
    h40_result_outcome();
    u16 random=(u16)state.game_frame ^ ((u16)(u8)state.kevinseed[0]<<8) ^ (u8)state.kevinseed[1];
    u16 opening=random%3;random=random*25173u+13849u;
    if(opening==menu_state.result_opening)opening=opening==0?2:opening-1;
    u16 closing=random%3;random=random*25173u+13849u;
    if(closing==menu_state.result_closing)closing=closing==0?2:closing-1;
    u16 middle=menu_state.result_view==2?(random&1)+(state.game_total_finish?2:0):random&3;
    if(middle==menu_state.result_middle)middle^=1;
    menu_state.result_opening=opening;menu_state.result_middle=middle;menu_state.result_closing=closing;
    menu_state.result_pending=1;menu_state.score_checked=0;
    menu_state.score_view=0;menu_state.score_highlight=0;
    return 1;
}
u16 h40_opponent_pending(void) {
    /* DOS race_finish_opponent stops on an actual finish/crash, Escape, or
       25 simulated minutes. Finish snapshots also cover fixture/replay ends. */
    return menu_state.result_pending&&menu_state.opponent&&
        !state.opponentstate.car_crashBmpFlag&&!state.game_oEndFrame&&
        !state.game_opponent_finish_time&&
        (u16)(state.game_frame+elapsed_time1)<1500u*framespersec;
}
static u16 (*h40_completion_service)(u16,void *);
static void *h40_completion_context;
static u16 h40_completion_skip;
static void h40_completion_poll(void) {
    if(h40_completion_service((u16)(state.game_frame+elapsed_time1),h40_completion_context))h40_completion_skip=1;
}
u16 h40_complete_opponent(u16 (*service)(u16,void *),void *context) {
    u16 ticks=0;
    h40_completion_service=service;h40_completion_context=context;h40_completion_skip=0;
    menu_state.background_service=h40_completion_poll;
    simulation_input(0);
    while(h40_opponent_pending()&&!h40_completion_skip) {
        h40_completion_poll();if(h40_completion_skip)break;
        simulation_step();ticks++;
    }
    menu_state.background_service=0;h40_completion_service=0;h40_completion_context=0;
    /* Keep the player's captured statistics at their original end event.
       Only the CPU outcome changes while the stopped player is simulated. */
    menu_state.opponent_finish=(u16)state.game_opponent_finish_time;
    h40_result_outcome();
    if(menu_state.result_view==2)menu_state.result_middle=
        (menu_state.result_middle&1)+(menu_state.player_finish?2:0);
    return ticks|((state.opponentstate.car_crashBmpFlag==1||state.opponentstate.car_crashBmpFlag==2)?H40_OPPONENT_CRASH:0);
}
'''

CPU_PAINT=r'''
#include "menu_state.h"
static u16 h40_paint_colour(u16 token,u16 paint) {
    const u16 *p=(const u16*)(0x5000UL+(u32)token*28+paint*4);
    return p[0]&4?((p[1]>>4)&15)|((p[1]&15)<<4):p[1]&15;
}
static void h40_painted_face(Face *out,const Face *in,u16 paint) {
    *out=*in;
    const u16 *p=(const u16*)(0x5000UL+(u32)in->color*28+paint*4);
    out->flags=(in->flags&~132)|(p[0]&4);
    out->color=h40_paint_colour(in->color,paint);
    if(in->count==12)out->wheel_colors=(h40_paint_colour(in->wheel_colors>>8,paint)<<8)|h40_paint_colour(in->wheel_colors&255,paint);
}
'''

PAUSE_CAMERA_REFRESH = r'''
u16 h40_camera;

static void select_camera(u16 camera) {
    h40_camera = camera;
    scene_first_person = camera != PAUSE_BEHIND;
}

static void publish_still_frame(u16 sequence) {
#ifndef NO_GEOMETRY_OVERLAP
    void (*resume_geometry_service)(void) = svp_geometry_service;
    svp_geometry_service = 0;
#endif
    draw(sequence);
    raster_drain();
    video_drain();
#ifndef NO_GEOMETRY_OVERLAP
    svp_geometry_service = resume_geometry_service;
#endif
}

static u16 refresh_camera(u16 sequence) {
    raster_drain();
    video_drain();
#ifdef PIPELINE_PREPARE
    prepared = 0;
#endif
    if (cockpit_layout_changed()) {
        __asm__ volatile("move.w #0x2700,%%sr" ::: "memory","cc");
        cockpit_reload();
        menu_pipeline_start();
        /* Reload resets the displayed name half; publish bank one first. */
        sequence = sequence >= 4093 ? 1 : (sequence & 1) ? sequence + 2 : sequence + 1;
    } else {
        sequence = sequence == 4094 ? 1 : sequence + 1;
    }
    publish_still_frame(sequence);
    return sequence;
}
'''

PAUSE_GAME_LOOP = r'''
        if (pressed & PAD_START) {
            u32 elapsed = refresh_count() - epoch;
            raster_drain();
            video_drain();
            if (!menu_state.result_pending) {
                PauseInput menu = {0};
                replay_prepare_input(&menu.input);
#ifdef PLAY_AUDIO
                audio_mute();
#endif
                u16 action;
                do {
                    action = h40_pause_menu(&menu);
                    if (action == PAUSE_CAMERA) {
                        select_camera(h40_camera);
                        seq = refresh_camera(seq);
                        rendered = steps;
                    } else if (action == PAUSE_REPLAY) {
                        action = run_replay(&menu, &seq);
                        rendered = steps;
                    }
                } while (action == PAUSE_CAMERA || action == PAUSE_REPLAY);
                previous = pad_read();
                pressed = camera_edge = 0;
                if (action == PAUSE_CONTINUE) {
                    h40_ui_debug.resumed = simulation_frame();
#ifdef PLAY_AUDIO
                    reset_audio();
#endif
                    epoch = refresh_count() - elapsed;
                    continue;
                }
                if (action == PAUSE_PRACTICE || action == PAUSE_RESTART) {
                    if (action == PAUSE_RESTART) {
                        u16 camera = h40_camera;
                        if (replay_practice_active()) {
                            replay_practice_restart();
                            seq = prepare_practice(seq, camera);
                        } else {
                            simulation_initialize();
                            seq = prepare_race(camera);
                        }
                    }
                    steps = rendered = 0;
#ifdef PIPELINE_PREPARE
                    prepared = 0;
#endif
                    epoch = refresh_count();
                    initialize_deadline();
                    previous = pad_read();
                    pressed = camera_edge = 0;
                    continue;
                }
            }
'''

def customize_pause(catalog):
    path = catalog/'menu_game.c'
    text = '#include "h40_replay.h"\nstatic u16 race_start_input;\n' + path.read_text()
    reset = '''static void reset_audio(void) {
    AudioCarState sound;
    audio_reset(refresh_count());
    simulation_audio_state(&sound);
    audio_submit(&sound);
}
'''
    assert text.count(reset) == 1
    text = text.replace(reset, '''static void submit_car_audio(void) {
    AudioCarState sound;
    simulation_audio_state(&sound);
    audio_submit(&sound);
}
static void reset_audio(void) {
    audio_reset(refresh_count());
    submit_car_audio();
}
''')
    # prepare_race owns the audio reset for a new race, including its intro.
    text, count = re.subn(r'(?m)(^ +initialize_deadline\(\);\n)#ifdef PLAY_AUDIO\n +reset_audio\(\);\n#endif\n',
                          r'\1', text)
    assert count == 2
    begin = text.index('    if (!defer_camera && camera_edge)')
    end = text.index('    pressed |= pad & ~previous;', begin)
    text = text[:begin] + '    (void)defer_camera;\n#endif\n' + text[end:]
    text = text.replace('void main(void) {', PAUSE_CAMERA_REFRESH + r'''
#include "h40_race_intro.inc"
#include "h40_replay_game.inc"
#include "h40_sram_format.inc"
static __attribute__((noinline, noreturn)) void game_loop(void) {
''', 1)
    text = text.replace('    stack_monitor_init();\n', '', 1)
    assert text.count('    pad_init();\n') == 1
    text = text.replace('    pad_init();\n', '    pad_init();\n    boot_sram_format();\n')
    text += '\nvoid main(void) {\n    stack_monitor_init();\n    game_loop();\n}\n'
    begin = text.index('#ifdef PLAY_COCKPIT\n        if(cockpit_layout_changed()')
    end = text.index('            menu_choose();', begin)
    text = text[:begin] + r'''
        if (camera_edge && !(pressed & PAD_START)) {
            camera_edge = 0;
            u32 elapsed = refresh_count() - epoch;
            u16 camera = h40_camera == PAUSE_BEHIND ? PAUSE_HOOD :
                h40_camera == PAUSE_HOOD && h40_dashboard_layout(menu_car_index) ? PAUSE_DASHBOARD : PAUSE_BEHIND;
            select_camera(camera);
            if (cockpit_layout_changed()) {
                seq = refresh_camera(seq);
                rendered = steps;
                epoch = refresh_count() - elapsed;
                continue;
            }
#ifdef PIPELINE_PREPARE
            prepared = 0;
#endif
        }
''' + PAUSE_GAME_LOOP + '            seq = choose_race(seq, &practice);\n' + text[end+len('            menu_choose();\n'):]
    text = text.replace('    menu_choose();\n', '    u16 practice;\n    seq = choose_race(seq, &practice);\n', 1)
    text, starts = re.subn(
        r'(?m)^( +)menu_scene_reset\(\);\n\1menu_video_start\(\);\n\1menu_pipeline_start\(\);',
        r'\1seq = prepare_race(race_default_camera());\n\1pressed = camera_edge = 0;\n\1previous = pad_read();',text)
    assert starts == 2
    text = text.replace('    draw(seq);\n    RESULT =', '    RESULT =', 1)
    text = text.replace('            seq = FRAME_SEQUENCE_START;\n            draw(seq);\n', '', 1)
    text,count = re.subn(
        r'(?m)^( +)simulation_initialize\(\);\n\1seq = prepare_race\(race_default_camera\(\)\);',
        r'\1if (!practice) {\n\1    simulation_initialize(); replay_record_begin();\n'
        r'\1    h40_ui_debug.practice_tick = 0;\n\1    seq = prepare_race(race_default_camera());\n\1}',
        text)
    assert count == 2
    text = text.replace('                            simulation_initialize();',
                        '                            simulation_initialize(); replay_record_begin();')
    text = text.replace('if (h40_result_ready(pressed & PAD_START))',
                        'if (!replay_practice_active() && h40_result_ready(pressed & PAD_START))')
    text = text.replace('    simulation_input(controls(pad, pressed));',
                        '    u16 input = controls(pad, pressed) | race_start_input;\n'
                        '    race_start_input = 0;\n'
                        '    replay_record_tick(input);\n    simulation_input(input);')
    begin = text.index('static void advance_simulation(')
    end = text.index('static void geometry_service(', begin)
    block = text[begin:end]
    assert block.count('    MARK(31);') == 1
    text = text[:begin] + block.replace('    MARK(31);', '    replay_record_checkpoint();\n    MARK(31);') + text[end:]
    text = text.replace('u16 horizon_pending(void);',
                        'u16 horizon_pending(void);\nvoid horizon_discard_prepared(void);', 1)
    text = text.replace('    META[1] = 0;',
                        '    META[1] = h40_replaying ? active_replay_camera->mode : 0;', 1)
    text = text.replace('        video_queue(raster_background);',
                        '        if (!replay_freeze) {\n'
                        '            video_queue(raster_background);\n'
                        '        } else {\n'
                        '            horizon_discard_prepared();\n'
                        '        }', 1)
    path.write_text(text)
    path = catalog/'menu_genesis.c'
    text = path.read_text()
    hook = 'static void horizon_prepare_map(void) {'
    assert text.count(hook) == 1
    text = text.replace(hook, '''/* The raster owner calls this only after panorama preparation has
   completed. A dropped frame must release the staging state just as a
   queued frame does, so the next camera can prepare its own panorama. */
void horizon_discard_prepared(void) {
    horizon_state = 0;
}
'''+hook)
    hook = '    upload_state = artwork_phase[pending_artwork] != pending_artwork_phase ? 4 : 1;'
    assert text.count(hook) == 1
    text = text.replace(hook, '    if (!replay_freeze)\n    '+hook)
    text = text.replace('void video_init(void) {',
                        '#include "h40_replay.h"\n#include "replay_art.h"\n#include "cockpit_dma_assets.h"\n#include "pmin_assets.h"\n#include "vett_assets.h"\n#include "ansx_assets.h"\n#include "audi_assets.h"\n#include "fgto_assets.h"\n#include "jagu_assets.h"\n#include "lanc_assets.h"\n#include "lm02_assets.h"\n#include "p962_assets.h"\n#include "pc04_assets.h"\n#include "shared_gearbox.h"\n#include "shared_dashboard.h"\nstatic u16 pause_display_bank;\n\nvoid video_init(void) {')
    text = text.replace('        CTRL = 0x8d38 | (UPLOAD_META[2] ? 1 : 0);',
                        '        pause_display_bank = UPLOAD_META[2] != 0;\n'
                        '        if (h40_replaying) {\n'
                        '            h40_ui_debug.frame_tick = UPLOAD_META[0];\n'
                        '            h40_ui_debug.replay_camera = UPLOAD_META[1];\n'
                        '            h40_ui_debug.frame_sequence = UPLOAD_META[3];\n'
                        '        }\n'
                        '        CTRL = 0x8d38 | pause_display_bank;')
    text = text.replace('    UPLOAD_META[15] = hv;',
                        '    UPLOAD_META[15] = hv;\n'
                        '    if (replay_freeze) {\n'
                        '        upload_state = 0;\n'
                        '        if (replay_freeze == 1 && (hv >> 8) >= 224 && (hv >> 8) <= 246 && (CTRL & 8)) {\n'
                        '            replay_video_freeze_blank();\n'
                        '            replay_freeze = 2;\n'
                        '        }\n'
                        '        goto vblank_done;\n'
                        '    }')
    text = text.replace('vblank_done:', 'vblank_done:\n    replay_handoff_vblank();')
    text = text.replace('            if(cockpit_active){first=2;last=18;logical=2;}',
                        '            if(cockpit_active){first=2;last=18;logical=2;}\n'
                        '            if(cockpit_active==2){first=1;last=18;logical=0;}\n'
                        '            if(h40_raised_dashboard(cockpit_active)){first=3;last=h40_masked_raised_dashboard(cockpit_active) ? 19 : 18;logical=1;}\n'
                        '            if(h40_replaying){first=REPLAY_VIEW_Y/8;last=REPLAY_ROW;}')
    text = text.replace('            cockpit_active ? 2048 :',
                        '            h40_replaying ? REPLAY_VIEW_H*16 : cockpit_active==2 ? 2176 : h40_dashboard_120px(cockpit_active) ? 1920 : cockpit_active ? 2048 :')
    text = text.replace('cockpit_active?0xc100:0xc200,cockpit_active?2048:2560);',
                        'h40_replaying?0xc000+REPLAY_VIEW_Y*16:h40_raised_dashboard(cockpit_active)?0xc180:cockpit_active==2?0xc080:cockpit_active?0xc100:0xc200,UPLOAD_META[11]);')
    text = text.replace('BACKGROUND_COMMON_TILES + 2 * BACKGROUND_BANK_TILES; row++',
                        'BACKGROUND_COMMON_TILES + (h40_replaying ? 1 : 2) * BACKGROUND_BANK_TILES; row++')
    text = text.replace('        W(0x31f26e) ||', '        (h40_replaying ? REPLAY_WORLD_TILES : cockpit_active==2 ? PMIN_WORLD_LIMIT : h40_masked_raised_dashboard(cockpit_active) ? JAGU_WORLD_LIMIT : h40_dashboard_120px(cockpit_active) ? LANC_WORLD_LIMIT : W(0x31f26e)) ||')
    text = text.replace('+(cockpit_active?0x100:0)', '+(h40_raised_dashboard(cockpit_active)?0x80:(cockpit_active && cockpit_active!=2)?0x100:0)')
    # The H32 left-edge fetch uses zero V-scroll ahead of column zero.
    # Repair sky down to the first valid Plane B map row (physical y=32).
    # Replay starts at y=16, with patterns occupying those first four rows.
    edge_top = 'd[28]=BACKGROUND_SCREEN_TOP;'
    assert text.count(edge_top) == 1
    text = text.replace(edge_top, 'd[28]=h40_replaying?REPLAY_VIEW_Y:BACKGROUND_SCREEN_TOP;')
    names_hook = '    upload_bytes = foreground_prepare(META[2]);'
    assert text.count(names_hook) == 1
    text = text.replace(names_hook, names_hook + """
    /* The fetch ahead of the first scroll column can interpret the toolbar
       patterns in hidden Plane B rows as high-priority names. Give the
       repaired world cells priority before the new half gets published. */
    u16 fine = background->scroll[0] & 15;
    if (h40_replaying && background->mode == 7 && fine) {
        u16 bank = META[2] != 0;
        volatile u16 *names = (volatile u16 *)(bank ? 0x30aa00UL : 0x30a000UL)
            + bank * 32;
        for (u16 y = 0; y < (BACKGROUND_SCREEN_TOP - REPLAY_VIEW_Y) / 8; ++y) {
            names[y * 64] |= 0x8000;
            if (fine > 8) names[y * 64 + 1] |= 0x8000;
        }
    }""")
    # Single-bank horizon ownership is confined to the replay viewport. Delay
    # the next transform until the existing queue has published its patch.
    text = text.replace('u16 horizon_prepare(const Background *background) {',
                        'u16 horizon_prepare(const Background *background) {\n'
                        '    if(h40_replaying && upload_state && artwork_phase[0]!=pending_artwork_phase) return 0;')
    text = text.replace('if(phase!=horizon_phase)horizon_bank^=1;',
                        'if(!h40_replaying && phase!=horizon_phase)horizon_bank^=1;')
    text = text.replace('if (artwork_phase[artwork_active] != pending_artwork_phase)',
                        'if (!h40_replaying && artwork_phase[artwork_active] != pending_artwork_phase)')
    text = text.replace('        pending_changed |= pending_vertical[i] != active_vertical[i];',
                        '        if(h40_replaying) pending_vertical[i] += BACKGROUND_SCREEN_TOP - REPLAY_VIEW_Y;\n'
                        '        pending_changed |= pending_vertical[i] != active_vertical[i];')
    text = text.replace('    if(pending_artwork!=artwork_active||pending_artwork_origin!=artwork_origin)horizon_prepare_map();',
                        '    if(pending_artwork!=artwork_active||pending_artwork_origin!=artwork_origin ||\n'
                        '       (h40_replaying && artwork_phase[0]!=pending_artwork_phase)) horizon_prepare_map();')
    text = text.replace('upload_state = artwork_phase[pending_artwork] != pending_artwork_phase ? 4 : 1;',
                        'upload_state = !h40_replaying && artwork_phase[pending_artwork] != pending_artwork_phase ? 4 : 1;')
    # The foreground producer is suspended throughout VINT. Snapshot its
    # published state once for entry dispatch. Re-reading volatile RAM for
    # each alternative can push the panorama's H40 check past admission.
    enter = '    if ((upload_state == 1 || upload_state == 3 || upload_state == 4) && !video_enter_h40()) {'
    assert text.count(enter)==1
    dispatch = '#ifdef PLAY_COCKPIT\n    /* Wheel ROM DMA owns'
    assert text.count(dispatch)==1
    text = text.replace(dispatch,'    const u16 queued_upload=upload_state;\n'+dispatch)
    text = text.replace('if(upload_state && cockpit_animation_vblank()', 'if(queued_upload && cockpit_animation_vblank()')
    text = text.replace(enter,'''    /* Retry an overdue HUD on an admitted blank while the world upload
       owns the VDP. Leave its staged pixels and maps queued. */
    if (race_hud_deferred && queued_upload && !h40_replaying && video_enter_h40()) {
        video_leave_h40();
        race_hud_publish();
        goto vblank_done;
    }
    if ((queued_upload==1 || (queued_upload>=3 && queued_upload<=5)) && !video_enter_h40()) {''')
    text = text.replace('    } else if (upload_state == 4) {', '''    } else if (upload_state == 5) {
        /* Replay names and pixels are staged, and their old half is still
           on screen. Publish the single panorama bank, its names, scroll
           and the world flip in one VBlank. 3808 + 640 bytes maximum. */
        u16 bytes = background_counts_data[1] * 32;
        UPLOAD_META[10] = pending_artwork_phase;
        UPLOAD_META[11] = bytes;
        MARK(70);
        u16 first = (160 - BACKGROUND_COMMON_TILES) * 32;
        if (bytes < first) first = bytes;
        dma_artwork(0x31b000UL, background_tile_address(BACKGROUND_COMMON_TILES), first);
        if (bytes > first)
            dma_artwork(0x31b000UL + first, background_tile_address(160), bytes - first);
        MARK(71);
        UPLOAD_META[11] = BACKGROUND_PATCH_WORDS * 2;
        MARK(72);
        horizon_dma_cpu((u32)horizon_map(0), 0xa000 + BACKGROUND_PATCH_FIRST_ROW * 128,
                        BACKGROUND_PATCH_WORDS * 2);
        video_leave_h40();
        MARK(73);
        artwork_phase[0] = pending_artwork_phase;
        artwork_origin = pending_artwork_origin;
        artwork_patched = 1;
        UPLOAD_META[10] = 0;
        UPLOAD_META[11] = upload_bytes;
        upload_state = 2;
    } else if (upload_state == 4) {
'''.rstrip())
    for state in (1,3,4,5):
        branch=f'}} else if (upload_state == {state}) {{'
        assert text.count(branch)==1
        text=text.replace(branch,branch.replace('upload_state','queued_upload'))
    text = text.replace('        /* Keep H40 until an optional artwork-map patch below;',
                        '        if (h40_replaying && artwork_phase[0] != pending_artwork_phase) {\n'
                        '            video_leave_h40();\n'
                        '            MARK(15);\n'
                        '            MARK(52);\n'
                        '            upload_state = 5;\n'
                        '            goto vblank_done;\n'
                        '        }\n'
                        '        /* Keep H40 until an optional artwork-map patch below;')
    combine = '''        u16 combine = upload_combined_pixel_limit >= hud_budget && length <= upload_combined_pixel_limit-hud_budget &&
            pending_artwork == artwork_active && pending_artwork_origin == artwork_origin;'''
    assert text.count(combine)==1
    text = text.replace('void video_vblank(void) {', '''static inline u16 foreground_name_bytes(void) {
    if (h40_replaying) return REPLAY_VIEW_H * 16;
    if (cockpit_active == DASH_PMIN) return 2176;
    if (h40_dashboard_120px(cockpit_active)) return 1920;
    return cockpit_active ? 2048 : 2560;
}
void video_vblank(void) {''')
    name_count = '''        UPLOAD_META[11] =
#ifdef PLAY_COCKPIT
            h40_replaying ? REPLAY_VIEW_H*16 : cockpit_active==2 ? 2176 : h40_dashboard_120px(cockpit_active) ? 1920 : cockpit_active ? 2048 :
#endif
            2560;'''
    assert text.count(name_count) == 1
    text = text.replace(name_count, '        UPLOAD_META[11] = foreground_name_bytes();')
    text = text.replace(combine, '''        u16 limit = upload_combined_pixel_limit;
        u16 map_change = pending_artwork != artwork_active || pending_artwork_origin != artwork_origin;
        if (!h40_replaying) {
            /* The 4096-byte combined window includes the actual foreground
               name transfer. A short cockpit map leaves room for pixels
               even when the panorama map is already current. */
            limit += 2560 - foreground_name_bytes();
            if (map_change) {
                u16 patch_cost = BACKGROUND_PATCH_WORDS*2 + 128;
                limit = limit > patch_cost ? limit - patch_cost : 0;
            }
        }
        u16 combine = limit >= hud_budget && length <= limit-hud_budget &&
            (!h40_replaying || (!map_change && artwork_phase[0] == pending_artwork_phase));''')

    # Replay's early-active cursor may interrupt the inactive scroll upload.
    # Restore the port increment and close each small transfer before IRQs.
    start = text.index('    CTRL = 0x8f04;', text.index('static void background_prepare'))
    end = text.index('    for (u16 i = 0; i < 6;', start)
    text = text[:start] + """    if (h40_replaying) {
        for (u16 first = 0; first < BACKGROUND_LINES; first += 8) {
            u16 mask;
            __asm__ volatile("move.w %%sr,%0\\n move.w #0x2700,%%sr" : "=d"(mask)::"memory","cc");
            CTRL = 0x8f04;
            vram((bank ? 0xe400 : 0xe000) + (REPLAY_VIEW_Y + first) * 4 + 2);
            for (u16 i = first; i < first + 8; ++i) DATA = background->scroll[i];
            CTRL = 0x8f02;
            __asm__ volatile("move.w %0,%%sr" ::"d"(mask):"memory","cc");
        }
        fifo();
    } else {
""" + text[start:end] + '    }\n' + text[end:]
    hook='        if (changed) {\n            CTRL = 0x8f04;'
    assert text.count(hook)==1
    text=text.replace(hook, '''        /* A visible Plane B patch must publish with its matching scroll
           and world bank in this blank. Defer only the HUD if time is short. */
        if (race_hud_dirty && !h40_replaying) {
            if (line<=232) race_hud_publish();
            else if (!artwork_patched) goto vblank_done;
            else race_hud_deferred=1;
        }
'''+hook)
    text = text.replace('    cockpit_load();', '    cockpit_load();\n    race_hud_load();',1)
    text = text.replace('#include "cockpit.h"', '#include "cockpit.h"\nstatic void race_hud_load(void);',1)
    # Override only the cartridge adapter. The ordinary production cockpit
    # build retains its existing two-position camera.
    text = text.replace('#include "cockpit_runtime.inc"',
                        '#include "h40_replay.h"\n'
                        '#define GAMEPLAY_VIEW_HEIGHT (h40_replaying ? REPLAY_VIEW_H : 160)\n'
                        '#define COCKPIT_CAMERA_SELECTED (h40_camera == PAUSE_DASHBOARD)\n'
                        '#include "h40_transition_art.inc"\n'
                        '#include "cockpit_runtime.inc"')
    assert 'COCKPIT_CAMERA_SELECTED' in text
    path.write_text(text + '\n#include "h40_pause_video.inc"\n#include "h40_replay_video.inc"\n')


def compact_vehicle_scene(text):
    from scene_details import change
    start=text.index('static Mesh opponent_mesh;')
    end=text.index('/* Every submitted car goes through posed_car()',start)
    text=text[:start]+'''#include "h40_vehicle_pose.inc"
static Mesh opponent_mesh, posed_meshes[2];
static VehiclePose opponent_vehicle, player_vehicle;
static u16 player_loaded_id=65535, opponent_loaded_id=65535;
static WheelPose current_wheel_pose;
extern void simulation_opponent_pose(SimulationPose *pose);

static __attribute__((noinline)) const Mesh *posed_car(u16 id) {
    u16 slot = id == TRACK_CAR_HIGH ? 0 : 1;
    const WheelRig *rig = slot ? &track_chase_rig : &track_high_rig;
    Mesh *mesh = posed_meshes + slot;
    u16 fresh = mesh->vertex_count == 0 || player_loaded_id != id;
    if (fresh) {
        *mesh = *track_meshes[id];
        mesh->vertex_dram = rig->dram;
        player_loaded_id = id;
    }
    vehicle_pose(mesh, &player_vehicle, rig, &current_wheel_pose, fresh);
    return mesh;
}

static void pose_opponent(const WheelPose *pose, u16 id) {
    u16 car = menu_state.opponent_car;
    const WheelRig *rig = id == menu_car_full_meshes[car] ? menu_high_rigs[car] : menu_rigs[car];
    u16 fresh = !opponent_mesh.vertex_count || opponent_loaded_id != id;
    if (fresh) {
        opponent_mesh = *track_meshes[id];
        opponent_mesh.vertex_dram = 0xf480;
        opponent_loaded_id = id;
    }
    vehicle_pose(&opponent_mesh, &opponent_vehicle, rig, pose, fresh);
}
'''+text[end:]
    text=change(text,'opponent_mesh.vertex_count=0;opponent_cache.valid=0;',
                'opponent_mesh.vertex_count=0;')
    text=change(text,' pose_cache[0].valid=pose_cache[1].valid=0;','')
    return text


def compact_wheel_controls(catalog):
    from scene_details import change
    shapes=json.loads((catalog/'vehicle-render.json').read_text())['cases']
    for mesh in shapes:
        assert len(set(mesh['wheel_controls'])) == 24, mesh['car']
    path=catalog/'cpu_wheel_pose.h'
    text=path.read_text()
    for old,new in (
        ('const u16 *index=rig->index;', 'Vec3 *control=vertices;'),
        ('j++,b++,index++', 'j++,b++'),
        ('Vec3 *v=vertices+*index;', 'Vec3 *v=control++;'),
        ('vertices + rig->index[i]', 'vertices + i'),
        ('vertices[rig->index[i]].y', 'vertices[i].y'),
    ):
        text=change(text,old,new)
    path.write_text(text)


def share_model_arrays(path):
    """Keep the CPU/SVP tables directly addressable through existing meshes."""
    arrays = re.compile(
        r"static const (Vec3|Face|u16) ((?:menu_model_\d+|race_truck_\d+)_(?:vertices|svp_faces|faces))"
        r"\[\] ASSET=\{(.*?)\};", re.S)
    sources, aliases = {}, {}

    def intern(match):
        kind, name, body = match.groups()
        key = kind, body
        if key not in sources:
            sources[key] = name
            return match[0]
        original = sources[key]
        aliases[name] = original
        return f'#define {name} {original}'

    source = arrays.sub(intern, path.read_text())
    path.write_text(source)
    (path.parent/'shared-model-arrays.json').write_text(json.dumps(aliases, indent=2)+'\n')


def customize(catalog):
    from h40_race_assets import install as race_assets
    from h40_replay_assets import install as replay_assets
    from scene_details import change
    compact_wheel_controls(catalog)
    race_assets(catalog)
    share_model_arrays(catalog/'menu_scene_assets.h')
    replay_assets(catalog)
    from pmin_runtime import install as pmin_assets, install_dma_assets, install_shared
    needle_images, steering = {}, {}
    for car in ("VETT", "LANC", "LM02", "PC04"):
        pmin_assets(catalog, car, needle_images, steering)
    install_shared(catalog, needle_images, steering)
    install_dma_assets(catalog, needle_images, steering)
    path=catalog/'opponent_menu.c'
    text=path.read_text()
    # The H40 installer replaces this whole entry with JMP abs.l. Retain
    # shared track queries and video start, but drop the unreachable H32 UI.
    end=text.index('static void text(')
    prefix=text[:end]
    path.write_text(prefix + r'''
/* Six bytes reserved for the final cartridge's H40 entry. */
void menu_choose(void) {
    __asm__ volatile(".word 0x4afc,0x4afc,0x4afc");
}
#include "menu_state.h"
MenuState menu_state;
''')
    path=catalog/'menu_scene.c';text=path.read_text()
    text='#include "menu_state.h"\n'+text
    text=change(text,'extern u16 simulation_sign_destroyed(u16 index);',
        '#include "h40_debris_scene.inc"\nextern u16 simulation_sign_destroyed(u16 index);')
    text=change(text,'&&!simulation_sign_destroyed(index)', '')
    text=change(text,'            Instance sign;model(&sign,menu_sign_meshes[shape]',
        '            if (simulation_sign_destroyed(index)) { scene_debris(DEBRIS_SIGN_BASE+index,&p); return; }\n'
        '            Instance sign;model(&sign,menu_sign_meshes[shape]')
    text=change(text,' || simulation_sign_destroyed(index))return;', ')return;')
    text=change(text,'    Instance sign;model(&sign,menu_sign_meshes[s->shape]',
        '    if (simulation_sign_destroyed(index)) { scene_debris(DEBRIS_SIGN_BASE+index,&s->position); return; }\n'
        '    Instance sign;model(&sign,menu_sign_meshes[s->shape]')
    text=change(text,'            car.roll = -pose->angles.z;',
        '            car.roll = -pose->angles.z;\n'
        '            if (pose->crash == 1) car.flags |= FIRE_INSTANCE;')
    text=change(text,'            local_add(&other,depth_mask?opponent_bias:0);',
        '            if (opponent.crash == 1) other.flags |= FIRE_INSTANCE;\n'
        '            local_add(&other,depth_mask?opponent_bias:0);')
    text=change(text,'        local_draw();\n    }\n}\nvoid scene_prepare(',
        '        if (pose->crash && c == (pose->position.x >> 10) && r == (pose->position.z >> 10))\n'
        '            scene_debris(DEBRIS_PLAYER,0);\n'
        '        if (opponent.crash == 1 && c == (opponent.position.x >> 10) && r == (opponent.position.z >> 10))\n'
        '            scene_debris(DEBRIS_OPPONENT,0);\n'
        '        local_draw();\n    }\n}\nvoid scene_prepare(')
    for name in ['menu_car_meshes','menu_car_full_meshes','menu_rigs','menu_high_rigs']:
        text=text.replace(name+'[0]',name+'[menu_state.opponent_car]')
    text=text.replace('    opponent.fraction_x=opponent_live.fraction_x;',
        '    if(!menu_state.opponent)opponent.crash=2;\n    opponent.fraction_x=opponent_live.fraction_x;')
    text=text.replace('static void select_tiles(', '#include "h40_race_scene.inc"\nstatic void select_tiles(',1)
    text=text.replace('    if(!menu_state.opponent)opponent.crash=2;',
                      '    if(!menu_state.opponent||h40_race_intro_on)opponent.crash=2;',1)
    orientation='    cy = scene_sine[(camera.yaw + 256)'
    text=text.replace(orientation,'''    u16 dos_camera=h40_replaying && active_replay_camera->mode != REPLAY_VIEW_BEHIND;
    if (dos_camera) {
        simulation_replay_camera(&camera);
        sector=(camera.yaw&1023)>>7;
    }
'''+orientation,1)
    start=text.index('    camera.position = pose->position;',text.index(orientation))
    end=text.index('#ifndef SCENE_NO_GRID_CACHE\n    ground_sp',start)
    text=text[:start]+'    if (!dos_camera) {\n'+text[start:end]+'    }\n'+text[end:]
    hook='        local_draw();\n    }\n}\nvoid scene_prepare('
    assert text.count(hook)==1
    text=text.replace(hook,'        local_draw();\n    }\n'
                      '    if(h40_race_intro_on)race_intro_draw(pose,simulation_race_intro_angle());\n'
                      '}\nvoid scene_prepare(')
    text += '\n#include "h40_intro_studio.h"\nconst Mesh *h40_studio_countach(void){return track_meshes[menu_car_full_meshes[2]];}\n'
    path.write_text(compact_vehicle_scene(text))
    path=catalog/'menu_background.c'
    path.write_text(path.read_text()+'\nconst u16 *h40_preview_sky(u16 theme){return horizon_sources[theme]+8;}\n')
    path=catalog/'menu_scene.c'
    path.write_text('#include "h40_crash_fire.h"\n'+path.read_text()+'\n#include "h40_track_preview_scene.inc"\n')
    path=catalog/'menu_simulation.c';text=path.read_text()
    text='#include "editor.h"\n#include "h40_race_intro.h"\n#include "race/race_stats.h"\n'+text
    text=change(text,'''void simulation_initialize(void) {
    menu_stock_initialize();
#ifdef PLAY_EDITOR
    editor_race_initialize();
#endif
}''',RACE_CONFIG+'''
void editor_initialize_physics(void) {
    menu_stock_initialize();
    elapsed_time1=show_penalty_counter=penalty_time=0;
    h40_apply_selection();
    if (!menu_state.result_replay) menu_state.result_pending=0;
}
void simulation_initialize(void) {
    editor_initialize_physics();
    if (editor_custom_active) {
        if (menu_state.saved_replay == SAVED_REPLAY_OPEN) editor_race_initialize_from(editor.entry);
        else editor_race_initialize();
        if (editor_custom_active) return;
        editor_initialize_physics();
    }
    editor_stock_race_initialize();
}''')
    start=text.index('    s->timer_seconds_plus_one=')
    end=text.index('    s->speed=',start)
    text=text[:start]+'''    u16 intro=h40_race_intro_on, ended=state.game_end_event;
    u16 ticks=(u16)(elapsed_time1+(ended?state.game_pEndFrame:state.game_frame));
    s->timer_seconds_plus_one=!intro&&framespersec?1+ticks/framespersec:0;
    s->penalty_seconds_plus_one=!intro&&show_penalty_counter&&framespersec?1+(u16)penalty_time/framespersec:0;
    s->player_indicator=intro||ended?0:state.game_player_route_status==ROUTE_TRACKING_OUTSIDE_TRACK?4:state.game_player_route_indicator;
    s->opponent_indicator=intro||ended||!menu_state.opponent?0:state.game_opponent_route_indicator;
    s->race_message=intro;
'''+text[end:]
    text=text.replace('return (u16)state.game_frame;', 'return h40_race_intro_on?0:(u16)state.game_frame;',1)
    path.write_text(text+RESULT_CAPTURE+'\n#include "h40_replay_record.inc"\n'
                    '#include "h40_race_intro_simulation.inc"\n#include "h40_replay_camera.inc"\n'
                    '#include "h40_debris_simulation.inc"\n')
    path=catalog/'menu_game.c';text=path.read_text();text='#include \"menu_state.h\"\nextern u16 h40_result_ready(u16 skip_end_delay);\n'+text
    point='        sample_controls(0);';assert point in text;text=text.replace(point,point+'\n        if (h40_result_ready(pressed & PAD_START)) pressed |= PAD_START;',1);path.write_text(text)
    text=path.read_text();point='void stunts_completion_service(void) {';assert point in text
    text=text.replace(point,point+'\n    if(menu_state.background_service){menu_state.background_service();return;}',1)
    text=change(text,'    META[13] = svp_frame_finish(seq, META[2], stats.commands, stats.horizon);',
        '    META[13] = h40_crash_fire_append(svp_frame_finish(seq, META[2], stats.commands, stats.horizon), META[0]);')
    path.write_text('#include "h40_crash_fire.h"\n'+text)
    customize_pause(catalog)
    path=catalog/'vehicle/svp_geometry.c';text=path.read_text()
    text+='\nvoid h40_geometry_reset(void){for(u16 i=0;i<BATCH_MAX;i++){descriptor_cache[i].mesh=0;descriptor_cache[i].scratch=0;descriptor_cache[i].camera_epoch=0;}recovery_camera_valid=0;}\n'
    text='#include "menu_state.h"\n#include "h40_debris.h"\n#include "h40_crash_fire.h"\n'+text
    text=text.replace('    config[11] = flags;',
        '    config[11] = (flags & ~DEBRIS_OPPONENT_PAINT) | (((flags & DEBRIS_OPPONENT_PAINT) || mesh->vertex_dram==0xF480?menu_state.opponent_paint:menu_state.player_paint)<<1);')
    text=text.replace('        d[8] = o->flags;',
        '        d[8] = (o->flags & ~(DEBRIS_OPPONENT_PAINT|FIRE_INSTANCE)) | (((o->flags & DEBRIS_OPPONENT_PAINT) || m->vertex_dram==0xF480?menu_state.opponent_paint:menu_state.player_paint)<<1);')
    text=change(text,'    actors[0]=actors[1]=65535;actors[2]=actors[3]=0;actors[12]=0;',
        '    actors[0]=actors[1]=65535;actors[2]=actors[3]=0;actors[12]=0;\n'
        '    CRASH_FIRE_ACTORS = 0;')
    text=change(text,'            if(actors[2+actor]<2)actors[2+actor]++;',
        '            if(actors[2+actor]<2)actors[2+actor]++;\n'
        '            if (o->flags & FIRE_INSTANCE) CRASH_FIRE_ACTORS |= 1 << actor;')
    text=change(text,'    MARK(44);',
        '    MARK(44);\n'
        '    if (CRASH_FIRE_ACTORS) {\n'
        '        const volatile u16 *actors = (const volatile u16 *)0x31f280;\n'
        '        for (u16 actor = 0; actor < 2; ++actor) {\n'
        '            u16 index = actors[actor] >> FACE_ORDER_BITS;\n'
        '            if ((CRASH_FIRE_ACTORS & (1 << actor)) && index >= first && index < end)\n'
        '                h40_crash_fire_project(actor, objects[index].flags >> 8,\n'
        '                    (const volatile s16 *)0x317400 + (index - first) * BATCH_WORDS + 20);\n'
        '        }\n'
        '    }')
    path.write_text(text)
    path=catalog/'cockpit_geometry.c';text=path.read_text()
    at=text.index('\n',text.index('#include "engine/geometry.h"')) if '#include "engine/geometry.h"'in text else text.index('\n',text.index('#include "geometry.h"'))
    text=text[:at+1]+'\n#include "h40_debris.h"\n'+CPU_PAINT+text[at+1:]
    text=change(text, 'void geometry_render(', '#ifdef SVP_GEOMETRY\n'
        '#include "h40_crash_fire.h"\n#include "h40_crash_fire.inc"\n#endif\n'
        'void geometry_render(')
    old='            const Face *f = m->faces + i;'
    assert text.count(old)==1
    text=text.replace(old,old+'''
            Face painted;
            if (f->flags & 128) {
                u16 opponent = (o->flags & DEBRIS_OPPONENT_PAINT) || m->vertex_dram == 0xF480;
                h40_painted_face(&painted, f, opponent ? menu_state.opponent_paint : menu_state.player_paint);
                f = &painted;
            }
''')
    text += '\n#include "h40_intro_studio_render.inc"\n'
    path.write_text(text)
    text=(ROOT/'src/editor.c').read_text();text='#include "menu_state.h"\n'+text
    text=text.replace('sampler.epoch=refresh_epoch;editor_frames++;',
        'sampler.epoch=refresh_epoch;editor_frames++;if(menu_state.background_service)menu_state.background_service();')
    (catalog/'h40_editor.c').write_text(text)

def adapter_sha256():
    inputs=['tools/build_h40_menu_base.py','src/menu_state.h','src/menu_music.h','src/h40_pause.h','src/h40_pause_video.inc','src/editor_font.h','src/cockpit_runtime.inc','src/h40_replay.h','src/h40_replay_game.inc','src/h40_replay_record.inc','src/h40_replay_video.inc','src/h40_transition_art.inc','src/save_store.c','src/save_store.h','src/save_crc_pair.inc']
    inputs += ['src/ui_scrollbar.h','src/h40_track_preview.h','src/h40_track_preview_scene.inc',
               'tools/prepare_editor.py','tools/portrait_codec.py','tools/editor_ui.py','tools/editor_ui_budget.py','src/editor.c','src/editor.h','src/editor_model.c','src/editor_render.c','src/h40_menu_fade.h','src/h40_menu_fade.inc',
               'src/editor_track.c','src/editor_track.h','src/editor_renderer.h','src/editor_name_layout.h','src/ui_prompt.h','src/ui_prompt_labels.inc','tools/ui_prompt_art.py','src/ui_options_layout.h','tools/pause_menu_art.py','src/h40_menu_frontend.h','src/h40_results.h']
    inputs += ['src/cockpit.h','src/h40_race_hud.inc','src/h40_race_intro.h',
               'src/h40_sram_format.inc','src/cartridge_save.c',
               'src/h40_race_intro.inc','src/h40_race_intro_simulation.inc','src/h40_race_scene.inc','tools/h40_race_assets.py',
               'src/h40_replay_camera.h','src/h40_replay_camera.inc','tools/menu_catalog.py','tools/menu_paint.py']
    inputs += ['tools/h40_replay_assets.py', 'cockpits/layouts/replay.cockpit',
               'tools/build_live.py', 'tools/build_opponent_play.py', 'tools/viewport_raster.py',
               'src/renderer_viewport.h', 'src/h40_debris.h', 'src/h40_debris_scene.inc',
               'src/h40_debris_simulation.inc', 'tools/scene_details.py',
               'tools/render_recovery.py', 'tools/matrix_program.py', 'src/svp/matrix.svp',
               'tools/build_aligned_simulation.py', 'tools/build_simulation.py',
               'tools/particle_motion_overlay.py', 'src/simulation/particle_motion.h',
               'src/h40_vehicle_pose.inc', 'src/engine/wheel_pose.h', 'tools/cpu_work.py',
               'tools/rom_track_tables.py', 'src/simulation/probe.ld', 'src/simulation/live.ld',
               'tools/h40_stock_routes.py', 'tools/h40_stock_route_data.py', 'tools/h40_initialization.py',
               'tools/initialization_pointers.py', 'tools/menu_catalog.py',
               'src/h40_crash_fire.h', 'src/h40_crash_fire.inc', 'src/h40_intro_studio.h', 'src/h40_intro_studio_render.inc', 'src/svp/crash_fire.svp',
               'tools/vehicle_pixels.py', 'tools/vehicle_render.py',
               'tools/export_cockpits.py','tools/horizon_runtime.py','tools/svp_horizon_fine_bench.py',
               'tools/rom_layout.py','src/svp/horizon.svp','src/svp/wheel.svp']
    inputs += ['tools/pmin_tachometer.py','tools/pmin_raster.py','tools/pmin_runtime.py','tools/pmin_runtime_assets.cjs','src/pmin_cockpit.inc',
               'tools/cockpit_runtime.py','tools/cockpit_runtime_assets.cjs','cockpits/layouts/COUN/COUN.cockpit',
               'cockpits/layouts/PMIN/PMIN.cockpit','cockpits/layouts/VETT/VETT.cockpit','cockpits/layouts/ANSX/ANSX.cockpit','cockpits/layouts/AUDI/AUDI.cockpit','cockpits/layouts/FGTO/FGTO.cockpit','cockpits/layouts/JAGU/JAGU.cockpit','cockpits/layouts/LANC/LANC.cockpit','cockpits/layouts/LM02/LM02.cockpit','cockpits/layouts/P962/P962.cockpit','cockpits/layouts/PC04/PC04.cockpit', *COCKPIT_RUNTIME_FILES]
    return hashlib.sha256(b''.join((ROOT/p).read_bytes()for p in inputs)).hexdigest()

def main():
    apply();parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,default=BUILD/'h40-menus/base');args=parser.parse_args()
    paints=PaintCatalog(GENERATED/'h40-menus/paints')
    prepare=play.prepare;declare=converter.model_declarations;run=subprocess.run
    def patched_prepare(*a,**kw):
        converter.model_declarations=lambda name,model,*x,**y:paints.declarations(declare,name,model,*x,**y)
        try:prepare(*a,**kw,debris=True,compact_h40_storage=True)
        finally:converter.model_declarations=declare
        customize(play.CAT)
    def compile_source(command,**kwargs):
        if isinstance(command,(list,tuple)):
            command=[str(play.CAT/'h40_editor.c')if str(x)==str(ROOT/'src/editor.c')else x for x in command]
            if any(str(x).endswith(('.c', '.S')) for x in command) and '-m68000' in command:
                command+=['-DH40_OPTIONS']
            # The later frontend links these entry points by absolute symbol;
            # retain them through the backing game's LTO/section collection.
            if any('--gc-sections' in str(x) for x in command):
                command+=['-Wl,--undefined=h40_studio_countach,--undefined=h40_studio_render,--undefined=menu_active,--undefined=h40_opponent_pending,--undefined=h40_complete_opponent,--undefined=replay_play_input_irq,--undefined=editor_run,--undefined=editor_options_run,--undefined=editor_directory_begin,--undefined=editor_directory_prefetch,--undefined=editor_race_track_source,--undefined=editor_preview_directory,--undefined=editor_preview_track,--undefined=editor_preview_select,--undefined=editor_preview_best,--undefined=h40_preview_cell,--undefined=h40_preview_sky,--undefined=results_score_load,--undefined=results_score_save,--undefined=editor_name_input,--undefined=editor_name_mouse,--undefined=save_name_valid']
        return run(command,**kwargs)
    play.prepare=patched_prepare;subprocess.run=compile_source
    sys.argv=['build_opponent_play.py','--h40-replay-layout','--output',str(args.output)]
    try:play.main()
    finally:subprocess.run=run;play.prepare=prepare;converter.model_declarations=declare
    p=args.output/'build-play.json';meta=json.loads(p.read_text());meta['h40_menu_base']=dict(source_tree_sha256=source_tree_sha256(),adapter_sha256=adapter_sha256(),paint=paints.report,selection_state=True,opponent_car_selection=True,time_trial=True,menu_music_editor_service=True)
    p.write_text(json.dumps(meta,indent=2)+'\n')

if __name__=='__main__':main()
