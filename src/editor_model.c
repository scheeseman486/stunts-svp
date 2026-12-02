#include "ui_scrollbar.h"
#include "editor.h"
#include "editor_name_layout.h"
#include "editor_assets.h"
#include "pad.h"
#include "mouse.h"
#ifdef H40_OPTIONS
#include "editor_track.h"
#include "editor_renderer.h"
extern u16 replay_saved_available(void);
#endif
static const char alphabet[]=" ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";
static u16 index_at(u16 x,u16 y) { return (29-y)*30+x; }
u16 editor_picker_owner(u16 page,u16 x,u16 y,u16 *ox,u16 *oy) {
    u16 id=editor_picker[page][y*6+x];*ox=x;*oy=y;
    if(page==10)return id;
    /* Match the DOS atlas composition order, including continuation cells. */
    for(u16 r=y?y-1:0;r<=y;r++)for(u16 c=x?x-1:0;c<=x;c++) {
        u16 part=editor_picker[page][r*6+c];if(!part||part>=186)continue;
        u16 m=editor_multi[part];
        if(x<=c+!!(m&2)&&y<=r+!!(m&1)){id=part;*ox=c;*oy=r;}
    }
    return id;
}
u16 editor_owner(const u8 *t,u16 x,u16 y,u16 *ox,u16 *oy) {
    u16 id=t[index_at(x,y)];*ox=x;*oy=y;
    if(id>=253) {
        if((id==253||id==255)&&x)*ox=x-1;
        if((id==253||id==254)&&y)*oy=y-1;
        id=t[index_at(*ox,*oy)];
        if(id>=186)return 0;
        u16 multi=editor_multi[id];
        if(*ox+(!!(multi&2))<x||*oy+(!!(multi&1))<y)return 0;
    }
    return id<186?id:0;
}
static void dirty_rect(Editor *e,u16 x,u16 y,u16 w,u16 h) {
    if(x<e->dirty_left)e->dirty_left=x;if(y<e->dirty_top)e->dirty_top=y;
    if(x+w>e->dirty_right)e->dirty_right=x+w;if(y+h>e->dirty_bottom)e->dirty_bottom=y+h;
}
static void clear_object(Editor *e,u16 x,u16 y) {
    u8 *t=e->track;u16 ox,oy,id=editor_owner(t,x,y,&ox,&oy),multi=editor_multi[id];
    dirty_rect(e,ox,oy,1+!!(multi&2),1+!!(multi&1));
    for(u16 r=oy;r<=oy+(!!(multi&1))&&r<30;r++)
        for(u16 c=ox;c<=ox+(!!(multi&2))&&c<30;c++)t[index_at(c,r)]=0;
}
/* DOS menu_track_editor_map.c: flat/high ground accept every piece, water
   accepts raised roads, bridges and ships, and slopes use subst_hillroad_track.
   Check the complete footprint before changing or removing any owner. */
