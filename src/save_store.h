#ifndef STUNTS_SAVE_STORE_H
#define STUNTS_SAVE_STORE_H
#include "engine/types.h"
#define SAVE_BYTES 32768u
#define SAVE_SLOTS 8
#define SAVE_RECORDS 9
#define SAVE_TRACK_BYTES 1802
#define SAVE_TRACK_HEADER 64u
#define SAVE_RECORD_BYTES (SAVE_TRACK_HEADER + SAVE_TRACK_BYTES)
#define SAVE_REPLAY_START (SAVE_RECORDS * SAVE_RECORD_BYTES)
#define SAVE_REPLAY_HEADER 128u
#define SAVE_REPLAY_TICKS 12000u
#define SAVE_REPLAY_BYTES (SAVE_REPLAY_HEADER + SAVE_REPLAY_TICKS)
#define SAVE_SCORES_START (SAVE_REPLAY_START + SAVE_REPLAY_BYTES)
#define SAVE_LEGACY_RECORD_BYTES 2048u
#define SAVE_LEGACY_REPLAY_START (SAVE_RECORDS * SAVE_LEGACY_RECORD_BYTES)
#define SAVE_LEGACY_SCORES_START (SAVE_LEGACY_REPLAY_START + 12288u)
#define SAVE_LAYOUT_TAG_OFFSET 34u
#define SAVE_LAYOUT_TAG "SVPSAVE3"
#define SAVE_LAYOUT_V2_TAG "SVPSAVE2"
#define SAVE_FORMAT_TAG "SVPSAVEF"
#define SAVE_LAYOUT_TAG_BYTES (sizeof(SAVE_LAYOUT_TAG)-1u)
#define SAVE_SCORE_STOCK_TRACKS 7
#define SAVE_SCORE_TRACKS (SAVE_SCORE_STOCK_TRACKS + SAVE_SLOTS)
#define SAVE_SCORE_COUNT 5
#define SAVE_SCORE_BANK_BYTES (12u + SAVE_SCORE_COUNT * 8u)
#define SAVE_SCORE_OPPONENT_BYTES SAVE_SCORE_COUNT
#define SAVE_SCORE_RECORD_BYTES (SAVE_SCORE_BANK_BYTES + SAVE_SCORE_OPPONENT_BYTES)
#define SAVE_OLD_SCORES_BYTES (2u * SAVE_SCORE_TRACKS * SAVE_SCORE_RECORD_BYTES)
#define SAVE_SCORE_JOURNAL (SAVE_SCORES_START + SAVE_SCORE_TRACKS * SAVE_SCORE_RECORD_BYTES)
#define SAVE_SCORES_BYTES ((SAVE_SCORE_TRACKS + 1u) * SAVE_SCORE_RECORD_BYTES + 2u)
#define SAVE_REPLAY_STATES 4u
#define SAVE_REPLAY_STATE_BYTES 800u
#define SAVE_REPLAY_STATE_HEADER_END 101u
typedef struct {u16 track;u32 revision_hi,revision_lo;} SaveScoreTrack;
typedef struct {u16 ticks;u8 car,manual;char name[9];u8 opponent,opponent_car,won;} SaveScore;
enum { SAVE_EMPTY, SAVE_TRACK, SAVE_DELETED, SAVE_DAMAGED };
typedef struct {
    u8 state, physical;
    u32 generation, revision_hi, revision_lo;
    char name[9];
} SaveSlot;
typedef struct {
    u8 (*read)(u16 address);
    u16 (*write)(u16 address, u8 value);
    SaveSlot slots[SAVE_SLOTS];
} SaveStore;
typedef struct {
    u16 source, track, ticks, rate;
    u32 revision_hi, revision_lo;
    char name[9];
    u8 configuration[26];
    u16 state_count, state_ticks[SAVE_REPLAY_STATES];
    u32 state_crc[SAVE_REPLAY_STATES];
} SaveReplay;
typedef struct {u16 tick;const u8 *data;} SaveReplayState;
u16 save_migrate(SaveStore *);
u16 save_format_pending(SaveStore *);
u16 save_format(SaveStore *);
void save_scan(SaveStore *);
#ifdef H40_OPTIONS
typedef struct {u32 crc,stamp;u16 record,offset;} SaveDirectoryScan;
void save_directory_begin(SaveStore *,SaveDirectoryScan *);
void save_directory_step(SaveStore *,SaveDirectoryScan *);
void save_directory_resume(SaveStore *,SaveDirectoryScan *);
#endif
u16 save_track_read(SaveStore *, u16 slot, u8 *track);
/* For an interactive picker that already owns the validated directory. */
u16 save_track_read_indexed(SaveStore *, u16 slot, u8 *track);
u16 save_track_write(SaveStore *, u16 slot, const char name[8], const u8 *track);
u16 save_track_delete(SaveStore *, u16 slot);
/* The caller owns the validated directory for this interactive list. */
u16 save_track_delete_indexed(SaveStore *, u16 slot);
u16 save_name_valid(const char name[8]);
/* source=0: ROM track, source=1: save slot. ROM identity is checked by caller. */
u16 save_replay_info(SaveStore *, SaveReplay *);
u16 save_replay_write(SaveStore *, const SaveReplay *, const u8 *inputs);
typedef u8 (*SaveReplayInput)(void *context, u16 tick);
u16 save_replay_write_from(SaveStore *, const SaveReplay *, SaveReplayInput, void *);
u16 save_replay_write_with_states(SaveStore *,const SaveReplay *,SaveReplayInput,void *,
                                 const SaveReplayState *,u16 count);
u16 save_replay_state_read(SaveStore *,const SaveReplay *,u16 slot,u8 *data);
u16 save_replay_read(SaveStore *, u8 *inputs, u16 capacity);
void save_scores_read(SaveStore *,const SaveScoreTrack *,SaveScore scores[SAVE_SCORE_COUNT]);
u16 save_score_submit(SaveStore *,const SaveScoreTrack *,const SaveScore *);
u16 save_scores_reset(SaveStore *);
u8 cartridge_save_read(u16);
const volatile u8 *cartridge_save_bytes(u16);
u16 cartridge_save_write(u16, u8);
u16 cartridge_save_probe(void);
u16 cartridge_save_format_pending(void);
u16 cartridge_save_format(void);
#endif
