/* Menu indices include SRAM tracks; simulation indices always address ROM.
   Reuse the editor's store and working map, never a second route workspace. */
u16 menu_track_selection,menu_track_first;
static u16 menu_working_track,menu_track_error;
static u16 menu_track_draft(void) {
    return menu_working_track && (editor.dirty || editor.saved_slot<0 ||
        editor.saved_slot>=SAVE_SLOTS || editor_store.slots[editor.saved_slot].state!=SAVE_TRACK);
}
static u16 menu_track_count(void) {
    u16 n=MENU_TRACK_COUNT;
    for(u16 i=0;i<SAVE_SLOTS;i++)if(editor_store.slots[i].state==SAVE_TRACK)n++;
    return n+menu_track_draft();
}
static s16 menu_track_slot(u16 index) {
    if(index<MENU_TRACK_COUNT)return -1;
    index-=MENU_TRACK_COUNT;
    for(u16 i=0;i<SAVE_SLOTS;i++)if(editor_store.slots[i].state==SAVE_TRACK) {
        if(!index)return i;index--;
    }
    return -1;
}
static const char *menu_list_track_name(u16 index) {
    if(index<MENU_TRACK_COUNT)return menu_track_name(index);
    s16 slot=menu_track_slot(index);
    return slot>=0?editor_store.slots[slot].name:menu_track_draft()&&index+1==menu_track_count()?editor.name:"";
}
static void menu_tracks_scroll(void) {
    if(menu_track_selection<menu_track_first)menu_track_first=menu_track_selection;
    if(menu_track_selection>=menu_track_first+MENU_TRACK_ROWS)menu_track_first=menu_track_selection-MENU_TRACK_ROWS+1;
    if(menu_track_first+MENU_TRACK_ROWS>menu_track_count())
        menu_track_first=menu_track_count()>MENU_TRACK_ROWS?menu_track_count()-MENU_TRACK_ROWS:0;
}
static void menu_tracks_refresh(u16 edited) {
    editor_save_refresh();
    if(edited) {
        menu_working_track=1;menu_track_selection=MENU_TRACK_COUNT;
        if(menu_track_draft())menu_track_selection=menu_track_count()-1;
        else for(u16 i=MENU_TRACK_COUNT;i<menu_track_count();i++)
            if(menu_track_slot(i)==editor.saved_slot){menu_track_selection=i;break;}
    }
    if(menu_track_selection>=menu_track_count())menu_track_selection=0;
    menu_tracks_scroll();
}
static void menu_tracks_selected(void) {
    if(menu_track_selection<MENU_TRACK_COUNT)menu_track_index=menu_track_selection;
    menu_track_error=0;menu_tracks_scroll();
}
static u16 menu_tracks_activate(u16 validate) {
    if(menu_track_selection<MENU_TRACK_COUNT) {
        menu_track_index=menu_track_selection;menu_working_track=editor_custom_active=0;return 1;
    }
    s16 slot=menu_track_slot(menu_track_selection);
    if(slot>=0) {
        if(!(menu_working_track && editor.saved_slot==slot && !editor.dirty)) {
            if(!save_track_read(&editor_store,slot,editor.track)){menu_track_error=1;return 0;}
            editor_begin(&editor,&editor_store,editor.track,editor_store.slots[slot].name);
            editor.saved_slot=editor.entry_slot=slot;
        }
        /* Original initialization supplies car/profile defaults. The runtime
           compiler replaces all mutable track and route data afterwards. */
        editor_custom_stock=0;menu_working_track=1;
    } else if(!menu_track_draft() || menu_track_selection+1!=menu_track_count()) {
        menu_track_error=1;return 0;
    }
    menu_track_index=editor_custom_stock<MENU_TRACK_COUNT?editor_custom_stock:0;
    editor_custom_active=1;
    if(validate && editor_track_validate()){menu_track_error=1;return 0;}
    return 1;
}
