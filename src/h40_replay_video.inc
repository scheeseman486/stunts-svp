/* The cursor leads the SAT, followed by timeline markers and selectors. */
enum {
    REPLAY_CURSOR = REPLAY_ART_EXTRA, REPLAY_CURSOR_INK = 6,
    REPLAY_CORNER = REPLAY_CURSOR + 4, REPLAY_TEN = REPLAY_CORNER + 2,
    REPLAY_DYNAMIC_SPRITES = 8,
    REPLAY_SPRITES = REPLAY_DYNAMIC_SPRITES + REPLAY_CHECKPOINT_SLOTS - 1,
    REPLAY_ROWS = 7
};

static const u8 replay_buttons[] = {
    REPLAY_MENU, REPLAY_CAMERA, REPLAY_PREVIOUS, REPLAY_STOP, REPLAY_PLAY,
    REPLAY_NEXT, REPLAY_PLUS, REPLAY_MINUS
};
static const u32 *const replay_masks[] = {
    replay_mask_up, replay_mask_right, replay_mask_down, replay_mask_left
};
static const u16 (*const replay_modes[])[REPLAY_CAMERA_WIDTH] = {
    replay_art_car, replay_art_heli, replay_art_custom, replay_art_tv, replay_art_heli
};

static u16 replay_room(u16 action, const ReplayView *view, u8 rect[4]);

static void replay_cell_span(u16 cell, const u16 *names, u16 count) {
    for (u16 half = 0; half < 2; ++half) {
        vram(0xc000 + ((REPLAY_ROW + cell / 32) * 64 + cell % 32 + half * 32) * 2);
        pause_words(names, count);
    }
}

static void replay_time(u16 cell, u16 tick) {
    u16 minutes = tick / 1200, sec = (tick / 20) % 60, cent = (tick % 20) * 5;
    u16 row[7] = {replay_digit[minutes % 10], replay_digit[10],
        replay_digit[sec / 10], replay_digit[sec % 10], replay_digit[11],
        replay_digit[cent / 10], replay_digit[cent % 10]};
    for (u16 x = 0; x < 7; ++x) row[x] = replay_art_names[row[x]];
    /* A full SRAM recording reaches 10:00.00. Fit both minute digits in
       the first workshop tile at that endpoint. */
    if (minutes == 10) row[0] = 0xa000 | REPLAY_TEN;
    replay_cell_span(cell, row, 7);
}

static u16 replay_seek_x(u16 tick, u16 total) {
    return replay_seek[0] + 2 +
        (total ? (u32)tick * (replay_seek[2] - replay_seek[0] - 10) / total : 0);
}

static void replay_sprite(u16 *sat, u16 id, u16 x, u16 y, u16 name, u16 size) {
    sat[0] = y + 128;
    sat[1] = size | ((id + 1) < REPLAY_SPRITES ? id + 1 : 0);
    sat[2] = name;
    sat[3] = x + 128;
}

