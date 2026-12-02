/* Included by the H40 simulation adapter, which owns the original GameInfo. */
#include "h40_replay.h"
#include "editor.h"
#include "editor_track.h"
#include "residue.h"

/* Four six-bit controller samples occupy three bytes. Both track sources
   own this buffer through racing, Results and replay. SRAM still uses bytes. */
static u8 replay_input_log[(SAVE_REPLAY_TICKS * 3u) / 4u];
typedef struct {
    u8 configuration[26];
    u16 count, next_checkpoint, saved_count;
    s16 practice_slot;
    u8 custom, disabled, practice;
} ReplayRecording;
static ReplayRecording recording;
/* Practice uses the first slot for its immutable restart point. */
static ReplayPracticeSnapshot replay_history[REPLAY_CHECKPOINT_SLOTS];
/* Physical slots stay put. Only this oldest-to-newest ordering moves. */
static u8 replay_checkpoint_order[REPLAY_CHECKPOINT_SLOTS];
static u16 replay_checkpoint_count;

/* The packed physics state is word-aligned on the 68000. Copy eight
   longwords per loop to keep the periodic capture off the byte memcpy. */
typedef char replay_copy_blocks_fit[(sizeof(struct GAMESTATE)%32 == 0 &&
                                     __alignof__(struct GAMESTATE) >= 2)?1:-1];
static __inline__ __attribute__((always_inline))
void replay_move_blocks(void *dest, const void *source, u16 blocks) {
    __asm__ volatile(
        "1: movem.l (%[source])+ ,%%d0-%%d6/%%a2\n"
        "   movem.l %%d0-%%d6/%%a2,(%[dest])\n"
        "   lea 32(%[dest]),%[dest]\n"
        "   dbra %[blocks],1b"
        : [source] "+a"(source), [dest] "+a"(dest), [blocks] "+d"(blocks)
        :
        : "d0","d1","d2","d3","d4","d5","d6","a2","memory","cc");
}

static __attribute__((noinline)) void replay_copy_blocks(void *dest, const void *source,
                                                        u16 bytes) {
    replay_move_blocks(dest, source, bytes/32 - 1);
}

static void replay_capture_tail(ReplaySnapshotTail *snapshot) {
    snapshot->residue = legacy_execution_residue;
    get_kevinrandom_seed(snapshot->seed);
    snapshot->start_flag = start_flag_animation;
    snapshot->start_sequence = race_start_sequence_state;
    snapshot->race_exit = race_exit_request;
    snapshot->penalty_display_time = penalty_time;
    snapshot->penalty_display_ticks = show_penalty_counter;
    snapshot->reserved = 0;
}

static void replay_restore_tail(const ReplaySnapshotTail *snapshot) {
    legacy_execution_residue = snapshot->residue;
    init_kevinrandom(snapshot->seed);
    start_flag_animation = snapshot->start_flag;
    race_start_sequence_state = snapshot->start_sequence;
    race_exit_request = snapshot->race_exit;
    penalty_time = snapshot->penalty_display_time;
    show_penalty_counter = snapshot->penalty_display_ticks;
}

void replay_snapshot_capture(ReplaySnapshot *snapshot) {
    replay_copy_blocks(&snapshot->state, &state, sizeof(state));
    replay_capture_tail(&snapshot->tail);
}

void replay_snapshot_restore(const ReplaySnapshot *snapshot) {
    replay_copy_blocks(&state, &snapshot->state, sizeof(state));
    replay_restore_tail(&snapshot->tail);
}

static void replay_copy_tail_bytes(u8 *out, const u8 *in, u16 bytes) {
    for (u16 i = 0; i < bytes; ++i)
        out[i] = in[i];
}

