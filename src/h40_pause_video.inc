/* Included by the H40 cartridge's H32 gameplay video adapter. */
#include "h40_replay.h"
#include "menu_state.h"
#include "pad.h"
#include "simulation/simulation.h"

#include "editor.h"
#include "editor_assets.h"
#define PAUSE_SHARED_CURSOR (*(const PauseCursorLink *)H40_PAUSE_CURSOR_LINK)
/* The scene palette supplies white and the two accent slots. The cockpit
   palettes, including the dedicated steering-dot blue, stay on their banks. */
enum { PAUSE_CURSOR_WHITE = 4, PAUSE_CURSOR_BLUE = 7 };
enum {
    PAUSE_ROW_RESTART, PAUSE_ROW_CAMERA, PAUSE_ROW_REPLAY, PAUSE_ROW_MAIN, PAUSE_COUNT,
    PAUSE_CAMERA_COUNT = 3,
    PAUSE_WIDTH = UI_OPTIONS_PANEL_WIDTH,
    PAUSE_HEIGHT = (UI_OPTIONS_PADDING + (PAUSE_COUNT+1) * UI_OPTIONS_ROW + 15) & ~15,
    PAUSE_X = (256 - PAUSE_WIDTH) / 2, PAUSE_Y = (224 - PAUSE_HEIGHT) / 2,
    PAUSE_COLUMNS = PAUSE_WIDTH / 8, PAUSE_ROWS = PAUSE_HEIGHT / 8,
    PAUSE_MENU_CURSOR = PAUSE_MENU_ART_TILES, PAUSE_MENU_TILES = PAUSE_MENU_CURSOR + 4
};
typedef struct {
    u16 names[PAUSE_ROWS][PAUSE_COLUMNS];
    u16 tile, map, white;
} WindowVideo;

typedef struct {
    WindowVideo window;
    u16 patterns[PAUSE_MENU_TILES * 16];
    u16 sprites[40 * 4];
    u16 colors[5];
    u16 cursor[4];
} PauseVideo;

/* The displayed half of Plane A uses its own raster patterns. The first
   patterns of the other half can be borrowed while the renderer is drained. */

static void pause_read(u16 address) {
    L(0xc00004) = ((u32)(address & 0x3fff) << 16) | (address >> 14);
}

static void pause_blank(void) {
    u16 line;
    do {
        line = W(0xc00008) >> 8;
    } while (line < 224 || line > 226 || !(CTRL & 8));
}

static void pause_words(const u16 *words, u16 count) {
    volatile u16 *port = (volatile u16 *)0xc00000UL;
    --count;
    __asm__ volatile("1: move.w (%0)+,(%1)\n dbra %2,1b"
                     : "+a"(words), "+a"(port), "+d"(count) :: "memory", "cc");
}

static void pause_color(u16 index, u16 value) {
    L(0xc00004) = 0xc0000000UL | ((u32)index << 17);
    DATA = value;
}

static u16 pause_read_color(u16 index) {
    L(0xc00004) = 0x00000020UL | ((u32)index << 17);
    return DATA & 0x0eee;
}

static void pause_cursor_pattern(u16 *pattern, u16 tile, u16 white, u16 accent, u16 words) {
    const u16 *source = PAUSE_SHARED_CURSOR.patterns + tile * 16;
    for (u16 word = 0; word < words; ++word) {
        u16 result = 0, pixels = source[word];
        for (u16 x = 0; x < 4; ++x) {
            u16 ink = pixels >> 12;
            result = (result << 4) | (ink == 2 ? white : ink == 3 ? accent : 0);
            pixels <<= 4;
        }
        pattern[word] = result;
    }
}

static u16 replay_available(void) {
    return replay_record_count() != 0 || replay_practice_active();
}

/* On PAL the vertical counter can repeat these lines later in blanking. */
static void pause_menu_blank(void) {
    while (CTRL & 8) {}
    pause_blank();
}

static void pause_tilemap(WindowVideo *video, u16 variant, u16 previous) {
    u16 base = 0x8000 + video->tile;
    for (u16 y = 0; y < PAUSE_ROWS; ++y) {
        u16 row_id = pause_menu_rows[variant][y];
        if (previous != 65535 && row_id == pause_menu_rows[previous][y]) continue;
        const u16 *names = pause_menu_names[row_id];
        u16 first = 0, end = PAUSE_COLUMNS;
        if (previous != 65535) {
            const u16 *old = pause_menu_names[pause_menu_rows[previous][y]];
            while (first < end && names[first] == old[first]) ++first;
            while (end > first && names[end - 1] == old[end - 1]) --end;
        }
        if (first == end) continue;
        vram(video->map + y * 128 + first * 2);
        if (names[0] == 65535) {
            pause_words(video->names[y] + first, end - first);
        } else {
            u16 row[PAUSE_COLUMNS];
            for (u16 x = first; x < end; ++x) row[x] = base + names[x];
            pause_words(row + first, end - first);
        }
    }
}