static void replay_update_sprites(ReplayView *view, u16 force) {
    u16 thumb = replay_seek_x(h40_ui_debug.frame_tick, view->total);
    u16 blink = (u16)video_refreshes / (upload_rate == 50 ? 15 : 18) & 1;
    if (!force && view->shown_focus == view->focus &&
        view->shown_blink == blink && view->shown_thumb == thumb) return;
    view->shown_focus = view->focus;
    view->shown_blink = blink;
    view->shown_thumb = thumb;
    u16 sat[(REPLAY_DYNAMIC_SPRITES - 1) * 4];
    u16 names[3] = {replay_art_names[replay_art_sprites[0]], replay_art_names[replay_art_sprites[1]],
                    replay_art_names[replay_art_sprites[1]]};
    u16 mark[3] = {thumb, replay_seek[0] + 2, view->bookmark_x[0]};
    for (u16 i = 0; i < 3; ++i)
        replay_sprite(sat + i * 4, i + 1, mark[i], replay_seek[1] + 1, names[i], 0);
    if (!view->bookmarks[0]) sat[8] = 0;
    u8 rect[4];
    u16 show = replay_room(view->focus, view, rect);
    for (u16 i = 4; i < REPLAY_DYNAMIC_SPRITES; ++i) {
        replay_sprite(sat + (i - 1) * 4, i, 0, 0, 0, 0);
        sat[(i - 1) * 4] = 0;
    }
    if (show && view->focus >= REPLAY_UP && view->focus <= REPLAY_LEFT) {
        u16 arrow = view->focus - REPLAY_UP;
        replay_sprite(sat + 12, 4, replay_direction[arrow][4], replay_direction[arrow][5],
                      replay_art_names[replay_art_sprites[arrow + 2]], 0);
    } else if (show) {
        u16 corner = (blink ? 0xe000 : 0xa000) | (REPLAY_CORNER + blink);
        for (u16 i = 0; i < 4; ++i)
            replay_sprite(sat + (i + 3) * 4, i + 4,
                          i & 1 ? rect[2] - 8 : rect[0], i & 2 ? rect[3] - 8 : rect[1],
                          corner | ((i & 1) << 11) | ((i & 2) << 11), 0);
    }
    vram(0xfc08);
    pause_words(sat, sizeof(sat) / 2);
}

static void replay_patch_row(u16 *row, u16 y, const u16 *patch) {
    for (; *patch != 65535; ++patch) {
        u16 cell = *patch >> 8;
        if (cell / 32 == y) row[cell % 32] = replay_art_names[*patch & 255];
    }
}

static const u16 *replay_pressed_patch(u16 button) {
    switch (button) {
    case REPLAY_PREVIOUS: return replay_pressed_previous;
    case REPLAY_STOP: return replay_pressed_stop;
    case REPLAY_PLAY: return replay_pressed_play;
    case REPLAY_NEXT: return replay_pressed_next;
    default: return 0;
    }
}

static void replay_build_art_row(const ReplayView *view, u16 y, u16 row[32]) {
    for (u16 x = 0; x < 32; ++x) {
        u16 tile = replay_art_base[y * 32 + x];
        row[x] = tile == 255 ? 0xa7f8 : replay_art_names[tile];
    }
    if (y >= REPLAY_CAMERA_TOP && y < REPLAY_CAMERA_TOP + REPLAY_CAMERA_HEIGHT)
        for (u16 x = 0; x < REPLAY_CAMERA_WIDTH; ++x)
            row[REPLAY_CAMERA_LEFT + x] = replay_modes[view->camera.mode][y - REPLAY_CAMERA_TOP][x];
    const u16 *pressed = replay_pressed_patch(view->pressed_art);
    if (pressed) replay_patch_row(row, y, pressed);

}

static void replay_refresh_camera_art(ReplayView *view) {
    /* All workshop camera overlays share this strip, across both scroll
       halves. Leave the transport and timer wells alone during the swap. */
    u16 camera = h40_ui_debug.replay_camera;
    for (u16 y = 0; y < REPLAY_CAMERA_HEIGHT; ++y)
        replay_cell_span((y + REPLAY_CAMERA_TOP) * 32 + REPLAY_CAMERA_LEFT,
                         replay_modes[camera][y], REPLAY_CAMERA_WIDTH);
    view->shown_camera = camera;
}

void replay_video_refresh(ReplayView *view) {
    h40_ui_debug.draw = 1;
    if (replay_modes[view->shown_camera] != replay_modes[h40_ui_debug.replay_camera]) {
        replay_refresh_camera_art(view);
        h40_ui_debug.draw = 0;
        return;
    }
    u16 now = video_refreshes;
    if (view->pressed_art != REPLAY_IDLE && (s16)(now - view->pressed_until) >= 0) {
        const u16 *patch = replay_pressed_patch(view->pressed_art);
        view->pressed_art = REPLAY_IDLE;
        for (; *patch != 65535; ++patch) {
            u16 cell = *patch >> 8;
            u16 name = replay_art_names[replay_art_base[cell]];
            replay_cell_span(cell, &name, 1);
        }
    }
    u16 tick = h40_ui_debug.frame_tick;
    if (view->clock_tick != tick) {
        view->clock_tick = tick;
        replay_time(4 * 32 + 12, tick);
        h40_ui_debug.at = tick;
    }
    replay_update_sprites(view, 0);
    h40_ui_debug.replay_focus = view->focus;
    h40_ui_debug.draw = 0;
}

