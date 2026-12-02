/* 68000 transport only. Sound code, tables and stack live in Z80 RAM.
   The Z80 exclusively owns YM2612 ports, including the shared address latch. */
#include "audio.h"
#include "z80_protocol.h"
#include "sound_driver.h"
#include "z80_ram_image.h"
#define BUS (*(volatile u16 *)0xa11100)
#define RESET (*(volatile u16 *)0xa11200)
#define RAM ((volatile u8 *)0xa00000)
#define MB (RAM + Z80_MAILBOX)
u16 audio_fault, audio_active_voices, audio_peak_writes;
u32 audio_logic_ticks, audio_register_writes;
static volatile u32 reset_refresh;
static u16 launched;
static u16 acquire(void) {
    u16 sr,timeout=65535;
    __asm__ volatile("move.w %%sr,%0\n\tmove.w #0x2700,%%sr":"=d"(sr)::"memory","cc");
    BUS=0x100;
    while(BUS&0x100) if(!--timeout){audio_fault=1;break;}
    return sr;
}
static void release(u16 sr) {
    BUS=0;
    __asm__ volatile("move.w %0,%%sr"::"d"(sr):"memory","cc");
}
static u32 little(const volatile u8 *p) {
    return (u32)p[0]|((u32)p[1]<<8)|((u32)p[2]<<16)|((u32)p[3]<<24);
}
static void snapshot(void) {
    const volatile u8 *p=MB+(MB[Z80_STATUS]?Z80_STATS1:Z80_STATS0);
    audio_logic_ticks=little(p);audio_register_writes=little(p+4);
    audio_fault|=MB[Z80_FAULT];audio_active_voices=p[9];audio_peak_writes=p[10];
}
static void breathe(void) {
    /* ACK waits always release BUSREQ, allowing sound instructions to run. */
    for(u16 i=0;i<16;i++)__asm__ volatile("nop");
}
static void send(u16 command,const AudioCarState *state,u16 wait) {
    if(!launched||audio_fault)return;
    u16 timeout=10000,next=0;
    for(;;) {
        u16 sr=acquire();
        if(audio_fault){release(sr);return;}
        u16 write=MB[Z80_WRITE];next=(write+1)&15;
        if(next!=MB[Z80_READ]) {
            volatile u8 *p=MB+Z80_RING+write*Z80_PACKET;
            p[0]=command;
            if(state){p[1]=state->rpm;p[2]=state->rpm>>8;p[3]=state->flags;p[4]=state->crash;}
            MB[Z80_WRITE]=next; /* Publish only the completed packet. */
            snapshot();release(sr);break;
        }
        release(sr);if(!--timeout){audio_fault=2;return;}breathe();
    }
    if(wait) {
        timeout=10000;
        for(;;) {
            breathe();u16 sr=acquire(),done=MB[Z80_READ]==next;
            snapshot();release(sr);
            if(done||audio_fault)return;
            if(!--timeout){audio_fault=3;return;}
        }
    }
}
void audio_init(u16 rate) {
    u16 sr=acquire();
    if(audio_fault){release(sr);return;}
    /* Z80 RAM is accessible only with RESET released and BUSACK granted.
       Copy first; pulse RESET only after the complete image/mailbox is in RAM. */
    z80_install_image(RAM, z80_sound_image, sizeof(z80_sound_image));
    MB[Z80_REGION]=rate==50;
    RESET=0;breathe();RESET=0x100;release(sr);
    for(u16 timeout=10000;timeout;timeout--) {
        breathe();sr=acquire();u16 ready=MB[Z80_READY]==Z80_MAGIC;
        snapshot();release(sr);
        if(ready){launched=1;return;}
        if(audio_fault)return;
    }
    audio_fault=4;
}
void audio_reset(u32 refresh){reset_refresh=refresh;send(Z80_RESET,0,1);}
void audio_mute(void){send(Z80_MUTE,0,1);}
void audio_submit(const AudioCarState *state){send(Z80_STATE,state,0);}