static void pause_sprites(PauseVideo *video, const UiInput *input, u16 restore) {
    u16 sat[(1 + RACE_HUD_SPRITES) * 4];
    if (!restore) {
        sat[0] = input->connected ? input->y + 128 : 0;
        sat[1] = cockpit_active ? 0x501 : 0x500;
        sat[2] = 0x8000 | (video->window.tile + PAUSE_MENU_CURSOR);
        sat[3] = input->x + 128;
        for (u16 i = 0; cockpit_active && i < RACE_HUD_FIRST; ++i) {
            const u16 *original = video->sprites + i * 4;
            u16 *sprite = sat + (i + 1) * 4;
            u16 shape = original[1], next = shape & 127;
            s16 x = (original[3] & 511) - 128;
            s16 y = (original[0] & 511) - 128;
            u16 width = 8 + ((shape >> 8) & 12) * 2;
            u16 height = 8 + ((shape >> 8) & 3) * 8;
            sprite[0] = original[0];
            sprite[1] = (shape & ~127) | (next && next < RACE_HUD_FIRST ? next + 1 : 0);
            sprite[2] = original[2];
            sprite[3] = original[3];
            /* The panel's priority must cover any raised dashboard sprites.
               Their low-priority pixels still show outside the panel. */
            if (x < PAUSE_X + PAUSE_WIDTH && x + width > PAUSE_X &&
                y < PAUSE_Y + PAUSE_HEIGHT && y + height > PAUSE_Y)
                sprite[2] &= 0x7fff;
        }
    }
    if (!restore) for (u16 i = 0; i < 4; ++i) video->cursor[i] = sat[i];
    vram(0xfc00);
    if (restore) pause_words(video->sprites, RACE_HUD_SPRITES*4);
    else pause_words(sat, cockpit_active ? (1 + RACE_HUD_FIRST) * 4 : 4);
}

static u16 pause_sample_pad(UiInput *input) {
    MouseSample idle = {0, 0, input->buttons, input->connected, 0};
    ui_input_update(input, pad_read(), &idle);
    return input->pressed;
}

static void pause_sample_cursor(UiInput *input, MouseSample *packet, u16 cursor[4]) {
    /* The packet, filter and early-active SAT writer are shared with H40. */
    PAUSE_SHARED_CURSOR.poll(packet, input, cursor, 0x7c000003UL);
    PAUSE_SHARED_CURSOR.update(input, packet);
    if (packet->connected) {
        menu_state.cursor_x = input->x;
        menu_state.cursor_y = input->y;
    }
}

/* The early-active mouse writer can miss its SAT deadline. On a frozen
   menu the next VBlank can safely publish the latest input position. */
static void pause_publish_cursor(const UiInput *input, u16 cursor[4]) {
    u16 y = input->connected ? input->y + 128 : 0;
    u16 x = input->x + 128;
    if (cursor[0] == y && cursor[3] == x) return;
    cursor[0] = y;
    cursor[3] = x;
    vram(0xfc00);
    pause_words(cursor, 4);
}

static u16 pause_input(PauseVideo *video, UiInput *input, MouseSample *packet) {
    while ((CTRL & 8) || (W(0xc00008) >> 8) != 0) {}
    u16 pressed = pause_sample_pad(input);
    pause_sample_cursor(input, packet, video->cursor);
    return pressed;
}

static u16 pause_enabled(u16 page, u16 item) {
    return page ? item != 0 || h40_dashboard_layout(menu_car_index) : item != PAUSE_ROW_REPLAY || replay_available();
}

static u16 pause_menu_group(u16 page) {
    return page ? WINDOW_PAUSE_CAMERA + !h40_dashboard_layout(menu_car_index)
                : WINDOW_PAUSE_ROOT + !replay_available();
}

static u16 pause_menu_variant(u16 group, u16 focus, u16 hover) {
    u16 offset=group<WINDOW_REPLAY_OVERWRITE ? focus*2+(hover!=0) : hover;
    return pause_menu_first[group]+offset;
}