void replay_video_draw(ReplayView *view, u16 rows) {
    u16 prepared[REPLAY_ROWS][32], lines = 0;
    for (u16 y = 0; y < REPLAY_ROWS; ++y)
        if (rows & (1 << y)) replay_build_art_row(view, y, prepared[y]);
    pause_blank();
    for (u16 y = 0; y < REPLAY_ROWS; ++y) {
        if (!(rows & (1 << y))) continue;
        if (lines++ == 3) pause_blank();
        h40_ui_debug.draw = 1;
        replay_cell_span(y * 32, prepared[y], 32);
        h40_ui_debug.draw = 0;
    }
    h40_ui_debug.draw = 1;
    if (view->clock_tick != h40_ui_debug.frame_tick || (rows & (1 << 4))) {
        view->clock_tick = h40_ui_debug.frame_tick;
        replay_time(4 * 32 + 12, view->clock_tick);
    }
    if (rows & (1 << 4)) replay_time(4 * 32 + 23, view->total);
    replay_update_sprites(view, 1);
    h40_ui_debug.draw = 0;
    h40_ui_debug.playing = view->playing;
    h40_ui_debug.at = view->clock_tick;
    h40_ui_debug.replay_focus = view->focus;
    h40_ui_debug.save_status = view->save_status;
    if (rows & REPLAY_CAMERA_ROWS) view->shown_camera = view->camera.mode;
    h40_ui_debug.total = view->total;
    h40_ui_debug.bookmark = view->bookmarks[0];
}

void replay_video_freeze_blank(void) {
    /* Do not replace the frame or its clocks during the cursor handoff. */
    h40_ui_debug.at = h40_ui_debug.frame_tick;
    h40_ui_debug.playing = 0;
}

u32 replay_video_stage(void) {
    /* Both old queues have drained. The next scene's map setup can run
       while the SVP expands the transport atlas into the idle pixel bank. */
    return transition_art_begin(replay_art_packed, REPLAY_ART_WORDS);
}