typedef char replay_practice_layout[(sizeof(ReplayPracticeSnapshot)==SAVE_REPLAY_STATE_BYTES &&
    REPLAY_CHECKPOINT_SLOTS==SAVE_REPLAY_STATES &&
    !(REPLAY_STATE_SPAN(game_particle_y, game_particle_z)&1) &&
    !(REPLAY_STATE_SPAN(game_follow_camera_position, game_particle_rotation_x)&1) &&
    sizeof(state.game_particle_x)==96 && sizeof(state.game_particle_z)==96 &&
    REPLAY_STATE_SPAN(game_particle_rotation_x, game_particle_forward_speed)==144 &&
    (REPLAY_STATE_OFFSET(game_particle_owner)&1) && !(GAMESTATE_PARTICLE_SLOT_COUNT%4)) ? 1 : -1];

static __inline__ __attribute__((always_inline))
void replay_copy_aligned(void *dest, const void *source, u16 bytes) {
    u16 bulk = bytes & ~31u;
    replay_move_blocks(dest, source, bulk/32 - 1);
    const u8 *in = (const u8 *)source + bulk;
    u8 *out = (u8 *)dest + bulk;
    u16 remaining = bytes - bulk;
    while (remaining >= 4) {
        *(u32 *)out = *(const u32 *)in;
        out += 4;
        in += 4;
        remaining -= 4;
    }
    if (remaining & 2) {
        *(u16 *)out = *(const u16 *)in;
        out += 2;
        in += 2;
    }
    if (remaining & 1) *out = *in;
}

void replay_practice_snapshot_capture(ReplayPracticeSnapshot *snapshot) {
    const u8 *source = (const u8 *)&state;
    replay_copy_aligned(snapshot->debris_height, state.game_particle_y, sizeof(snapshot->debris_height));
    replay_copy_aligned(snapshot->race, source + REPLAY_STATE_OFFSET(game_follow_camera_position), sizeof(snapshot->race));
    replay_copy_aligned(snapshot->status, state.game_particle_forward_speed, sizeof(snapshot->status));
    replay_copy_tail_bytes(snapshot->route, source + REPLAY_STATE_OFFSET(game_player_route_status), sizeof(snapshot->route));
    replay_capture_tail(&snapshot->tail);
}

static __inline__ __attribute__((always_inline)) void replay_clear_debris_motion(void) {
    __asm__ volatile(
        "   moveq #0,%%d0\n"
        "   moveq #0,%%d1\n"
        "   moveq #0,%%d2\n"
        "   moveq #0,%%d3\n"
        "   moveq #0,%%d4\n"
        "   moveq #0,%%d5\n"
        "   moveq #0,%%d6\n"
        "   moveq #0,%%d7\n"
        "   movem.l %%d0-%%d7,(%[x])\n"
        "   movem.l %%d0-%%d7,32(%[x])\n"
        "   movem.l %%d0-%%d7,64(%[x])\n"
        "   movem.l %%d0-%%d7,(%[z])\n"
        "   movem.l %%d0-%%d7,32(%[z])\n"
        "   movem.l %%d0-%%d7,64(%[z])\n"
        "   movem.l %%d0-%%d7,(%[angles])\n"
        "   movem.l %%d0-%%d7,32(%[angles])\n"
        "   movem.l %%d0-%%d7,64(%[angles])\n"
        "   movem.l %%d0-%%d7,96(%[angles])\n"
        "   movem.l %%d0-%%d3,128(%[angles])"
        :
        : [x] "a"(state.game_particle_x), [z] "a"(state.game_particle_z),
          [angles] "a"(state.game_particle_rotation_x)
        : "d0","d1","d2","d3","d4","d5","d6","d7","memory","cc");
}

static void replay_hide_debris(void) {
    /* No debris renderer owns -1. The emitter gives reused slots a fresh
       owner and pose, while hidden debris expires on its old tick. */
    s8 *owner = state.game_particle_owner;
    *owner++ = -1;
    for (u16 i = 0; i < GAMESTATE_PARTICLE_SLOT_COUNT / 4 - 1; ++i) {
        *(u32 *)owner = ~0UL;
        owner += 4;
    }
    *(u16 *)owner = 0xffff;
    owner += 2;
    *owner = -1;
}