static u16 window_top(u16 group) {
    return PAUSE_Y + ((PAUSE_HEIGHT-pause_menu_heights[group])/16)*8;
}
static u16 window_footer_at(const UiInput *input,u16 group,u16 first,u16 second) {
    if(!input->connected)return 0;
    u16 x=PAUSE_X+UI_OPTIONS_TEXT_X;
    u16 y=window_top(group)+pause_menu_heights[group]-UI_OPTIONS_FOOTER_INSET;
    UiPrompt buttons[2];
    u16 count=0;
    if(first!=UI_PROMPT_COUNT)buttons[count++]=ui_prompt(x,y,first,1);
    if(second!=UI_PROMPT_COUNT)buttons[count++]=ui_prompt(x+UI_OPTIONS_FOOTER_SECOND_X,y,second,2);
    return ui_prompt_at(buttons,count,input->x,input->y);
}

static void pause_menu_upload(WindowVideo *video, u16 group, u16 focus, u16 hover) {
    const u16 *span = pause_menu_spans[group];
    dma((u32)(pause_menu_tiles + span[video->white == 13]), video->tile * 32, span[2]);
    pause_tilemap(video, pause_menu_variant(group, focus, hover), 65535);
}

static void window_read_back(WindowVideo *video) {
    video->tile = pause_display_bank ? 0 : 640;
    video->map = 0xc000 + (PAUSE_Y / 8) * 128 + (pause_display_bank ? 64 : 0) + (PAUSE_X / 8) * 2;
    for (u16 y = 0; y < PAUSE_ROWS; ++y) {
        pause_read(video->map + y * 128);
        for (u16 x = 0; x < PAUSE_COLUMNS; ++x) video->names[y][x] = DATA;
    }
}

static void window_restore_names(WindowVideo *video) {
    for (u16 y = 0; y < PAUSE_ROWS; ++y) {
        vram(video->map + y * 128);
        pause_words(video->names[y], PAUSE_COLUMNS);
    }
}

static void pause_menu_begin(PauseVideo *video, const PauseInput *menu) {
    u16 cursor[4 * 16];
    WindowVideo *window = &video->window;
    window_read_back(window);
    pause_read(window->tile * 32);
    for (u16 i = 0; i < PAUSE_MENU_TILES * 16; ++i) video->patterns[i] = DATA;
    pause_read(0xfc00);
    for (u16 i = 0; i < RACE_HUD_SPRITES * 4; ++i) video->sprites[i] = DATA;
    video->window.white = cockpit_active && pause_read_color(29) == 0x0eee ? 13 : 15;
    video->colors[0] = pause_read_color(17);
    video->colors[1] = pause_read_color(16 + video->window.white);
    video->colors[2] = pause_read_color(UI_OPTIONS_PAUSE_BORDER_INK);
    video->colors[3] = pause_read_color(18);
    video->colors[4] = pause_read_color(PAUSE_CURSOR_BLUE);
    pause_cursor_pattern(cursor, 0, PAUSE_CURSOR_WHITE, PAUSE_CURSOR_BLUE, 4 * 16);
    vram((video->window.tile + PAUSE_MENU_CURSOR) * 32);
    pause_words(cursor, 4 * 16);
    pause_menu_blank();
    pause_color(17, 0);
    if (!cockpit_active) pause_color(18, 0x0888);
    if (!cockpit_active || video->colors[1] < 0x0ccc)
        pause_color(16 + video->window.white, 0x0eee);
    pause_color(UI_OPTIONS_PAUSE_BORDER_INK, UI_OPTIONS_DIALOG_RED);
    pause_color(PAUSE_CURSOR_BLUE, PAUSE_SHARED_CURSOR.blue);
    pause_menu_upload(window, pause_menu_group(menu->camera_page), menu->focus, 0);
    pause_sprites(video, &menu->input, 0);
}

static void pause_menu_end(PauseVideo *video, const UiInput *input) {
    pause_menu_blank();
    window_restore_names(&video->window);
    pause_sprites(video, input, 1);
    pause_color(17, video->colors[0]);
    pause_color(16 + video->window.white, video->colors[1]);
    pause_color(UI_OPTIONS_PAUSE_BORDER_INK, video->colors[2]);
    pause_color(PAUSE_CURSOR_BLUE, video->colors[4]);
    pause_color(18, video->colors[3]);

    /* The race name table is visible again. Restore the inactive patterns
       before returning them to the renderer. */
    vram(video->window.tile * 32);
    pause_words(video->patterns, PAUSE_MENU_TILES * 16);
    fifo();
}