void replay_video_open(ReplayView *view, u32 artwork) {
    /* video_pipeline_start holds display off until the world flips.
       Stage the atlas before that flip shows both layers together. */
    u16 mask = interrupt_mask();
    for (u16 bank = 0; bank < 3; ++bank)
        for (u16 ink = 0; ink < 16; ++ink)
            pause_color((bank + 1) * 16 + ink, replay_art_palette[bank][ink]);
    pause_color(16 + UI_OPTIONS_REPLAY_BORDER_INK, UI_OPTIONS_DIALOG_RED);
    pause_color(62, 0x0e0e);
    fifo();
    interrupt_restore(mask);
    transition_art_finish(artwork);
    for (u16 i = 0; i < sizeof(replay_art_blocks) / sizeof(*replay_art_blocks); ++i) {
        const u16 *block = replay_art_blocks[i];
        dma_artwork((u32)ART_DECODE_DRAM + block[1] * 32u, block[0] * 32u, block[2] * 32u);
    }
    u16 pattern[4 * 16];
    /* The authored bank already contains the shared cursor blue at ink 6. */
    pause_cursor_pattern(pattern, 0, 8, REPLAY_CURSOR_INK, 4 * 16);
    vram(REPLAY_CURSOR * 32u);
    pause_words(pattern, 4 * 16);
    vram(REPLAY_CORNER * 32u);
    for (u16 color = 0; color < 2; ++color) {
        u16 ink = color ? 14 : 11;
        for (u16 y = 0; y < 8; ++y) {
            DATA = (y < 2 ? 0x1111 : y < 7 ? 0x1100 : 0) * ink;
            DATA = (y < 2 ? 0x1110 : 0) * ink;
        }
    }
    for (u16 y = 0; y < 8; ++y) {
        DATA = (y == 0 || y == 6) ? 0x8188 : (y < 7 ? 0x8181 : 0x1111);
        DATA = (y == 0 || y == 6) ? 0x8811 : (y < 7 ? 0x1181 : 0x1111);
    }
    u16 cursor[4];
    replay_sprite(cursor, 0, view->input->x, view->input->y, 0xa000 | REPLAY_CURSOR, 0x500);
    if (!view->input->connected) cursor[0] = 0;
    vram(0xfc00);
    pause_words(cursor, 4);
    /* These marks never move. Stage them while the display is off so a
       playing replay has the same refresh and cursor write budgets. */
    for (u16 i = 0; i < REPLAY_CHECKPOINT_SLOTS; ++i)
        view->bookmark_x[i] = replay_seek_x(view->bookmarks[i], view->total);
    vram(0xfc00 + REPLAY_DYNAMIC_SPRITES * 8);
    for (u16 i = 1; i < REPLAY_CHECKPOINT_SLOTS; ++i) {
        u16 mark[4];
        replay_sprite(mark, REPLAY_DYNAMIC_SPRITES + i - 1, view->bookmark_x[i], replay_seek[1] + 1,
                      replay_art_names[replay_art_sprites[1]], 0);
        if (!view->bookmarks[i]) mark[0] = 0;
        pause_words(mark, 4);
    }
    replay_video_draw(view, REPLAY_ALL_ROWS);
}

void replay_video_read_cursor(u16 cursor[4]) {
    pause_read(0xfc00);
    for (u16 i = 0; i < 4; ++i) cursor[i] = DATA;
}

static u16 replay_room(u16 action, const ReplayView *view, u8 rect[4]) {
    for (u16 i = 0; i < sizeof(replay_buttons); ++i) {
        if (replay_buttons[i] != action) continue;
        if (i >= 6 && h40_ui_debug.replay_camera != REPLAY_VIEW_CUSTOM && h40_ui_debug.replay_camera != REPLAY_VIEW_TRACKSIDE)
            return 0;
        for (u16 j = 0; j < 4; ++j) rect[j] = replay_hit[i][j];
        return 1;
    }
    if (action >= REPLAY_UP && action <= REPLAY_LEFT && h40_ui_debug.replay_camera == REPLAY_VIEW_CUSTOM) {
        const u8 *dir = replay_direction[action - REPLAY_UP];
        rect[0] = dir[0]; rect[1] = dir[1];
        rect[2] = dir[0] + dir[2]; rect[3] = dir[1] + dir[3];
        return 1;
    }
    u16 slot = replay_bookmark_slot(action);
    if (action == REPLAY_START || (slot < REPLAY_CHECKPOINT_SLOTS && view->bookmarks[slot])) {
        rect[0] = action == REPLAY_START ? replay_seek[0] + 2 : view->bookmark_x[slot];
        rect[2] = rect[0] + 7;
        rect[1] = replay_seek[1];
        rect[3] = replay_seek[3];
        return 1;
    }
    return 0;
}

static u16 replay_hit_test(u16 action, const u8 rect[4], s16 x, s16 y) {
    if (x < rect[0] || x >= rect[2] || y < rect[1] || y >= rect[3]) return 0;
    if (action < REPLAY_UP || action > REPLAY_LEFT) return 1;
    return (replay_masks[action - REPLAY_UP][y - rect[1]] >> (rect[2] - 1 - x)) & 1;
}