static u16 terrain_error(u16 id,u16 terrain) {
    if(!id||terrain==0||terrain==6)return ED_PLACE_OK;
    if(terrain>=1&&terrain<=5)
        return ((id>=34&&id<=35)||(id>=103&&id<=108)||(id>=171&&id<=174))?ED_PLACE_OK:ED_PLACE_WATER;
    if(terrain>=7&&terrain<=10)return editor_hillroads[terrain-7][id]?ED_PLACE_OK:ED_PLACE_SLOPE;
    return ED_PLACE_TERRAIN;
}
static u16 reject(Editor *e,u16 error) {e->placement_error=error;e->redraw=1;return 0;}
u16 editor_place(Editor *e,u16 erase) {
    e->placement_error=ED_PLACE_OK;
    if(e->column>=30||e->row>=30)return reject(e,ED_PLACE_EDGE);
    if(e->terrain) {
        u16 at=901+e->row*30+e->column;u8 value=erase?0:e->selected;
        if(value>=19||e->track[at]==value)return 0;
        u16 ox,oy,id=editor_owner(e->track,e->column,e->row,&ox,&oy),error=terrain_error(id,value);
        if(error)return reject(e,error);
        e->track[at]=value;
        dirty_rect(e,e->column,e->row,1,1);
    } else {
        u16 id=erase?0:e->selected;if(id>=186)return 0;
        u16 m=editor_multi[id],w=1+!!(m&2),h=1+!!(m&1);
        if(e->column+w>30||e->row+h>30)return reject(e,ED_PLACE_EDGE);
        for(u16 y=0;y<h;y++)for(u16 x=0;x<w;x++) {
            u16 error=terrain_error(id,e->track[901+(e->row+y)*30+e->column+x]);
            if(error)return reject(e,error);
        }
        if(!id&&!e->track[index_at(e->column,e->row)])return 0;
        /* Remove complete owners before replacing any part of a large piece. */
        for(u16 y=0;y<h;y++)for(u16 x=0;x<w;x++)clear_object(e,e->column+x,e->row+y);
        dirty_rect(e,e->column,e->row,w,h);
        e->track[index_at(e->column,e->row)]=id;
        if(id) {
            if(w==2)e->track[index_at(e->column+1,e->row)]=255;
            if(h==2)e->track[index_at(e->column,e->row+1)]=254;
            if(w==2&&h==2)e->track[index_at(e->column+1,e->row+1)]=253;
        }
    }
    e->dirty=e->redraw=1;e->map_generation++;return 1;
}
static void message(Editor *e,const char *title,const char *detail) {
    e->message_title=title;e->message=detail;e->dialog=ED_MESSAGE;e->redraw=1;
}
static void pick(Editor *e) {
    if(e->py==6)return;
    u16 id=editor_picker_owner(e->page,e->px,e->py,&e->px,&e->py);
    if(id>=186)return;
    e->selected=id;e->terrain=e->page==10;e->focus=ED_MAP;
}
static void open_slots(Editor *e,u16 dialog) {
    /* The editor scans on entry. Its save and delete operations update the
       same directory, so opening Load or Save can use the retained records. */
    e->dialog=dialog;e->choice=e->saved_slot>=0?e->saved_slot:0;
}
static void perform(Editor *e,u16 action) {
    if(action==1)open_slots(e,ED_LOAD);
    if(action==2){e->dialog=ED_TERRAIN;e->choice=0;}
    if(action==5) {e->active=0;e->accepted=ED_EXIT_DONE;e->dialog=ED_NONE;}
}
static void apply_terrain(Editor *e) {
    /* The DOS presets replace the ground and clear the course, retaining
       the horizon at byte 900. Keep the old track until a choice is made. */
    for(u16 i=0;i<900;i++)e->track[i]=0;
    for(u16 i=0;i<sizeof(editor_terrain_presets[0]);i++)
        e->track[901+i]=editor_terrain_presets[e->choice][i];
    for(u16 i=0;i<9;i++)e->name[i]="UNTITLED"[i];
    e->saved_slot=-1;e->dirty=1;e->vx=e->vy=e->column=e->row=0;
    e->map_generation++;
    dirty_rect(e,0,0,30,30);
}
static void request(Editor *e,u16 action) {
    if(e->dirty) {e->pending=action;e->dialog=action==5?ED_UNSAVED:ED_CHANGED;e->choice=ED_SAVE_FIRST;}
    else perform(e,action);
}
static void saved(Editor *e) {
    if(!save_track_write(e->store,e->slot,e->name,e->track)) {e->pending=0;message(e,"Save failed","Track retained");return;}
    e->saved_slot=e->slot;e->dirty=0;e->dialog=ED_NONE;
    e->entry_slot=e->saved_slot;
    for(u16 i=0;i<SAVE_TRACK_BYTES;i++)e->entry[i]=e->track[i];
    for(u16 i=0;i<9;i++)e->entry_name[i]=e->name[i];
    if(e->pending) {u16 action=e->pending;e->pending=0;perform(e,action);}
}
static void button(Editor *e) {
    if(e->button==0){e->dialog=ED_HORIZON;e->choice=e->track[900]<ED_HORIZON_COUNT?e->track[900]:0;}
    else if(e->button==3)open_slots(e,ED_SLOTS);
    else request(e,e->button);
}
void editor_begin(Editor *e,SaveStore *store,const u8 *track,const char *name) {
    char initial_name[9];u16 end=0;
    for(u16 i=0;i<8;i++){if(!name[i])end=1;initial_name[i]=end?' ':name[i];}initial_name[8]=0;
    u8 *zero=(u8 *)&e->store;for(u16 i=0;i<sizeof(*e)-((u8 *)&e->store-(u8 *)e);i++)zero[i]=0;
    e->store=store;e->saved_slot=e->entry_slot=-1;
    e->dirty_left=e->dirty_top=30;
    for(u16 i=0;i<SAVE_TRACK_BYTES;i++)e->track[i]=e->entry[i]=track[i];
    for(u16 i=0;i<9;i++)e->name[i]=initial_name[i];
    if(!save_name_valid(e->name))for(u16 i=0;i<8;i++)e->name[i]="UNTITLED"[i];
    for(u16 i=0;i<9;i++)e->entry_name[i]=e->name[i];
    e->active=e->redraw=1;e->selected=1;e->vx=e->vy=7;e->column=e->row=12;
}
u16 editor_direction_repeat(u16 pad,u16 pressed,u16 rate,u16 *held,u16 *repeat,u16 name_entry){
    u16 directions=pad&(PAD_UP|PAD_DOWN|PAD_LEFT|PAD_RIGHT);
    if((directions&(PAD_UP|PAD_DOWN))==(PAD_UP|PAD_DOWN))directions&=~(PAD_UP|PAD_DOWN);
    if((directions&(PAD_LEFT|PAD_RIGHT))==(PAD_LEFT|PAD_RIGHT))directions&=~(PAD_LEFT|PAD_RIGHT);
    pressed=(pressed&~15)|(pressed&directions);
    if(directions&&directions==*held){
        u16 delay=name_entry?rate/5:rate*35/100;
        if(++*repeat>=delay){
            pressed|=directions;
            *repeat=name_entry?delay-(rate+6)/12:rate*25/100;
        }
    }else *repeat=0;
    *held=directions;
    return pressed;
}
u16 editor_name_input(char name[9],u16 *caret,u16 pressed) {
    if((pressed&PAD_LEFT)&&*caret)*caret-=1;
    if((pressed&(PAD_RIGHT|PAD_A))&&*caret<7)*caret+=1;
    if(pressed&(PAD_UP|PAD_DOWN)){
        u16 letter=0;
        while(alphabet[letter]&&alphabet[letter]!=name[*caret])letter++;
        if(letter==37)letter=0;
        name[*caret]=alphabet[(letter+((pressed&PAD_UP)?1:36))%37];
    }
    if(pressed&PAD_C)name[*caret]=' ';
    if(pressed&PAD_B)return NAME_CANCEL;
    return (pressed&PAD_START)&&save_name_valid(name)?NAME_ACCEPT:NAME_EDITING;
}
static u16 slot_can_delete(const Editor *e) {
    return (e->dialog==ED_LOAD||e->dialog==ED_SLOTS)&&e->store->slots[e->choice].state==SAVE_TRACK;
}