u16 h40_pause_menu(PauseInput *menu) {
    PauseVideo video;
    h40_ui_debug.active = 1;
    h40_ui_debug.tick = simulation_frame();
    h40_ui_debug.bank = pause_display_bank;
    pause_menu_begin(&video, menu);
    u16 action, held = 0, repeat = 0, footer_focus = 0;
    for (;;) {
        h40_ui_debug.page = menu->camera_page ? 2 : 1;
        h40_ui_debug.focus = menu->focus;
        h40_ui_debug.camera = h40_camera;
        h40_ui_debug.x = menu->input.x;
        h40_ui_debug.y = menu->input.y;
        h40_ui_debug.connected = menu->input.connected;
        MouseSample packet;
        u16 pressed = pause_input(&video, &menu->input, &packet);
        pressed = editor_direction_repeat(menu->input.pad, pressed, upload_rate, &held, &repeat, 0);
        u16 focus = menu->focus, page = menu->camera_page;
        u16 count = page ? PAUSE_CAMERA_COUNT : PAUSE_COUNT;
        u16 group = pause_menu_group(page);
        u16 old_footer = footer_focus;
        u16 footer = window_footer_at(&menu->input,group,UI_PROMPT_COUNT,page?UI_PROMPT_BACK:UI_PROMPT_RESUME);
        footer_focus=footer;
        if (pressed & (PAD_UP | PAD_DOWN)) {
            u16 delta = (pressed & PAD_UP) ? count - 1 : 1;
            do { menu->focus = (menu->focus + delta) % count; }
            while (!pause_enabled(page, menu->focus));
        }
        s16 mouse_y = menu->input.y - window_top(group) - UI_OPTIONS_FIRST_Y;
        u16 row = (u16)mouse_y / UI_OPTIONS_ROW;
        u16 hovered = menu->input.connected && mouse_y >= 0 && row < count &&
                      menu->input.x >= PAUSE_X + UI_OPTIONS_TEXT_X &&
                      menu->input.x < PAUSE_X + PAUSE_WIDTH - UI_OPTIONS_TEXT_X &&
                      pause_enabled(page, row);
        if (hovered && (packet.dx || packet.dy || menu->input.clicked))
            menu->focus = row;
        u16 activate = (pressed & (PAD_A | PAD_START))!=0;
        u16 accept = activate ||
                     (hovered && (menu->input.clicked & MOUSE_LEFT));
        if ((footer==2&&(menu->input.clicked&MOUSE_LEFT)) || (pressed & PAD_B) ||
            (menu->input.clicked & (MOUSE_RIGHT | MOUSE_START))) {
            if (!page) {
                action = PAUSE_CONTINUE;
                break;
            }
            menu->camera_page = 0;
            menu->focus = PAUSE_ROW_CAMERA;
        } else if (accept) {
            if (page) {
                u16 camera = PAUSE_DASHBOARD - menu->focus;
                if (camera != h40_camera) {
                    h40_camera = camera;
                    action = PAUSE_CAMERA;
                    break;
                }
            } else if (menu->focus == PAUSE_ROW_CAMERA) {
                menu->camera_page = 1;
                menu->focus = PAUSE_DASHBOARD - h40_camera;
                if(!pause_enabled(1,menu->focus))menu->focus=PAUSE_DASHBOARD-PAUSE_HOOD;
            } else {
                action = menu->focus == PAUSE_ROW_MAIN ? PAUSE_MAIN :
                         menu->focus == PAUSE_ROW_REPLAY ? PAUSE_REPLAY : PAUSE_RESTART;
                break;
            }
        }
        if (page != menu->camera_page) {
            footer_focus=0;
            pause_menu_blank();
            pause_publish_cursor(&menu->input, video.cursor);
            pause_menu_upload(&video.window, pause_menu_group(menu->camera_page), menu->focus, 0);
        } else {
            if (focus != menu->focus||old_footer!=footer_focus) {
                /* Input and cursor polling happen near line zero. The panel
                   starts lower down, leaving time for the changed names. */
                pause_tilemap(&video.window, pause_menu_variant(group, menu->focus, footer_focus),
                              pause_menu_variant(group, focus, old_footer));
            }
            pause_blank();
            pause_publish_cursor(&menu->input, video.cursor);
        }
    }
    h40_ui_debug.page = 0;
    pause_menu_end(&video, &menu->input);
    h40_ui_debug.active = 0;
    return action;
}