static u16 replay_video_action(ReplayView *view, u16 pressed, const MouseSample *packet) {
    UiInput *input = view->input;
    h40_ui_debug.x = input->x;
    h40_ui_debug.y = input->y;
    h40_ui_debug.connected = input->connected;
    if ((input->pad & PAD_C) &&
        (h40_ui_debug.replay_camera == REPLAY_VIEW_CUSTOM || h40_ui_debug.replay_camera == REPLAY_VIEW_TRACKSIDE)) {
        view->camera_buttons = pressed & (PAD_A | PAD_B | PAD_UP | PAD_DOWN | PAD_LEFT | PAD_RIGHT);
        return view->camera_buttons ? REPLAY_ADJUST_CAMERA : REPLAY_IDLE;
    }
    if ((pressed & (PAD_B | PAD_START)) || (input->clicked & MOUSE_RIGHT))
        return view->playing ? REPLAY_STOP : REPLAY_EXIT;

    u16 hovered = REPLAY_IDLE;
    u8 rect[4];
    if (input->connected && input->y >= REPLAY_ROW * 8 &&
        (packet->dx || packet->dy || input->clicked)) {
        for (u16 i = 0; i < sizeof(replay_buttons); ++i) {
            if (i >= 6 && h40_ui_debug.replay_camera != REPLAY_VIEW_CUSTOM &&
                h40_ui_debug.replay_camera != REPLAY_VIEW_TRACKSIDE) break;
            if (replay_hit_test(replay_buttons[i], replay_hit[i], input->x, input->y))
                hovered = replay_buttons[i];
        }
        if (input->y >= replay_seek[1] && input->y < replay_seek[3]) {
            for (u16 i = 0; i <= REPLAY_CHECKPOINT_SLOTS; ++i) {
                u16 action = i ? replay_bookmark_action(i - 1) : REPLAY_START;
                if (replay_room(action, view, rect) && replay_hit_test(action, rect, input->x, input->y))
                    hovered = action;
            }
        }
        if (h40_ui_debug.replay_camera == REPLAY_VIEW_CUSTOM && input->y >= 186)
            for (u16 action = REPLAY_UP; action <= REPLAY_LEFT; ++action)
                if (replay_room(action, view, rect) && replay_hit_test(action, rect, input->x, input->y))
                    hovered = action;
    }
    if (hovered != REPLAY_IDLE) view->focus = hovered;
    if (input->clicked & MOUSE_LEFT) return hovered;

    s16 dx = !!(pressed & PAD_RIGHT) - !!(pressed & PAD_LEFT);
    s16 dy = !!(pressed & PAD_DOWN) - !!(pressed & PAD_UP);
    if ((dx || dy) && hovered == REPLAY_IDLE) {
        u8 current[4];
        u16 cost = 0xffff;
        if (!replay_room(view->focus, view, current))
            replay_room(REPLAY_PLAY, view, current);
        for (u16 action = 0; action < REPLAY_ACTION_COUNT; ++action) {
            if (!replay_room(action, view, rect)) continue;
            s16 x = rect[0] + rect[2] - current[0] - current[2];
            s16 y = rect[1] + rect[3] - current[1] - current[3];
            s16 along = x * dx + y * dy, across = x * dy - y * dx;
            if (across < 0) across = -across;
            if (along > 0 && 2 * across <= 3 * along && along + 3 * across < cost) {
                cost = along + 3 * across;
                view->focus = action;
            }
        }
    }
    if (pressed & PAD_A) return view->focus;
    return REPLAY_IDLE;
}

u16 replay_video_handoff_pad(UiInput *input) {
    return pause_sample_pad(input);
}

u16 replay_video_handoff_input(ReplayView *view, u16 cursor[4], u16 pressed) {
    MouseSample packet;
    pause_sample_cursor(view->input, &packet, cursor);
    if (!packet.connected && cursor[0]) {
        cursor[0] = 0;
        vram(0xfc00);
        DATA = 0;
    }
    return replay_video_action(view, pressed, &packet);
}

