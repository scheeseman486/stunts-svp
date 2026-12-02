#ifndef STUNTS_AUDIO_H
#define STUNTS_AUDIO_H
#include "engine/types.h"
typedef struct { u16 rpm, speed; u8 flags, crash; } AudioCarState;
#ifdef PLAY_AUDIO
void audio_init(u16 refresh_rate);
void audio_reset(u32 refresh);
void audio_mute(void);
void audio_submit(const AudioCarState *state);
void audio_service(u32 refresh);
void simulation_audio_state(AudioCarState *state);
extern u16 audio_fault, audio_active_voices, audio_peak_writes;
extern u32 audio_logic_ticks, audio_register_writes;
#endif
#endif