void replay_practice_snapshot_restore(const ReplayPracticeSnapshot *snapshot) {
    u8 *dest = (u8 *)&state;
    replay_copy_aligned(state.game_particle_y, snapshot->debris_height, sizeof(snapshot->debris_height));
    replay_copy_aligned(dest + REPLAY_STATE_OFFSET(game_follow_camera_position), snapshot->race, sizeof(snapshot->race));
    replay_copy_aligned(state.game_particle_forward_speed, snapshot->status, sizeof(snapshot->status));
    replay_copy_tail_bytes(dest + REPLAY_STATE_OFFSET(game_player_route_status), snapshot->route, sizeof(snapshot->route));
    replay_clear_debris_motion();
    replay_hide_debris();
    replay_restore_tail(&snapshot->tail);
}

static u16 replay_checkpoint_tick(u16 order) {
    return replay_practice_snapshot_tick(&replay_history[replay_checkpoint_order[order]]);
}

void replay_record_checkpoint(void) {
    if (recording.practice || recording.disabled || recording.count != recording.next_checkpoint || simulation_frame() != recording.count)
        return;
    u16 slot = replay_checkpoint_count;
    if (slot < REPLAY_CHECKPOINT_SLOTS) {
        replay_checkpoint_count++;
    } else {
        /* Zero remains accessible via the start button. Replace the mark
           whose two adjacent gaps merge into the shortest span, favoring
           the older mark on ties. Keep the newest capture at this tick. */
        u16 oldest = 0, previous = 0, best = 0xffff;
        for (u16 i = 0; i < REPLAY_CHECKPOINT_SLOTS; ++i) {
            u16 next = i + 1 < REPLAY_CHECKPOINT_SLOTS
                ? replay_checkpoint_tick(i + 1) : recording.count;
            u16 gap = next - previous;
            if (gap < best) {
                best = gap;
                oldest = i;
            }
            previous = replay_checkpoint_tick(i);
        }
        slot = replay_checkpoint_order[oldest];
        for (u16 i = oldest; i + 1 < REPLAY_CHECKPOINT_SLOTS; ++i)
            replay_checkpoint_order[i] = replay_checkpoint_order[i + 1];
    }
    replay_practice_snapshot_capture(&replay_history[slot]);
    replay_checkpoint_order[replay_checkpoint_count - 1] = slot;
    recording.next_checkpoint += REPLAY_CHECKPOINT_TICKS;
}

u16 replay_practice_active(void) { return recording.practice; }

void replay_bookmark_ticks(u16 *ticks) {
    if (recording.practice) {
        ticks[0] = replay_practice_snapshot_tick(&replay_history[0]);
        return;
    }
    for (u16 i = 0; i < replay_checkpoint_count; ++i)
        ticks[i] = replay_checkpoint_tick(replay_checkpoint_count - 1 - i);
}

u16 replay_restore_checkpoint(ReplayReader *reader, u16 slot) {
    if (recording.practice) {
        replay_practice_snapshot_restore(&replay_history[0]);
    } else {
        u16 physical = replay_checkpoint_count
            ? replay_checkpoint_order[replay_checkpoint_count - 1 - slot] : 0;
        replay_practice_snapshot_restore(&replay_history[physical]);
    }
    reader->tick = simulation_frame();
    return reader->tick;
}

static void replay_capture_config(void) {
    recording.custom = editor_custom_active != 0;
    const u8 *config = (const u8 *)&gameconfig;
    for (u16 i = 0; i < 22; ++i) recording.configuration[i] = config[i];
    recording.configuration[22] = 20;
    recording.configuration[23] = 0;
}

void replay_record_begin(void) {
    recording.count = replay_checkpoint_count = recording.practice = 0;
    recording.practice_slot = -1;
    recording.saved_count = 65535;
    recording.next_checkpoint = REPLAY_CHECKPOINT_TICKS;
    recording.disabled = editor_race_track_source() == RACE_TRACK_UNSAVED;
    replay_capture_config();
    if (!recording.disabled) replay_practice_snapshot_capture(&replay_history[0]);
}

static void replay_store_input(u16 tick, u8 input) {
    u16 shift = ((tick & 3) * 6) & 7;
    u8 *out = replay_input_log + (tick - ((tick + 3) >> 2));
    *out = (*out & ((1u << shift) - 1)) | (input << shift);
    if (shift > 2) out[1] = input >> (8 - shift);
}