u16 replay_video_input(ReplayView *view) {
    u16 cursor[4];
    replay_video_read_cursor(cursor);
    pause_blank();
    replay_video_refresh(view);
    pause_publish_cursor(view->input, cursor);
    u16 pressed = pause_sample_pad(view->input);
    while ((CTRL & 8) || (W(0xc00008) >> 8) != 0) {}
    return replay_video_handoff_input(view, cursor, pressed);
}

static u16 replay_save_window(u16 status) {
    switch (status) {
    case REPLAY_SAVE_REPLACE: return WINDOW_REPLAY_OVERWRITE;
    case REPLAY_SAVE_OK: return WINDOW_REPLAY_SAVED;
    case REPLAY_SAVE_TRACK_FIRST: return WINDOW_REPLAY_TRACK_FIRST;
    default: return WINDOW_REPLAY_FAILED;
    }
}

static void replay_menu_bottom(const WindowVideo *window, u16 tile, u16 y) {
    u16 link = 0;
    if (tile != 65535) {
        /* Complete the partial tile row with six 32×8 sprites. Transparent
           pixels below the rim leave the original race picture intact. */
        u16 sat[(PAUSE_COLUMNS / 4) * 4];
        tile += window->tile;
        for (u16 i = 0; i < PAUSE_COLUMNS / 4; ++i) {
            u16 *entry = sat + i * 4;
            u16 last = i + 1 == PAUSE_COLUMNS / 4;
            entry[0] = y + 128;
            entry[1] = 0x0c00 | (last ? 0 : REPLAY_SPRITES + i + 1);
            entry[2] = 0xa000 | (tile + (last ? 8 : i ? 4 : 0));
            entry[3] = PAUSE_X + i * 32 + 128;
        }
        vram(0xfc00 + REPLAY_SPRITES * 8);
        pause_words(sat, sizeof(sat) / 2);
        link = REPLAY_SPRITES;
    }
    vram(0xfc00 + (REPLAY_SPRITES - 1) * 8 + 2);
    DATA = link;
}