static u16 slot_delete_hit(const Editor *e,s16 x,s16 y) {
    return x>=EDITOR_SLOT_DELETE_X&&x<EDITOR_SLOT_DELETE_X+8&&
           y>=70+e->choice*12&&y<80+e->choice*12&&slot_can_delete(e);
}

static void return_from_delete(Editor *e) {
    e->dialog=e->delete_return;
    e->choice=e->slot;
}

u16 editor_prompts(const Editor *e,UiPrompt *out) {
    u16 count=0;
    switch(e->dialog) {
    case ED_NAME:
        return ui_name_prompts(save_name_valid(e->name),out);
    case ED_LOAD: case ED_SLOTS:
        out[count++]=ui_prompt(60,ED_SLOT_FOOTER_Y,UI_PROMPT_CANCEL,PAD_B);
        if(slot_can_delete(e))
            out[count++]=ui_prompt(60+UI_OPTIONS_FOOTER_SECOND_X,ED_SLOT_FOOTER_Y,UI_PROMPT_DELETE_SHORTCUT,PAD_C);
        break;
    case ED_MANAGE:
        out[count++]=ui_prompt(60+UI_OPTIONS_FOOTER_SECOND_X,ED_MANAGE_FOOTER_Y,UI_PROMPT_BACK,PAD_B);
        break;
    case ED_HORIZON: case ED_TERRAIN:
        out[count++]=ui_prompt(88+UI_OPTIONS_FOOTER_SECOND_X,ED_HORIZON_FOOTER_Y,UI_PROMPT_CANCEL,PAD_B);
        break;
    case ED_REPLACE: case ED_DELETE: {
        u16 y=e->dialog==ED_DELETE?ED_DELETE_FOOTER_Y:ED_REPLACE_FOOTER_Y;
        out[count++]=ui_prompt(60,y,e->dialog==ED_DELETE?UI_PROMPT_DELETE:UI_PROMPT_REPLACE,PAD_A);
        out[count++]=ui_prompt(60+UI_OPTIONS_FOOTER_SECOND_X,y,UI_PROMPT_CANCEL,PAD_B);
        break;
    }
    case ED_MESSAGE:
        #ifdef H40_OPTIONS
        if(e->options_version){out[count++]=ui_prompt(40,136,UI_PROMPT_CLOSE,PAD_B);break;}
#endif
        out[count++]=ui_prompt(56,ED_MESSAGE_FOOTER_Y,UI_PROMPT_CLOSE,PAD_B);
        break;
    case ED_HELP:
        out[count++]=ui_prompt(56,ED_HELP_FOOTER_Y,UI_PROMPT_CLOSE,PAD_B);
        break;
    case ED_CHANGED: case ED_UNSAVED: {
        u16 x=e->dialog==ED_CHANGED?ED_CHANGED_X:ED_UNSAVED_X;
        u16 y=e->dialog==ED_CHANGED?ED_CHANGED_FOOTER_Y:ED_UNSAVED_TOP+ED_UNSAVED_HEIGHT-UI_OPTIONS_FOOTER_INSET;
        out[count++]=ui_prompt(x+UI_OPTIONS_FOOTER_SECOND_X,y,UI_PROMPT_CANCEL,PAD_B);
        break;
    }
    case ED_RESET_SCORES:
        out[count++]=ui_prompt(64,OPTIONS_CONFIRM_Y,UI_PROMPT_NO,PAD_B);
        out[count++]=ui_prompt(64+UI_OPTIONS_FOOTER_SECOND_X,OPTIONS_CONFIRM_Y,UI_PROMPT_YES,PAD_A);
        break;
    case ED_OPTIONS:
        out[count++]=ui_prompt(OPTIONS_X+UI_OPTIONS_FOOTER_SECOND_X,OPTIONS_PANEL_TOP+OPTIONS_PANEL_HEIGHT-UI_OPTIONS_FOOTER_INSET,UI_PROMPT_DONE,PAD_B);
        break;
    }
    return count;
}