void replay_record_tick(u16 input) {
    u16 tick = recording.count;
    if (recording.disabled || tick == SAVE_REPLAY_TICKS || tick != simulation_frame())
        return;
    replay_store_input(tick, input);
    recording.count = tick + 1;
}

void replay_record_practice(u16 from_save) {
    u16 tick = simulation_frame();
    if (from_save) {
        SaveReplay saved;
        recording.practice_slot = save_replay_info(&editor_store, &saved) && saved.source ? saved.track : -1;
        for (u16 i = 0; i < tick; ++i)
            replay_store_input(i, cartridge_save_read(SAVE_REPLAY_START + SAVE_REPLAY_HEADER + i));
        replay_capture_config();
    }
    recording.disabled = 0;
    recording.practice = 1;
    recording.count = tick;
    recording.saved_count = 65535;
    replay_checkpoint_count = 0;
    replay_practice_snapshot_capture(&replay_history[0]);
    replay_hide_debris();
}

void replay_practice_restart(void) {
    replay_practice_snapshot_restore(&replay_history[0]);
    recording.count = simulation_frame();
    recording.saved_count = 65535;
}

u16 replay_current_saved(void) { return recording.saved_count == recording.count; }

u16 replay_record_count(void) { return recording.count; }

u8 replay_next_input(ReplayReader *reader) {
    u16 tick = reader->tick++;
    if (menu_state.saved_replay == SAVED_REPLAY_OPEN)
        return cartridge_save_read(SAVE_REPLAY_START + SAVE_REPLAY_HEADER + tick);
    u16 position = tick & 3;
    u16 shift = (position * 6) & 7;
    const u8 *in = replay_input_log + (tick - ((tick + 3) >> 2));
    u16 input = *in;
    if (shift > 2)
        input |= (u16)in[1] << 8;
    return (input >> shift) & 63;
}

static u8 replay_save_input(void *context, u16 tick) {
    ReplayReader *reader = context;
    if (!tick) *reader = (ReplayReader){0};
    return replay_next_input(reader);
}

static u16 replay_saved_parent(SaveReplay *replay) {
    s16 slot = recording.practice_slot >= 0 ? recording.practice_slot : editor.saved_slot;
    const u8 *active_track = recording.practice_slot >= 0 ? editor.entry : editor.track;
    if (slot < 0 || slot >= SAVE_SLOTS) return 0;
    u8 track[SAVE_TRACK_BYTES];
    if (!save_track_read(&editor_store, slot, track)) return 0;
    for (u16 i = 0; i < sizeof(track); ++i)
        if (track[i] != active_track[i]) return 0;
    const SaveSlot *parent = &editor_store.slots[slot];
    replay->source = 1;
    replay->track = slot;
    replay->revision_hi = parent->revision_hi;
    replay->revision_lo = parent->revision_lo;
    return 1;
}

u16 replay_save(u16 replace) {
    if (!recording.count || !cartridge_save_probe()) return REPLAY_SAVE_FAILED;
    editor_save_refresh();
    SaveReplay replay = {0};
    replay.track = menu_track_index;
    replay.ticks = recording.count;
    replay.rate = 20;
    for (u16 i = 0; i < 24; ++i) replay.configuration[i] = recording.configuration[i];
    replay.configuration[24] = replay.ticks;
    replay.configuration[25] = replay.ticks >> 8;
    if (recording.custom && !replay_saved_parent(&replay)) return REPLAY_SAVE_TRACK_FIRST;
    const char *name = "RACE    ";
    for (u16 i = 0; i < 8; ++i) replay.name[i] = name[i];
    SaveReplay old;
    if (!replace && save_replay_info(&editor_store, &old)) return REPLAY_SAVE_REPLACE;
    ReplayReader reader;
    SaveReplayState states[REPLAY_CHECKPOINT_SLOTS];
    u16 count=0;
    if (recording.practice) {
        u16 tick=replay_practice_snapshot_tick(&replay_history[0]);
        if (tick) states[count++]=(SaveReplayState){tick,(const u8 *)&replay_history[0]};
    } else {
        for (u16 i=0;i<replay_checkpoint_count;i++) {
            const ReplayPracticeSnapshot *snapshot=&replay_history[replay_checkpoint_order[i]];
            states[count++]=(SaveReplayState){replay_practice_snapshot_tick(snapshot),(const u8 *)snapshot};
        }
    }
    if (!save_replay_write_with_states(&editor_store,&replay,replay_save_input,&reader,states,count))
        return REPLAY_SAVE_FAILED;
    recording.saved_count = recording.count;
    return REPLAY_SAVE_OK;
}

