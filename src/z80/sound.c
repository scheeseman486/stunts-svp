#define Z80_AUDIO 1
#define PLAY_AUDIO 1
#include "../audio.c"
#include "../z80_protocol.h"
#define MB ((volatile u8 *)Z80_MAILBOX)
static void status(void) {
    u8 bank=MB[Z80_STATUS]^1;
    volatile u8 *p=&MB[bank?Z80_STATS1:Z80_STATS0];
    const u8 *ticks=(const u8 *)&audio_logic_ticks,*writes=(const u8 *)&audio_register_writes;
    for(u8 i=0;i<4;i++){p[i]=ticks[i];p[4+i]=writes[i];}
    p[8]=audio_fault;p[9]=audio_active_voices;p[10]=audio_peak_writes;
    MB[Z80_FAULT]=audio_fault;
    MB[Z80_STATUS]=bank;
}
void main(void) {
    audio_init(MB[Z80_REGION]?50:60);
    status();
    MB[Z80_READY]=Z80_MAGIC;
    for(;;) {
        if(MB[Z80_READ]!=MB[Z80_WRITE]) {
            u8 read=MB[Z80_READ];
            volatile u8 *p=&MB[Z80_RING+read*Z80_PACKET];
            if(p[0]==Z80_MUTE) audio_mute();
            else if(p[0]==Z80_RESET) audio_reset(0);
            else if(p[0]==Z80_STATE) {
                AudioCarState state;
                state.rpm=p[1]|((u16)p[2]<<8);state.speed=0;
                state.flags=p[3];state.crash=p[4];audio_submit(&state);
            } else audio_fault=2;
            status();
            MB[Z80_READ]=(read+1)&15;
        }
        u32 before=audio_logic_ticks;
        audio_service(0);
        if(before!=audio_logic_ticks||MB[Z80_FAULT]!=audio_fault)status();
    }
}
