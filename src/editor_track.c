/* Original route compiler and race initialization over a mutable track.
   The arena is shared with the editor painter; never live at the same time. */
#include "externs.h"
#include "gamestate.h"
#include "track/track_objects.h"
#include "residue.h"
#include "editor.h"
#include "editor_track.h"
#include "editor_renderer.h"
#include "editor_assets.h"
#include "simulation/simulation.h"
#include "menu.h"
typedef struct {
    legacy_s16 primary[901],alternate[901];
    legacy_s8 opponent[1808];
    legacy_s16 camera_reserved[64],camera_heights[64],sign_headings[48];
    struct VECTOR cameras[64],signs[48];
    legacy_u8 elements[901],terrain[901];
    legacy_s8 ids[901],flags[901],columns[901],rows[901];
    legacy_u8 sign_indices[901],sign_shapes[48],resolved[900],ground[900];
    legacy_u16 branches[448];
} MutableTrack;
typedef char horizon_route_tail_offset[(__builtin_offsetof(MutableTrack,branches)==EDITOR_DRIVING_SCRATCH_OFFSET)?1:-1];
typedef char horizon_route_tail_fits[(EDITOR_DRIVING_SCRATCH_OFFSET+EDITOR_DRIVING_SCRATCH_BYTES<=sizeof(EditorWorkspace))?1:-1];
typedef char editor_route_arena_fits[(sizeof(MutableTrack)<=sizeof(EditorWorkspace))?1:-1];
u16 editor_custom_active,editor_custom_stock,editor_custom_horizon,editor_start_column,editor_start_row;
u16 menu_opponent_index __attribute__((weak));
static MutableTrack *data(void){return (MutableTrack *)&editor_workspace;}
legacy_s8 *editor_track_allocate(const legacy_s8 *name,legacy_s32 bytes) {
    (void)name;return bytes<=896?(legacy_s8 *)data()->branches:0;
}
void editor_track_release(legacy_s8 *pointer){(void)pointer;}
/* The code generator supplies these original routines with bounded scratch. */
extern legacy_s16 editor_compile_track(void);
extern legacy_s16 editor_compile_opponent(const legacy_u8 *costs);
static void bind_route(MutableTrack *d) {
    track_primary_route_links=d->primary;track_alternate_route_links=d->alternate;
    reserved_trackside_camera_words=d->camera_reserved;trackside_camera_ground_heights=d->camera_heights;
    roadside_sign_headings=d->sign_headings;trackside_camera_positions=d->cameras;roadside_sign_positions=d->signs;
    track_route_element_ids=d->ids;track_route_traversal_flags=d->flags;track_route_columns=d->columns;track_route_rows=d->rows;
    roadside_sign_indices_by_tile=d->sign_indices;roadside_sign_shape_indices=d->sign_shapes;
}
static u16 prepare(const u8 *track) {
    MutableTrack *d=data();legacy_u8 *zero=(legacy_u8 *)d;
    for(u16 i=0;i<sizeof(*d);i++)zero[i]=0;
    for(u16 i=0;i<901;i++){d->elements[i]=track[i];d->terrain[i]=track[901+i];}
    /* Reject bad imported values before original table indexing. */
    for(u16 i=0;i<900;i++)if(d->terrain[i]>=19||(d->elements[i]>=186&&d->elements[i]<253))return 2;
    bind_route(d);
    opponent_route_track_indices=d->opponent;
    track_element_map=d->elements;track_terrain_map=d->terrain;
    u16 result=editor_compile_track();if(result)return result;
    if(!editor_compile_opponent(editor_ai_costs[menu_opponent_index<6?menu_opponent_index:0]))return 8;
    for(u16 r=0;r<30;r++)for(u16 c=0;c<30;c++) {
        u16 i=r*30+c,h=d->terrain[(29-r)*30+c],id=d->elements[i];
        d->ground[i]=h;
        if(id&&id<186&&h>=7&&h<=10)id=editor_hillroads[h-7][id];
        d->resolved[i]=id;
    }
    editor_start_column=start_finish_column;editor_start_row=29-start_finish_row;
    editor_custom_horizon=track[900]<5?track[900]:0;
    return 0;
}
#ifdef H40_OPTIONS
typedef struct {
    const u16 *coords;
    const u8 *flags;
    const u16 *patches;
    const struct VECTOR *cameras, *signs;
    const u16 *marks;
    u16 count, patch_count, camera_count, sign_count, mark_count;
} StockRouteGuide;

#include "stock_route_guides.h"
#include "stock_opponent_guides.h"

static u16 stock_route;

/* The 68000 can fill aligned longwords in the route buffers. */
typedef u32 RouteFillWord __attribute__((__may_alias__));
static __attribute__((noinline)) void fill_bytes(void *buffer, u16 bytes, u32 pattern) {
    u8 *out = buffer;
    if (bytes && ((u32)out & 1)) {
        *out++ = (u8)pattern;
        bytes--;
    }
    if (bytes >= 32) {
        u16 blocks = (bytes >> 5) - 1;
        u8 *end = out + (bytes & ~31u);
        out = end;
        __asm__ volatile(
            "move.l %[pattern],%%d0\n"
            "move.l %%d0,%%d1\n"
            "move.l %%d0,%%d2\n"
            "move.l %%d0,%%d3\n"
            "move.l %%d0,%%d4\n"
            "move.l %%d0,%%d5\n"
            "move.l %%d0,%%d6\n"
            "move.l %%d0,%%a2\n"
            "1: movem.l %%d0-%%d6/%%a2,-(%[end])\n"
            "dbra %[blocks],1b"
            : [end] "+a"(end), [blocks] "+d"(blocks)
            : [pattern] "g"(pattern)
            : "d0","d1","d2","d3","d4","d5","d6","a2","memory","cc");
    }
    for (u16 i = (bytes & 31) >> 2; i; i--) {
        *(RouteFillWord *)out = pattern;
        out += sizeof(RouteFillWord);
    }
    for (u16 i = bytes & 3; i; i--) *out++ = (u8)pattern;
}

