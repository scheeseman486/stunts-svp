/* Controlled original KMS/AD15 execution, original allocator/envelopes and OPL2.
   Native pointer shim relocates a single <64 KiB fixture arena explicitly. */
#include <stdint.h>
#define main driver_fixture_main
#define audio_sequence_timer driver_fixture_timer
#define audio_write_far_pointer driver_fixture_pointer
#include "../third_party/restunts-bb11/src/restunts/tests/test-sdl3-audio.c"
#undef main
#undef audio_sequence_timer
#undef audio_write_far_pointer
void audio_sequence_timer(void);
legacy_u16 legacy_u16_div_or_zero(legacy_u16 a,legacy_u16 b){return b?a/b:0;}
static unsigned char arena[65536];
void *dos_memory_make_pointer(legacy_u16 seg,legacy_u16 off){if(!seg&&!off)return NULL;if(seg==0x1000)return arena+off;assert(seg==0x2000);return (unsigned char*)audio_channels+off;}
legacy_u16 dos_memory_pointer_segment(const void *p){if(!p)return 0;return (uintptr_t)p>=(uintptr_t)arena&&(uintptr_t)p<(uintptr_t)arena+65536?0x1000:0x2000;}
legacy_u16 dos_memory_pointer_offset(const void *p){if(!p)return 0;return (const unsigned char*)p-(dos_memory_pointer_segment(p)==0x1000?arena:(unsigned char*)audio_channels);}
legacy_s16 dos_data_stack_segments_match(void){return 1;}
legacy_u16 resource_read_u16le(const legacy_u8 *p){return LEGACY_READ_U16_LE(p);}
void sdl3_music_tick(void){}
void sdl3_music_sync(void){}
void sdl3_music_stop(void){}
int main(int argc,char **argv){
 assert(argc==5);FILE *f=fopen(argv[1],"rb");assert(f);unsigned char head[32];assert(fread(head,1,32,f)==32);assert(fread(arena,1,65536,f)==65536);fclose(f);
 unsigned hdr=LEGACY_READ_U16_LE(head),channels=head[2],ticks=atoi(argv[2]);
 assert(dos_audio_driver_initialize()==10&&adlib_ready);dos_audio_driver_binary=arena;dos_audio_uses_direct_channels=0;dos_audio_context_count=10;
 audio_bass_drum_resource=arena+LEGACY_READ_U16_LE(head+4);audio_snare_resource=arena+LEGACY_READ_U16_LE(head+6);audio_tom_resource=arena+LEGACY_READ_U16_LE(head+8);audio_ride_resource=arena+LEGACY_READ_U16_LE(head+10);audio_crash_resource=arena+LEGACY_READ_U16_LE(head+12);audio_closed_hihat_resource=arena+LEGACY_READ_U16_LE(head+14);audio_open_hihat_resource=arena+LEGACY_READ_U16_LE(head+16);
 audio_init_channel_range(0,15,0,0,127,0);for(unsigned i=0;i<10;i++){dos_audio_contexts[i].driver_channel=i;dos_audio_contexts[i].channel=255;}
 audio_music_rate=127;audio_effect_rate=127;audio_sequence_tick_period=128;audio_sequence_elapsed_ticks=0;audio_music_channel_count=channels;audio_music_active=audio_music_enabled=1;audio_suspended=0;
 audio_init_channel_range(0,channels-1,arena+hdr,8+arena[hdr+6]*4,127,32);audio_update_lock=0;
 FILE *pcm=fopen(argv[3],"wb"),*stats=fopen(argv[4],"w");assert(pcm&&stats);
 for(unsigned t=0;t<ticks;t++){
  audio_sequence_timer();legacy_s16 samples[441];adlib_generate_samples(samples,441);assert(fwrite(samples,2,441,pcm)==441);
  fprintf(stats,"%u",t);for(unsigned i=1;i<10;i++)fprintf(stats," %u %u %u %u",dos_audio_contexts[i].state,dos_audio_contexts[i].channel,adlib_voices[i-1].current_pitch,dos_memory_pointer_offset(adlib_voices[i-1].resource));fputc('\n',stats);
 }
 fclose(pcm);fclose(stats);dos_audio_shutdown();return 0;
}
