/* Plain H32 tile menu. All producers are drained before entering this module.
   Initial font/map setup happens with display disabled; selection changes
   prepare shadow names in active display and DMA them during VBlank. */
#include "menu.h"
#include "genesis.h"
#include "pad.h"
#include "video_mode.h"
#include "menu_font.h"
#include "audio.h"
#include "mouse.h"
#include "ui_input.h"
#include "ui_pointer.h"
#include "editor.h"
#include "editor_renderer.h"
#include "editor_track.h"
u16 menu_track_index, menu_car_index = 9, menu_column, menu_active, menu_generation;
#include "menu_tracks.inc"
static UiInput menu_input;
static u16 menu_visible,menu_dirty_first,menu_dirty_last;
static void address(u16 location) {
    L(0xc00004) = 0x40000000UL | ((u32)(location & 0x3fff) << 16) | (location >> 14);
}
static void blank_start(void) {
    /* Status VBlank can remain set with display disabled. V=176 is a
       physically active, non-aliased line on both regions; then wait for 224. */
    while ((W(0xc00008) >> 8) != 176) {}
    while ((W(0xc00008) >> 8) != 224) {}
}
void menu_video_start(void) {
    blank_start();
    video_init();
}
static void text(u16 x,u16 y,const char *s,u16 palette) {
    u16 at=(y+4)*64+x,begin=at;
    if(!menu_visible)address(0xc000+at*2);
    while(*s&&x++<32) {
        u16 c=(u8)*s++;if(c>='a'&&c<='z')c-=32;
        u16 name=(c>=32&&c<96?c-31:1)|(palette<<13);
        editor_shadow()[at++]=name;if(!menu_visible)DATA=name;
    }
    if(begin<menu_dirty_first)menu_dirty_first=begin;if(at>menu_dirty_last)menu_dirty_last=at;
}
static void track_row(u16 i);
static void draw(void) {
    text(7,0,"STUNTS / SVP",0);
    text(1,2,"TRACK",menu_column == 0 ? 2 : 0);
    text(13,2,"CAR",menu_column == 1 ? 2 : 0);
    for(u16 i=0;i<MENU_TRACK_ROWS;i++)track_row(menu_track_first+i);
    for (u16 i = 0; i < MENU_CAR_COUNT; i++) {
        text(12,i+3,i == menu_car_index ? ">" : " ",menu_column == 1 ? 2 : 1);
        text(13,i+3,menu_car_label(i),i == menu_car_index ? 1 : 0);
    }
    text(0,14,menu_track_error?"INVALID TRACK":"             ",1);
    text(0,15,"                                ",0);
    text(0,15,menu_car_name(menu_car_index),1);
    if (menu_input.connected) text(2,21,"CLICK:SELECT DOUBLE:DRIVE",0);
    else text(2,21,"                        ",0);
    text(0,16,"LEFT/RIGHT: TRACK OR CAR",0);
    text(0,17,"UP/DOWN: SELECT",0);
    text(0,18,"A OR START: DRIVE",1);
    text(0,19,"C:EDITOR  START:RACE MENU",0);
    text(0,20,"C: CAMERA  UP/DOWN: GEARS",0);
    MARK(61);
}
static void menu_extra_update(void) {}
static void track_row(u16 i) {
    if(i<menu_track_first || i>=menu_track_first+MENU_TRACK_ROWS)return;
    u16 row=i-menu_track_first+3;
    text(0,row,i==menu_track_selection?">":" ",menu_column==0?2:1);
    text(1,row,"           ",0);
    if(i<menu_track_count())text(1,row,menu_list_track_name(i),i==menu_track_selection?1:0);
}
static void car_row(u16 i) {
    text(12,i+3,i==menu_car_index?">":" ",menu_column==1?2:1);
    text(13,i+3,menu_car_label(i),i==menu_car_index?1:0);
}
static void update_selection(u16 track,u16 first,u16 car,u16 column,u16 connection) {

    if(column!=menu_column) {
        text(1,2,"TRACK",menu_column==0?2:0);text(13,2,"CAR",menu_column==1?2:0);
    }
    if(first!=menu_track_first)for(u16 i=0;i<MENU_TRACK_ROWS;i++)track_row(menu_track_first+i);
    else if(track!=menu_track_selection||column!=menu_column){track_row(track);if(track!=menu_track_selection)track_row(menu_track_selection);}
    if(track!=menu_track_selection)text(0,14,"             ",0);
    if(car!=menu_car_index||column!=menu_column){car_row(car);if(car!=menu_car_index)car_row(menu_car_index);}
    if(car!=menu_car_index){text(0,15,"                                ",0);text(0,15,menu_car_name(menu_car_index),1);}
    if(connection)text(2,21,menu_input.connected?"CLICK:SELECT DOUBLE:DRIVE":"                        ",0);
    menu_extra_update();META[0]=menu_track_selection;META[1]=menu_car_index;MARK(61);
    editor_menu_commit(menu_dirty_first,menu_dirty_last-menu_dirty_first);
}
static u16 mouse_select(u16 *changed) {
    s16 x = menu_input.x, y = menu_input.y;
    if (!(menu_input.clicked & (MOUSE_LEFT | MOUSE_RIGHT))) return 0;
#ifdef MENU_HAS_OPPONENT
    if (y >= 160 && y < 168 && x >= 8 && x < 240) {
        menu_column = 2;
        menu_opponent_index = (menu_opponent_index +
            ((menu_input.clicked & MOUSE_LEFT) ? 1 : 5)) % 6;
        *changed = 1;
        return 0;
    }
#endif
    if (!(menu_input.clicked & MOUSE_LEFT) || y < 56) return 0;
    u16 row = (y - 56) / 8;
    if (x >= 8 && x < 96 && row < MENU_TRACK_ROWS && row+menu_track_first < menu_track_count()) {
        menu_column = 0; menu_track_selection = row+menu_track_first;
        menu_tracks_selected();
    } else if (x >= 104 && x < 240 && row < MENU_CAR_COUNT) {
        menu_column = 1; menu_car_index = row;
    } else return 0;
    *changed = 1;
    return menu_input.double_click;
}
void menu_choose(void) {
    u16 edited=0;
restart:
    menu_visible=0;
#ifdef PLAY_AUDIO
    audio_mute();
#endif
    __asm__ volatile("move.w #0x2700,%%sr" ::: "memory", "cc");
    CTRL = 0x8104; /* Display, VINT and DMA off; the old uploader is drained. */
    menu_tracks_refresh(edited);edited=0;
    ui_input_reset(&menu_input, 256, 224);
    mouse_init();
    blank_start();
    CTRL = 0x8004;
    CTRL = 0x8a00;
    CTRL = VIDEO_MODE_H32;
    CTRL = 0x8230;
    CTRL = 0x8300;
    CTRL = 0x8405;
    CTRL = 0x857e;
    CTRL = 0x8700;
    CTRL = 0x8b00;
    CTRL = 0x8d38;
    CTRL = 0x9011;
    CTRL = 0x8f02;
    CTRL = 0x9100;
    CTRL = 0x9200;
    L(0xc00004) = 0x40000010;
    for (u16 i = 0; i < 40; i++) DATA = 0;
    address(0xe000);
    DATA = 0; DATA = 0;
    address(0);
    for (u16 i = 0; i < 16; i++) DATA = 0;
    for (u16 i = 0; i < sizeof(menu_font)/sizeof(menu_font[0]); i++) DATA = menu_font[i];
    address(0xa000);
    for (u16 i = 0; i < 8192; i++) DATA = 0; /* Blank both 64x64 planes. */
    address(0xfc00);
    for (u16 i = 0; i < 256; i++) DATA = 0;
    for (u16 p = 0; p < 3; p++) {
        L(0xc00004) = 0xc0000000UL | ((u32)(p * 32) << 16);
        DATA = 0x0200;
        DATA = p == 1 ? 0x00ee : p == 2 ? 0x00e0 : 0x0eee;
    }
    ui_pointer_load(96, 0xfc00, 0);
    menu_active = 1;
    menu_generation++;
    META[0] = menu_track_selection;
    META[1] = menu_car_index;
    MARK(60);
    for(u16 i=0;i<2048;i++)editor_shadow()[i]=0;
    draw();
    blank_start();
    CTRL = 0x8144;menu_visible=1; /* H32; changed names are DMA committed in VBlank. */
    while (pad_read() & (PAD_A | PAD_START)) {}
    u16 previous = 0, held = 0, repeat = 0;
    for (;;) {
        while(CTRL&8){}
        menu_dirty_first=2048;menu_dirty_last=0;
        u16 old_track=menu_track_selection,old_first=menu_track_first,old_car=menu_car_index,old_column=menu_column;
        u16 pad = pad_read(), pressed = pad & ~previous;
        MouseSample mouse;
        u16 was_connected = menu_input.connected, changed = 0;
        mouse_poll(&mouse);
        ui_input_update(&menu_input, pad, &mouse);
        if (was_connected != menu_input.connected) changed = 1;
        if (mouse_select(&changed)) pressed |= PAD_A;
        if ((pressed & PAD_C) || ((menu_input.clicked & MOUSE_LEFT) &&
            menu_input.x >= 0 && menu_input.x < 64 && menu_input.y >= 184 && menu_input.y < 192)) {
            while((W(0xc00008)>>8)!=224){}
            CTRL = 0x8104;
            ui_pointer_show(0, 0, 0);
            if(!menu_tracks_activate(0))goto restart;
            editor_run(menu_track_index);edited=1;
            goto restart;
        }
        u16 line = W(0xc00008) >> 8;
        if (line >= 224 && line <= 248)
            ui_pointer_show(menu_input.x, menu_input.y, menu_input.connected);
        previous = pad;
        u16 directions = pad & (PAD_UP | PAD_DOWN | PAD_LEFT | PAD_RIGHT);
        if (directions && directions == held) {
            if (++repeat >= 18) { pressed |= directions; repeat = 13; }
        } else repeat = 0;
        held = directions;
        if (pressed & (PAD_A | PAD_START)) {
            while((W(0xc00008)>>8)!=224){}
            CTRL = 0x8104;
            ui_pointer_show(0, 0, 0);
            if(!menu_tracks_activate(1))goto restart;
            menu_active = 0;
            META[0] = menu_track_selection;
            META[1] = menu_car_index;
            MARK(62);
            return;
        }
        if (pressed & PAD_LEFT) { menu_column = 0; changed = 1; }
        if (pressed & PAD_RIGHT) { menu_column = 1; changed = 1; }
        u16 *selection = menu_column ? &menu_car_index : &menu_track_selection;
        u16 count = menu_column ? MENU_CAR_COUNT : menu_track_count();
        if (pressed & PAD_UP) { *selection = *selection ? *selection - 1 : count - 1; changed = 1; }
        if (pressed & PAD_DOWN) { *selection = *selection + 1 == count ? 0 : *selection + 1; changed = 1; }
        if (selection == &menu_track_selection && (pressed & (PAD_UP | PAD_DOWN))) menu_tracks_selected();
        if (changed) {
            update_selection(old_track,old_first,old_car,old_column,was_connected!=menu_input.connected);
        } else {while((W(0xc00008)>>8)!=224){}}
        ui_pointer_show(menu_input.x,menu_input.y,menu_input.connected);
    }
}