static void stock_opponent_route(MutableTrack *d, u16 profile) {
    const u16 *guide = opponent_guides[menu_track_index][profile];
    u16 count = *guide++, run;
    typedef u16 OpponentWord __attribute__((__may_alias__));
    OpponentWord *output = (OpponentWord *)d->opponent;
    while ((run = *guide++)) {
        u16 node = run & 0xff00, left = (run & 0xff) - 1;
        /* Node indices are little-endian in the legacy AI table, so the
           stored word advances one byte above the low address byte. */
        __asm__ volatile(
            "1: move.w %[node],(%[output])+\n"
            "addi.w #256,%[node]\n"
            "dbra %[left],1b"
            : [output] "+a"(output), [node] "+d"(node), [left] "+d"(left)
            :
            : "memory", "cc");
    }
    fill_bytes(output, (450 - count) * 2, 0);
}

void editor_invalidate_stock_route(void) { stock_route = 0; }

void editor_stock_race_initialize(void) {
    MutableTrack *d = data();
    u16 profile = menu_opponent_index < 6 ? menu_opponent_index : 0;
    u16 key = menu_track_index * 8 + profile + 1;
    opponent_route_track_indices = d->opponent;
    track_primary_route_links = d->primary;
    track_alternate_route_links = d->alternate;
    track_route_element_ids = d->ids;
    track_route_traversal_flags = d->flags;
    track_route_columns = d->columns;
    track_route_rows = d->rows;
    trackside_camera_positions = d->cameras;
    roadside_sign_positions = d->signs;
    roadside_sign_indices_by_tile = d->sign_indices;
    if (stock_route == key) return;

    const StockRouteGuide *guide = &stock_route_guides[menu_track_index];
    u16 count = guide->count;
    fill_bytes(d->primary + count, 2 * (901 - count), 0xffffffffUL);
    fill_bytes(d->alternate, sizeof(d->alternate), 0xffffffffUL);
    fill_bytes(d->ids + count, 901 - count, 0);
    fill_bytes(d->flags + count, 901 - count, 0);
    fill_bytes(d->columns + count, 901 - count, 0);
    fill_bytes(d->rows + count, 901 - count, 0);
    fill_bytes(d->sign_indices, sizeof(d->sign_indices), 0xffffffffUL);

    static const u16 raw_row_offsets[] = {
       870,840,810,780,750,720,690,660,630,600,
       570,540,510,480,450,420,390,360,330,300,
       270,240,210,180,150,120,90,60,30,0
    };
    for (u16 i = 0; i < count; i++) {
        u16 cell = guide->coords[i], row = cell >> 5, column = cell & 31;
        d->rows[i] = row;
        d->columns[i] = column;
        d->ids[i] = track_element_map[raw_row_offsets[row] + column];
        d->flags[i] = guide->flags[i];
        d->primary[i] = i + 1;
    }
    for (u16 i = 0; i < guide->patch_count; i++) {
        u16 key = guide->patches[i * 2], index = key & 0x3fff;
        u16 value = guide->patches[i * 2 + 1];
        if (key >> 14 == 0) d->primary[index] = value;
        else if (key >> 14 == 1) d->alternate[index] = value;
        else d->ids[index] = value;
    }
    for (u16 i = 0; i < guide->camera_count; i++) d->cameras[i] = guide->cameras[i];
    for (u16 i = 0; i < guide->sign_count; i++) d->signs[i] = guide->signs[i];
    fill_bytes(d->cameras + guide->camera_count, (64 - guide->camera_count) * sizeof(*d->cameras), 0);
    fill_bytes(d->signs + guide->sign_count, (48 - guide->sign_count) * sizeof(*d->signs), 0);
    for (u16 i = 0; i < guide->mark_count; i++) {
        u16 mark = guide->marks[i];
        d->sign_indices[mark & 1023] = mark >> 10;
    }
    stock_opponent_route(d, profile);
    stock_route = key;
}
#endif
u16 editor_track_validate(void) {
    u16 active=editor_custom_active;
    editor_custom_active=0;
#ifdef H40_OPTIONS
    editor_invalidate_stock_route();
    editor_initialize_physics();
#else
    simulation_initialize();
#endif
    editor_custom_active=active;
    return prepare(editor.track);
}
void editor_race_initialize_from(const u8 *track) {
    if(!editor_custom_active)return;
#ifdef H40_OPTIONS
    editor_invalidate_stock_route();
#endif
    if(prepare(track)){editor_custom_active=0;return;}
    legacy_s16 saved_exit=race_exit_request;legacy_u8 flag=start_flag_animation;
    init_game_state(GAMESTATE_INIT_NORMAL);
    race_exit_request=saved_exit;start_flag_animation=flag;
}
void editor_race_initialize(void) { editor_race_initialize_from(editor.track); }
const u8 *editor_scene_elements(void){return data()->resolved;}
const u8 *editor_scene_terrain(void){return data()->ground;}
u16 editor_track_sign(u16 column,u16 row,s16 *p,u16 *yaw,u16 *shape,u16 *index) {
    if(column>=30||row>=30)return 0;
    MutableTrack *d=data();u16 n=d->sign_indices[row*30+column];
    if(n>=48||n>=roadside_sign_count||d->sign_shapes[n]>1)return 0;
    p[0]=d->signs[n].x;p[1]=d->signs[n].y;p[2]=d->signs[n].z;
    *yaw=d->sign_headings[n];*shape=d->sign_shapes[n];*index=n;return 1;
}