u16 replay_video_menu(ReplayView *view) {
    static const u8 live[] = {REPLAY_SAVE, REPLAY_PRACTICE, REPLAY_MAIN};
    static const u8 evaluation[] = {REPLAY_SAVE, REPLAY_EVALUATE, REPLAY_PRACTICE, REPLAY_MAIN};
    u16 after_race = view->origin == REPLAY_FROM_EVALUATION;
    u16 saved = view->origin == REPLAY_FROM_OPTIONS;
    const u8 *choices = after_race ? evaluation : live;
    u16 count = after_race ? sizeof(evaluation) : sizeof(live);
    u16 root = after_race ? WINDOW_REPLAY_EVALUATION : WINDOW_REPLAY_ROOT;
    u16 group = root, focus = 0, root_focus = 0, pending = REPLAY_IDLE;
    u16 held = 0, repeat = 0, result = REPLAY_IDLE, footer_focus = 0;
    WindowVideo window;
    u16 cursor[4];
    UiInput *input = view->input;

    /* Replay's palette owns the window inks. The renderer reuploads the
       inactive pixel bank before using it. */
    window_read_back(&window);
    window.white = 8;
    replay_video_read_cursor(cursor);
    pause_menu_blank();
    pause_publish_cursor(input, cursor);
    pause_menu_upload(&window, group, focus, 0);
    replay_menu_bottom(&window, pause_menu_bottoms[group], window_top(group)+(pause_menu_heights[group]&~7));
    view->save_status = REPLAY_SAVE_READY;
    for (;;) {
        u16 previous = group, old_focus = focus, old_footer = footer_focus;
        h40_ui_debug.replay_menu = 1;
        h40_ui_debug.replay_dialog = group - WINDOW_REPLAY_ROOT;
        h40_ui_debug.replay_focus = group == root ? choices[focus] : footer_focus==2;
        h40_ui_debug.save_status = view->save_status;
        while ((CTRL & 8) || (W(0xc00008) >> 8) != 0) {}
        u16 pressed = pause_sample_pad(input);
        MouseSample packet;
        pause_sample_cursor(input, &packet, cursor);
        pressed = editor_direction_repeat(input->pad, pressed, upload_rate, &held, &repeat, 0);
        h40_ui_debug.x = input->x;
        h40_ui_debug.y = input->y;
        h40_ui_debug.connected = input->connected;
        u16 confirm = group == WINDOW_REPLAY_OVERWRITE || group == WINDOW_REPLAY_LEAVE;
        u16 on_root=group==root;
        u16 footer=window_footer_at(input,group,on_root?UI_PROMPT_COUNT:confirm?UI_PROMPT_NO:UI_PROMPT_CLOSE,
                                    on_root?UI_PROMPT_BACK:confirm?UI_PROMPT_YES:UI_PROMPT_COUNT);
        u16 moved=packet.dx||packet.dy||input->clicked;
        s16 row = -1;
        if (input->connected && input->x >= PAUSE_X + UI_OPTIONS_TEXT_X &&
            input->x < PAUSE_X + PAUSE_WIDTH - UI_OPTIONS_TEXT_X) {
            if (group == root) {
                s16 y = input->y - window_top(root) - UI_OPTIONS_FIRST_Y;
                if (y >= 0 && y < count * UI_OPTIONS_ROW) row = y / UI_OPTIONS_ROW;
            }
        }
        if (group == root) {
            if (pressed & PAD_UP) focus = focus ? focus - 1 : count - 1;
            if (pressed & PAD_DOWN) focus = focus + 1 == count ? 0 : focus + 1;
        }
        footer_focus=footer;
        if(row>=0&&moved)focus=row;
        u16 activate=(pressed&(PAD_A|PAD_START))!=0;
        u16 clicked=(input->clicked&MOUSE_LEFT)!=0;
        u16 cancel = (pressed & PAD_B) || (input->clicked & (MOUSE_RIGHT | MOUSE_START)) ||
                     (clicked&&((on_root&&footer==2)||(confirm&&footer==1)));
        u16 accept = activate || (clicked&&(row>=0||footer));

        if (cancel || accept) {
            if (group != root) {
                group = root;
                if (confirm && !cancel) {
                    if (previous == WINDOW_REPLAY_LEAVE) {
                        result = pending;
                        break;
                    }
                    view->save_status = saved ? REPLAY_SAVE_OK : replay_save(1);
                    group = replay_save_window(view->save_status);
                }
                focus = group == root ? root_focus : 0;
            } else if (cancel) {
                break;
            } else {
                u16 selected = choices[focus];
                if (selected == REPLAY_SAVE) {
                    view->save_status = saved ? REPLAY_SAVE_REPLACE : replay_save(0);
                    group = replay_save_window(view->save_status);
                } else if (selected == REPLAY_EVALUATE || saved || replay_current_saved()) {
                    result = selected;
                    break;
                } else {
                    pending = selected;
                    group = WINDOW_REPLAY_LEAVE;
                }
                root_focus = focus;
                focus = 0;
            }
        }
        if (group != previous) {
            footer_focus=0;
            pause_menu_blank();
            pause_publish_cursor(input, cursor);
            pause_menu_upload(&window, group, focus, 0);
            replay_menu_bottom(&window, pause_menu_bottoms[group], window_top(group)+(pause_menu_heights[group]&~7));
        } else {
            if(focus!=old_focus||old_footer!=footer_focus)
                pause_tilemap(&window,pause_menu_variant(group,focus,footer_focus),
                              pause_menu_variant(group,old_focus,old_footer));
            pause_blank();
            pause_publish_cursor(input, cursor);
        }
    }
    pause_menu_blank();
    pause_publish_cursor(input, cursor);
    replay_menu_bottom(&window, 65535, 0);
    window_restore_names(&window);
    h40_ui_debug.replay_menu = 0;
    h40_ui_debug.replay_dialog = 0;
    return result;
}