void editor_event(Editor *e,u16 p) {
    e->prompt_hover=0;
    if(e->dialog&&e->dialog!=ED_NAME&&!(p&~(PAD_LEFT|PAD_RIGHT)))return;
    e->redraw=1;e->placement_error=ED_PLACE_OK;
#ifdef H40_OPTIONS
    if(e->options_version) {
        if(e->dialog==ED_OPTIONS) {
            if(p&PAD_UP)e->choice=(e->choice+OPTION_COUNT-1)%OPTION_COUNT;
            if(p&PAD_DOWN)e->choice=(e->choice+1)%OPTION_COUNT;
            if(p&PAD_B){e->active=0;return;}
            if(!(p&(PAD_A|PAD_START)))return;
            e->options_open_manage=e->choice==OPTION_TRACKS;
            switch(e->choice) {
            case OPTION_TRACKS:break;
            case OPTION_REPLAY:
                if(replay_saved_available()){e->accepted=1;e->active=0;}
                else message(e,"No saved replay available",0);
                break;
            case OPTION_SCORES:
                e->dialog=ED_RESET_SCORES;e->choice=0;
                break;
            }
            return;
        }
        if(e->dialog==ED_RESET_SCORES) {
            if(p&PAD_B){e->dialog=ED_OPTIONS;e->choice=OPTION_SCORES;}
            else if(p&(PAD_A|PAD_START))
                message(e,save_scores_reset(e->store)?"High scores reset":"Could not reset high scores",0);
            return;
        }
        if(e->dialog==ED_MESSAGE) {
            if(p&(PAD_A|PAD_B|PAD_START)){
                if(e->pending){e->dialog=ED_MANAGE;e->choice=e->slot;}
                else e->dialog=ED_OPTIONS;
                e->pending=0;
            }
            return;
        }
    }
#endif
    if(e->dialog==ED_MESSAGE||e->dialog==ED_HELP) {
        if(p&(PAD_A|PAD_B|PAD_START))e->dialog=ED_NONE;return;
    }
    if(e->dialog==ED_HORIZON||e->dialog==ED_TERRAIN) {
        u16 count=e->dialog==ED_TERRAIN?ED_TERRAIN_COUNT:ED_HORIZON_COUNT;
        if(p&PAD_UP)e->choice=e->choice?e->choice-1:count-1;
        if(p&PAD_DOWN)e->choice=(e->choice+1)%count;
        if(p&PAD_B)e->dialog=ED_NONE;
        else if(p&(PAD_A|PAD_START)){
            if(e->choice<count){
                if(e->dialog==ED_TERRAIN)apply_terrain(e);
                else if(e->choice!=e->track[900]){e->track[900]=e->choice;e->dirty=1;}
            }
            e->dialog=ED_NONE;
        }
        return;
    }
    if(e->dialog==ED_CHANGED||e->dialog==ED_UNSAVED) {
        if(p&PAD_UP)e->choice=(e->choice+ED_UNSAVED_COUNT-1)%ED_UNSAVED_COUNT;
        if(p&PAD_DOWN)e->choice=(e->choice+1)%ED_UNSAVED_COUNT;
        if(p&PAD_B) {
            e->dialog=ED_NONE;e->pending=0;
        }else if(p&(PAD_A|PAD_START)) {
            if(e->choice==ED_SAVE_FIRST)open_slots(e,ED_SLOTS);
            else {
                u16 action=e->pending;e->pending=0;
                if(e->dialog==ED_UNSAVED) {
                    e->dialog=ED_NONE;e->active=0;e->accepted=ED_EXIT_UNSAVED;
                }else perform(e,action);
            }
        }
        return;
    }
    if(e->dialog==ED_LOAD||e->dialog==ED_SLOTS||e->dialog==ED_MANAGE) {
        if(p&PAD_UP)e->choice=e->choice?e->choice-1:7;
        if(p&PAD_DOWN)e->choice=(e->choice+1)%8;
#ifdef H40_OPTIONS
        if(e->dialog==ED_MANAGE) {
            if(p&PAD_B){e->dialog=ED_OPTIONS;e->choice=OPTION_TRACKS;}
            else if((p&(PAD_A|PAD_START|PAD_C))&&e->store->slots[e->choice].state==SAVE_TRACK){e->slot=e->choice;e->dialog=ED_DELETE;}
            return;
        }
#endif
        if(p&PAD_B){e->dialog=ED_NONE;e->pending=0;}
        if((p&PAD_C)&&slot_can_delete(e)){
            e->slot=e->choice;e->delete_return=e->dialog;e->dialog=ED_DELETE;return;
        }
        if(p&(PAD_A|PAD_START)) {
            if(e->dialog==ED_LOAD) {
                if(save_track_read_indexed(e->store,e->choice,e->track)) {
                    for(u16 i=0;i<8;i++)e->name[i]=e->store->slots[e->choice].name[i];
                    e->saved_slot=e->choice;e->dirty=0;e->dialog=ED_NONE;e->pending=0;
                    e->map_generation++;
                    dirty_rect(e,0,0,30,30);
                    for(u16 i=0;i<SAVE_TRACK_BYTES;i++)e->entry[i]=e->track[i];
                    for(u16 i=0;i<9;i++)e->entry_name[i]=e->name[i];
                    e->entry_slot=e->saved_slot;
                }
            } else {e->slot=e->choice;e->caret=0;for(u16 i=0;i<9;i++)e->name_before[i]=e->name[i];e->dialog=ED_NAME;}
        }return;
    }
    if(e->dialog==ED_NAME) {
        u16 action=editor_name_input(e->name,&e->caret,p);
        if(action==NAME_CANCEL){for(u16 i=0;i<9;i++)e->name[i]=e->name_before[i];open_slots(e,ED_SLOTS);return;}
        if(action==NAME_ACCEPT) {
            save_scan(e->store);
            if(e->store->slots[e->slot].state==SAVE_TRACK||e->store->slots[e->slot].state==SAVE_DAMAGED)e->dialog=ED_REPLACE;
            else saved(e);
        }return;
    }
    if(e->dialog==ED_REPLACE||e->dialog==ED_DELETE) {
#ifdef H40_OPTIONS
        if(e->options_version) {
            if(p&PAD_B)e->dialog=ED_MANAGE;
            else if(p&(PAD_A|PAD_START)) {
                if(save_track_delete(e->store,e->slot)) {
                    if(e->saved_slot==(s16)e->slot) {
                        e->saved_slot=-1;
                        if(!e->dirty)editor_custom_active=0;
                    }
                    if(e->entry_slot==(s16)e->slot)e->entry_slot=-1;
                    e->dialog=ED_MANAGE;e->choice=e->slot;
                } else {e->pending=1;message(e,"Delete failed - track retained",0);}
            }
            return;
        }
#endif
        if(p&PAD_B){
            if(e->dialog==ED_REPLACE)e->dialog=ED_NAME;
            else return_from_delete(e);
            return;
        }
        if(p&(PAD_A|PAD_START)) {
            if(e->dialog==ED_REPLACE)saved(e);
            else if(save_track_delete_indexed(e->store,e->slot)) {
                if(e->saved_slot==(s16)e->slot)e->saved_slot=-1;
                if(e->entry_slot==(s16)e->slot)e->entry_slot=-1;
                return_from_delete(e);
            }
            else message(e,"Delete failed","Track retained");
        }return;
    }
    if(p&PAD_START){request(e,5);return;}
    if(p&PAD_C){e->focus=(e->focus+1)%3;return;}
    if(e->focus==ED_MAP) {
        if((p&PAD_LEFT)&&e->column)e->column--;
        if((p&PAD_RIGHT)&&e->column<29)e->column++;
        if((p&PAD_UP)&&e->row)e->row--;
        if((p&PAD_DOWN)&&e->row<29)e->row++;
        if(e->column<e->vx)e->vx=e->column;if(e->column>=e->vx+9)e->vx=e->column-8;
        if(e->row<e->vy)e->vy=e->row;if(e->row>=e->vy+9)e->vy=e->row-8;
        if(p&(PAD_A|PAD_B))editor_place(e,!!(p&PAD_B));
    } else if(e->focus==ED_PICKER) {
        if(e->py==6) {
            if((p&PAD_LEFT)&&e->page)e->page--;
            if((p&PAD_RIGHT)&&e->page<10)e->page++;
            if(p&PAD_UP)editor_picker_owner(e->page,e->px,5,&e->px,&e->py);
        } else {
            u16 x,y,id=editor_picker_owner(e->page,e->px,e->py,&x,&y);
            u16 m=e->page==10||id>=186?0:editor_multi[id];
            if((p&PAD_LEFT)&&x)x--;
            if((p&PAD_RIGHT)&&x+1+!!(m&2)<6)x+=1+!!(m&2);
            if((p&PAD_UP)&&y)y--;
            if(p&PAD_DOWN)y+=1+!!(m&1);
            if(y>=6){e->px=x;e->py=6;}
            else editor_picker_owner(e->page,x,y,&e->px,&e->py);
            if(p&PAD_A)pick(e);
        }
    } else {
        /* Visual rows are Help, Horizon, Load/New, and Save/Done.
           Full-width rows enter the left column when moving into a pair. */
        static const u8 up[] = {4, 0, 0, 1, 3, 2};
        static const u8 down[] = {1, 3, 5, 4, 0, 4};
        static const u8 across[] = {0, 2, 1, 5, 4, 3};
        if(p&PAD_UP)e->button=up[e->button];
        else if(p&PAD_DOWN)e->button=down[e->button];
        else if(p&(PAD_LEFT|PAD_RIGHT))e->button=across[e->button];
        /* Help uses the title. */
        if(p&PAD_A){if(e->button==4)e->dialog=ED_HELP;else button(e);}
    }
}
u16 editor_name_mouse(const char name[9],u16 *caret,s16 x,s16 y,u16 clicked){
    if(clicked&MOUSE_RIGHT)return PAD_B;
    if(x>=NAME_CELL_X&&x<NAME_CELL_X+8*NAME_CELL_STEP&&y>=NAME_MOUSE_TOP&&y<NAME_MOUSE_BOTTOM){
        *caret=(x-NAME_CELL_X)/NAME_CELL_STEP;
        if(clicked&MOUSE_LEFT){
            if(y<NAME_CELL_TOP)return PAD_UP;
            if(y>=NAME_CELL_BOTTOM)return PAD_DOWN;
        }
    }else if(clicked&MOUSE_LEFT){
        UiPrompt buttons[2];
        u16 count=ui_name_prompts(save_name_valid(name),buttons);
        return ui_prompt_at(buttons,count,x,y);
    }
    return 0;
}
void editor_mouse(Editor *e,s16 x,s16 y,u16 clicked,u16 held) {
    u16 left=clicked&MOUSE_LEFT,right=clicked&MOUSE_RIGHT;
    u16 hover=!e->mouse_seen||x!=e->mouse_x||y!=e->mouse_y||clicked;
    e->mouse_seen=1;e->mouse_x=x;e->mouse_y=y;
    if(!(held&(MOUSE_LEFT|MOUSE_RIGHT)))e->mouse_drag=0;
    if(!(held&MOUSE_LEFT))e->drag_bar=0;
    if(e->dialog) {
        u16 preset_count=e->dialog==ED_TERRAIN?ED_TERRAIN_COUNT:e->dialog==ED_HORIZON?ED_HORIZON_COUNT:0;
        u16 preset_hit=x>=88&&x<232&&y>=ED_HORIZON_FIRST_Y-1&&
            y<ED_HORIZON_FIRST_Y-1+preset_count*UI_OPTIONS_ROW;
        u16 unsaved_hit=e->dialog==ED_UNSAVED&&x>=ED_UNSAVED_X&&x<ED_UNSAVED_X+ED_UNSAVED_WIDTH&&
            y>=ED_UNSAVED_Y&&y<ED_UNSAVED_Y+ED_UNSAVED_COUNT*UI_OPTIONS_ROW;
        u16 slot_y=e->dialog==ED_MANAGE?ED_MANAGE_FIRST_Y:ED_SLOT_FIRST_Y;
        u16 slot_hit=(e->dialog==ED_LOAD||e->dialog==ED_SLOTS||e->dialog==ED_MANAGE)&&
            x>=60&&x<260&&y>=slot_y&&y<slot_y+SAVE_SLOTS*ED_SLOT_PITCH;
        e->mouse_drag=e->drag_bar=0;
        if(right
#ifdef H40_OPTIONS
          ||(e->options_version&&(clicked&MOUSE_START))
#endif
        ){editor_event(e,PAD_B);return;}
        if(left&&slot_delete_hit(e,x,y)){
            editor_event(e,PAD_C);return;
        }
        if(hover) {
            u16 choice=e->choice,caret=e->caret;
#ifdef H40_OPTIONS
            if(e->dialog==ED_OPTIONS&&x>=OPTIONS_X&&x<OPTIONS_X+OPTIONS_WIDTH&&y>=OPTIONS_Y&&y<OPTIONS_Y+OPTION_COUNT*OPTIONS_ROW)e->choice=(y-OPTIONS_Y)/OPTIONS_ROW;
#endif
            if(preset_hit)e->choice=(y-ED_HORIZON_FIRST_Y+1)/UI_OPTIONS_ROW;
            if(slot_hit)e->choice=(y-slot_y)/ED_SLOT_PITCH;
            if(e->dialog==ED_CHANGED&&x>=60&&x<260&&y>=ED_CHANGED_FIRST_Y-1&&y<ED_CHANGED_FIRST_Y-1+ED_UNSAVED_COUNT*UI_OPTIONS_ROW)e->choice=(y-ED_CHANGED_FIRST_Y+1)/UI_OPTIONS_ROW;
            if(unsaved_hit)e->choice=(y-ED_UNSAVED_Y)/UI_OPTIONS_ROW;
            if(e->dialog==ED_NAME)editor_name_mouse(e->name,&e->caret,x,y,0);
            if(choice!=e->choice||caret!=e->caret)e->redraw=1;
        }
        UiPrompt buttons[UI_PROMPT_LIMIT];
        u16 count=editor_prompts(e,buttons);
        e->prompt_hover=ui_prompt_at(buttons,count,x,y);
        if(!left)return;
        if(e->prompt_hover){editor_event(e,e->prompt_hover);return;}
#ifdef H40_OPTIONS
        if(e->dialog==ED_OPTIONS) {
            if(x>=OPTIONS_X&&x<OPTIONS_X+OPTIONS_WIDTH&&y>=OPTIONS_Y&&y<OPTIONS_Y+OPTION_COUNT*OPTIONS_ROW)editor_event(e,PAD_A);
            return;
        }
#endif
        if(preset_hit)
            editor_event(e,PAD_A);
        else if(slot_hit)
            editor_event(e,PAD_A);
        else if(e->dialog==ED_NAME) {
            u16 key=editor_name_mouse(e->name,&e->caret,x,y,clicked);
            if(key)editor_event(e,key);
        } else if(unsaved_hit)editor_event(e,PAD_A);
        else if(e->dialog==ED_CHANGED&&x>=60&&x<260&&y>=ED_CHANGED_FIRST_Y-1&&y<ED_CHANGED_FIRST_Y-1+ED_UNSAVED_COUNT*UI_OPTIONS_ROW)
            editor_event(e,PAD_A);
        return;
    }
    if(left&&!e->drag_bar) {
        if(x>=33&&x<170&&y>=171&&y<179){
            e->drag_bar=1;e->drag_offset=ui_scrollbar_grab(x-33,137,30,9,e->vx);
        }else if(x>=179&&x<187&&y>=24&&y<168){
            e->drag_bar=2;e->drag_offset=ui_scrollbar_grab(y-24,144,30,9,e->vy);
        }else if(x>=201&&x<296&&y>=152&&y<160){
            e->drag_bar=3;e->drag_offset=ui_scrollbar_grab(x-201,95,11,1,e->page);
        }
    }
    if(e->drag_bar) {
        s16 pos=e->drag_bar==2?y-24:e->drag_bar==1?x-33:x-201;
        u16 length=e->drag_bar==1?137:e->drag_bar==2?144:95,total=e->drag_bar==3?11:30,max=e->drag_bar==3?10:21;
        u16 value=ui_scrollbar_scroll(pos,e->drag_offset,length,total,max);
        u16 *current=e->drag_bar==1?&e->vx:e->drag_bar==2?&e->vy:&e->page;
        if(*current!=value){*current=value;e->redraw=1;}
        if(e->drag_bar==3){e->focus=ED_PICKER;e->py=6;}e->mouse_drag=0;return;
    }
    if(x>=32&&x<176&&y>=24&&y<168) {
        if(!hover&&!e->mouse_drag)return;
        u16 c=e->vx+(x-32)/16,r=e->vy+(y-24)/16;
        u16 moved=c!=e->column||r!=e->row;e->column=c;e->row=r;
        if(hover&&(moved||e->focus!=ED_MAP)){e->focus=ED_MAP;e->redraw=1;e->placement_error=ED_PLACE_OK;}
        if(left||right)e->mouse_drag|=clicked&(MOUSE_LEFT|MOUSE_RIGHT);
        if(left||right||(moved&&(held&e->mouse_drag))){e->focus=ED_MAP;editor_place(e,!!((clicked|held)&MOUSE_RIGHT));}
        return;
    }
    if(left||right)e->mouse_drag=0;
    if(hover) {
        u16 focus=e->focus,px=e->px,py=e->py,button=e->button;
        if(x>=200&&x<296&&y>=56&&y<152){editor_picker_owner(e->page,(x-200)/16,(y-56)/16,&e->px,&e->py);e->focus=ED_PICKER;}
        else if(x>=201&&x<296&&y>=152&&y<160){e->focus=ED_PICKER;e->py=6;}
        else if(x>=201&&x<296&&y>=160&&y<172){e->focus=ED_BUTTONS;e->button=0;}
        else if(x>=201&&x<296&&y>=174&&y<186){e->focus=ED_BUTTONS;e->button=x<248?1:2;}
        else if(x>=201&&x<296&&y>=188&&y<200){e->focus=ED_BUTTONS;e->button=x<248?3:5;}
        else if(x>=197&&x<300&&y>=23&&y<46){e->focus=ED_BUTTONS;e->button=4;}
        if(focus!=e->focus||px!=e->px||py!=e->py||button!=e->button)e->redraw=1;
    }
    if(!left)return;
    e->placement_error=ED_PLACE_OK;
    if(x>=200&&x<296&&y>=56&&y<152) {e->px=(x-200)/16;e->py=(y-56)/16;pick(e);}
    else if(x>=201&&x<296&&y>=152&&y<160){e->page=(x-201)*11/95;if(e->page>10)e->page=10;e->focus=ED_PICKER;e->py=6;}
    else if(x>=33&&x<170&&y>=171&&y<179){e->vx=(x-33)*22/137;if(e->vx>21)e->vx=21;}
    else if(x>=179&&x<187&&y>=24&&y<168){e->vy=(y-24)*22/144;if(e->vy>21)e->vy=21;}
    else if(x>=201&&x<296&&y>=160&&y<174){e->button=0;button(e);}
    else if(x>=201&&x<296&&y>=174&&y<188){e->button=x<248?1:2;button(e);}
    else if(x>=201&&x<296&&y>=188&&y<202){e->button=x<248?3:5;button(e);}
    else if(x>=197&&x<300&&y>=23&&y<46)e->dialog=ED_HELP;
    e->redraw=1;
}