void replay_reset_physics(void) { simulation_initialize(); }

static u16 same_id(const legacy_s8 *a, const legacy_s8 *b, u16 size) {
    for (u16 i = 0; i < size; i++)
        if (a[i] != b[i]) return 0;
    return 1;
}

static u16 replay_car_index(const legacy_s8 *id) {
    for (u16 car = 0; car < MENU_CAR_COUNT; car++) {
        const struct GAMEINFO *base = menu_initial_by_pair[car][0];
        if (same_id(id, base->game_playercarid, 4)) return car;
    }
    return MENU_CAR_COUNT;
}

static u16 replay_saved_info(SaveReplay *replay, struct GAMEINFO *config,
                             u16 *track, u16 *player, u16 *opponent) {
    if (!save_replay_info(&editor_store, replay) || !replay->ticks) return 0;
    /* v1 stores the original 22 byte fields followed by LE rate and length. */
    for (u16 i = 0; i < 22; i++) ((u8 *)config)[i] = replay->configuration[i];
    if ((u8)config->game_opponenttype > 6 || (u8)config->game_playermaterial >= 7 ||
        (u8)config->game_opponentmaterial >= 7 || (u8)config->game_playertransmission > 1 ||
        (u8)config->game_opponenttransmission > 1) return 0;
    *player = replay_car_index(config->game_playercarid);
    *opponent = config->game_opponenttype ? replay_car_index(config->game_opponentcarid) : 0;
    if (*player >= MENU_CAR_COUNT || *opponent >= MENU_CAR_COUNT) return 0;
    for (*track = 0; *track < MENU_TRACK_COUNT; ++*track) {
        const struct GAMEINFO *base = menu_initial_by_pair[*track * MENU_CAR_COUNT][0];
        if (same_id(config->game_trackname, base->game_trackname, 9))
            return replay->source || *track == replay->track;
    }
    return 0;
}

u16 replay_saved_available(void) {
    SaveReplay replay;
    struct GAMEINFO config;
    u16 track, player, opponent;
    return replay_saved_info(&replay, &config, &track, &player, &opponent);
}

u16 replay_read_saved_checkpoint(const SaveReplay *replay,u16 slot,ReplayPracticeSnapshot *out) {
    return save_replay_state_read(&editor_store,replay,slot,(u8 *)out);
}

u16 replay_saved_initialize(SaveReplay *replay) {
    struct GAMEINFO config;
    u16 track, player, opponent;
    if (!replay_saved_info(replay, &config, &track, &player, &opponent)) return 0;
    /* The editor rebuilds its entry snapshot when next opened. Use that idle
       buffer so this playback cannot replace the user's active track/draft. */
    if (replay->source && !save_track_read(&editor_store, replay->track, editor.entry)) return 0;
    menu_track_index = track;
    menu_car_index = menu_state.player_car = player;
    menu_state.player_paint = config.game_playermaterial;
    menu_state.player_manual = !config.game_playertransmission;
    menu_state.opponent = config.game_opponenttype;
    menu_opponent_index = menu_state.opponent ? menu_state.opponent - 1 : 0;
    menu_state.opponent_car = opponent;
    menu_state.opponent_paint = config.game_opponentmaterial;
    menu_state.opponent_manual = !config.game_opponenttransmission;
    editor_custom_active = replay->source;
    replay_reset_physics();
    return editor_custom_active == replay->source ? replay->ticks : 0;
}
