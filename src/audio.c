/* Original AD15 SFX control model. Host builds retain the 68000 reference;
   Z80 builds use RAM-only lookup tables and assembly kernels with exactly the
   same integer results. YM timer B schedules the original 100 Hz sequencer. */
#include "audio.h"
#ifdef Z80_AUDIO
#include "audio_z80_assets.h"
#else
#include "audio_assets.h"
#endif
#ifdef Z80_AUDIO
typedef u8 small;
#else
typedef u16 small;
#endif
enum { ENGINE, START, STOP, BLOW, CRASH, SKID, GRAVEL, BUMP, SCRAPE, NONE = 255 };
typedef struct {
    u8 id, active, patch, trigger, key, envelope, direction, mod_tick;
    u16 remaining, level, mod_delay, mod_count, mod_limit, mod_step, age;
    s16 modulation;
    u16 last_pitch, priority;
#ifdef Z80_AUDIO
    u8 last_volume;
    u16 last_source_pitch;
#endif
} Voice;
#ifdef Z80_AUDIO
#include <stddef.h>
typedef char checked_voice_layout[(sizeof(Voice)==31 && offsetof(Voice,remaining)==8 &&
    offsetof(Voice,level)==10 && offsetof(Voice,modulation)==22 &&
    offsetof(Voice,last_pitch)==24 && offsetof(Voice,last_volume)==28 &&
    offsetof(Voice,last_source_pitch)==29)?1:-1];
#endif
static Voice voices[6];
#ifndef Z80_AUDIO
static u8 registers[2][256], valid[2][256];
#endif
static u16 region, refresh_rate, running, crash_latched, noise_level, timer_base;
static u32 timer_phase, timer_remainder;
static u32 reset_refresh, time_ticks;
static u16 target_pitch, target_volume;
static u16 last_noise = 65535;
static u32 current_pitch;
#ifdef Z80_AUDIO
static u16 current_volume;
#else
static u32 current_volume;
#endif
u16 audio_fault, audio_active_voices, audio_peak_writes;
u32 audio_logic_ticks, audio_register_writes;
u32 audio_catchup_ticks;
#ifdef AUDIO_HOST
extern void audio_host_write(u16 bank, u16 reg, u16 value);
extern void audio_host_psg(small value);
extern u16 audio_host_timer(void);
#else
#define BYTE(a) (*(volatile u8 *)(a))
#endif
#ifdef Z80_AUDIO
static u16 word(const u8 *p) __naked {
    __asm
    ld e,(hl)
    inc hl
    ld d,(hl)
    ret
    __endasm;
}
#else
static u16 word(const u8 *p) { return p[0] | ((u16)p[1] << 8); }
#endif
#ifdef Z80_AUDIO
/* SDCC register ABI: bank=A, register=L, value/force on stack (callee pop).
   Only the sound CPU writes YM ports. Bounded hardware BUSY polling; IX saved. */
static void write_fm(small bank,small reg,small value,small force) __naked {
    __asm
    push ix
    ld ix,#0
    add ix,sp
    ld c,a
    ld e,l
    ld d,4(ix)
    ld hl,(_audio_fault)
    ld a,h
    or l
    jr nz,00003$
    ld hl,#4096
00001$:
    ld a,(#0x4000)
    and #0x80
    jr z,00002$
    dec hl
    ld a,h
    or l
    jr nz,00001$
    ld hl,#1
    ld (_audio_fault),hl
    jr 00003$
00002$:
    ld a,c
    add a,a
    ld l,a
    ld h,#0x40
    ld (hl),e
    inc l
    ld (hl),d
    ld hl,#_audio_register_writes
    inc (hl)
    jr nz,00003$
    inc hl
    inc (hl)
    jr nz,00003$
    inc hl
    inc (hl)
    jr nz,00003$
    inc hl
    inc (hl)
00003$:
    pop ix
    pop hl
    inc sp
    inc sp
    jp (hl)
    __endasm;
}
#else
static void write_fm(small bank, small reg, small value, small force) {
    if (audio_fault || (!force && valid[bank][reg] && registers[bank][reg] == value)) return;
#ifdef AUDIO_HOST
    audio_host_write(bank, reg, value);
#else
    u16 timeout = 4096;
    /* Sega's sound-access bulletin requires status reads at $4000, not $4001. */
    while (BYTE(
#ifdef Z80_AUDIO
        0x4000
#else
        0xa04000
#endif
    ) & 0x80)
        if (!--timeout) { audio_fault = 1; return; }
#ifdef Z80_AUDIO
    BYTE(0x4000 + bank * 2) = reg;
    BYTE(0x4001 + bank * 2) = value;
#else
    BYTE(0xa04000 + bank * 2) = reg;
    BYTE(0xa04001 + bank * 2) = value;
#endif
#endif
    registers[bank][reg] = value;
    valid[bank][reg] = 1;
    audio_register_writes++;
}
#endif
static void psg(small value) {
#ifdef AUDIO_HOST
    audio_host_psg(value);
#else
#ifdef Z80_AUDIO
    BYTE(0x7f11) = value;
#else
    BYTE(0xc00011) = value;
#endif
#endif
}
static void key(small channel, small on) {
    write_fm(0, 0x28, (channel < 3 ? channel : channel + 1) | (on ? 0x30 : 0), 1);
}
#ifdef Z80_AUDIO
static const u8 patch_registers[16]={0xb0,0x30,0x40,0x50,0x60,0x70,0x80,0x90,0x38,0x48,0x58,0x68,0x78,0x88,0x98,0xb4};
static void patch(small channel,u8 id) __naked {
    __asm
    push ix
    ld c,a
    ld h,#0
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    ld de,#_audio_patches
    add hl,de
    push hl
    ld iy,#0x4000
    ld b,#0x28
    ld a,c
    cp #3
    jr c,00001$
    inc a
00001$:
    call 00010$
    ld a,c
    cp #3
    jr c,00002$
    sub #3
    ld c,a
    ld iy,#0x4002
00002$:
    ld ix,#_patch_registers
    pop hl
    ld d,#16
00003$:
    ld a,0(ix)
    add a,c
    ld b,a
    ld a,(hl)
    call 00010$
    inc hl
    inc ix
    dec d
    jr nz,00003$
    pop ix
    ret
00010$:
    push af
    push de
    ld de,#4096
00011$:
    ld a,(#0x4000)
    and #0x80
    jr z,00012$
    dec de
    ld a,d
    or e
    jr nz,00011$
    ld a,#1
    ld (_audio_fault),a
    pop de
    pop af
    ret
00012$:
    ld 0(iy),b
    pop de
    pop af
    ld 1(iy),a
    push hl
    ld hl,#_audio_register_writes
    inc (hl)
    jr nz,00013$
    inc hl
    inc (hl)
    jr nz,00013$
    inc hl
    inc (hl)
    jr nz,00013$
    inc hl
    inc (hl)
00013$:
    pop hl
    ret
    __endasm;
}
#else
/* Shared static conversion data; control sequencing remains independently tested. */
static void patch(small channel, u8 id) {
    static const u8 regs[16]={0xb0,0x30,0x40,0x50,0x60,0x70,0x80,0x90,0x38,0x48,0x58,0x68,0x78,0x88,0x98,0xb4};
    small bank=channel<3?0:1,ch=channel<3?channel:channel-3;
    key(channel,0);
    for(small n=0;n<16;n++)write_fm(bank,regs[n]+ch,audio_patches[id][n],0);
}
#endif
static void start_voice(small channel, small id, small priority) {
    Voice zero = {0}, *v = voices + channel;
    *v = zero;
    v->active = v->patch = v->trigger = v->key = 1;
    v->id = id; v->priority = priority; v->last_pitch = 65535;
#ifdef Z80_AUDIO
    v->last_volume=255;v->last_source_pitch=65535;
#endif
    const u8 *p = audio_instruments[id];
    /* Original context initializes fade_out_flag to duration - 1. */
    v->remaining = id == ENGINE || id == SKID ? 65535 : audio_note_durations[id] - 1;
    v->level = word(p + 28); v->envelope = 1;
    v->mod_delay = word(p + 42); v->mod_count = word(p + 44);
    v->mod_limit = word(p + 46); v->mod_step = word(p + 48);
    v->direction = p[52];
}
static void release_voice(Voice *v) {
    if (v->active && v->key) {
        v->key = 0; v->trigger = 1; v->envelope = 4;
    }
}
static void impact(small id, small priority) {
    small candidate = 6;
    for (small i = 2; i < 6; i++) {
        Voice *v = voices + i;
        if (!v->active) { candidate = i; break; }
        if (v->priority <= priority && (candidate == 6 ||
            v->priority < voices[candidate].priority ||
            (v->priority == voices[candidate].priority && v->age > voices[candidate].age)))
            candidate = i;
    }
    if (candidate != 6) start_voice(candidate, id, priority);
}
void audio_submit(const AudioCarState *state) {
    if (!running) return;
    target_pitch = state->rpm / audio_instruments[ENGINE][14] +
                   ((u16)audio_instruments[ENGINE][15] << 4);
    target_volume = 127;
    if ((state->crash == 1 || state->crash == 2) && !crash_latched) {
        crash_latched = 1;
        impact(CRASH, 100);
    }
    if ((state->flags & 1) && !crash_latched) {
        if (!voices[0].active || !voices[0].key) start_voice(0, ENGINE, 127);
    } else release_voice(voices);
    if (!crash_latched && (state->flags & 2)) {
        if (!voices[1].active || !voices[1].key) start_voice(1, SKID, 64);
    } else release_voice(voices + 1);
    /* Quiet PSG texture leaves the softened FM squeal intact. Gravel keeps
       its stronger noise; crash/menu mute and skid release silence this lane. */
    noise_level = crash_latched ? 15 : (state->flags & 4) ? 5 :
                  (state->flags & 2) ? 13 : 15;
    if (!crash_latched) {
        if (state->flags & 16) impact(SCRAPE, 64);
        if (state->flags & 32) impact(BUMP, 64);
    }
}
#ifdef Z80_AUDIO
/* Voice offsets are checked by the instruction-level regression harness.
   Shipped envelopes use nonnegative limits below 0x8000; test sign before
   unsigned subtraction so a release/decay underflow retains DOS semantics. */
static void logic_voice(Voice *v) __naked {
    __asm
    push ix
    push hl
    pop ix
    ld l,0(ix)
    ld h,#0
    add hl,hl
    ld de,#_audio_instruments
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    push de
    pop iy
    inc 20(ix)
    jr nz,00001$
    inc 21(ix)
00001$:
    ld a,4(ix)
    or a
    jr z,00004$
    ld l,8(ix)
    ld h,9(ix)
    ld a,l
    and h
    inc a
    jr z,00004$
    ld a,l
    or h
    jr z,00003$
    dec hl
    ld 8(ix),l
    ld 9(ix),h
    jr 00004$
00003$:
    ld 4(ix),#0
    ld 3(ix),#1
    ld 5(ix),#4
00004$:
    ld l,10(ix)
    ld h,11(ix)
    ld a,5(ix)
    cp #1
    jr nz,00008$
    ld e,32(iy)
    ld d,33(iy)
    add hl,de
    bit 7,h
    jr nz,00008$
    ld e,30(iy)
    ld d,31(iy)
    or a
    sbc hl,de
    add hl,de
    jr c,00008$
    ex de,hl
    ld 5(ix),#2
    ld e,36(iy)
    ld d,37(iy)
    push hl
    ex de,hl
    or a
    sbc hl,de
    pop hl
    jr c,00008$
    ld 5(ix),#3
00008$:
    ld a,5(ix)
    cp #2
    jr nz,00010$
    ld e,34(iy)
    ld d,35(iy)
    or a
    sbc hl,de
    ld e,36(iy)
    ld d,37(iy)
    bit 7,h
    jr nz,00009$
    or a
    sbc hl,de
    add hl,de
    jr c,00009$
    jr nz,00010$
00009$:
    ex de,hl
    ld 5(ix),#3
00010$:
    ld a,5(ix)
    cp #3
    jr nz,00011$
    ld a,36(iy)
    or 37(iy)
    jr nz,00011$
    ld 5(ix),#4
00011$:
    ld a,5(ix)
    cp #4
    jr nz,00014$
    ld e,38(iy)
    ld d,39(iy)
    or a
    sbc hl,de
    bit 7,h
    jr nz,00013$
    ld a,h
    or l
    jr nz,00014$
00013$:
    ld hl,#0
    ld 1(ix),#0
    ld 4(ix),#0
    ld 3(ix),#1
00014$:
    ld 10(ix),l
    ld 11(ix),h
    ld a,40(iy)
    or a
    jp z,00030$
    ld l,12(ix)
    ld h,13(ix)
    ld a,l
    or h
    jr z,00016$
    dec hl
    ld 12(ix),l
    ld 13(ix),h
    jp 00030$
00016$:
    ld l,14(ix)
    ld h,15(ix)
    ld a,l
    or h
    jp z,00030$
    ld a,h
    cp #0x7f
    jr nz,00017$
    ld a,l
    cp #0xff
    jr z,00018$
00017$:
    dec hl
    ld 14(ix),l
    ld 15(ix),h
00018$:
    ld a,7(ix)
    or a
    jr z,00019$
    dec 7(ix)
    jp 00030$
00019$:
    ld a,41(iy)
    ld 7(ix),a
    ld l,22(ix)
    ld h,23(ix)
    ld e,18(ix)
    ld d,19(ix)
    ld a,6(ix)
    cp #2
    jr z,00020$
    add hl,de
    jr 00021$
00020$:
    or a
    sbc hl,de
00021$:
    ld 22(ix),l
    ld 23(ix),h
    bit 7,h
    jr z,00022$
    xor a
    sub l
    ld l,a
    sbc a,a
    sub h
    ld h,a
00022$:
    ld e,16(ix)
    ld d,17(ix)
    or a
    sbc hl,de
    jr c,00030$
    ld a,6(ix)
    cp #2
    jr nz,00024$
    bit 0,52(iy)
    jr z,00026$
    ld 6(ix),#1
    jp 00030$
00024$:
    bit 1,52(iy)
    jr z,00026$
    ld 6(ix),#2
    jp 00030$
00026$:
    ld 22(ix),#0
    ld 23(ix),#0
00030$:
    pop ix
    ret
    __endasm;
}
#else
static void logic_voice(Voice *v) {
        v->age++;
        if (v->remaining != 65535 && v->key) {
            if (v->remaining) v->remaining--;
            else release_voice(v);
        }
        const u8 *p = audio_instruments[v->id];
        /* Original context envelope stages can advance in the same tick. */
        if (v->envelope == 1) {
            v->level += word(p + 32);
            if ((s16)v->level >= (s16)word(p + 30)) {
                v->level = word(p + 30);
                v->envelope = word(p + 36) >= v->level ? 3 : 2;
            }
        }
        if (v->envelope == 2) {
            v->level -= word(p + 34);
            if ((s16)v->level <= (s16)word(p + 36)) {
                v->level = word(p + 36); v->envelope = 3;
            }
        }
        if (v->envelope == 3 && !word(p + 36)) v->envelope = 4;
        if (v->envelope == 4) {
            v->level -= word(p + 38);
            if ((s16)v->level <= 0) {
                v->level = 0; v->active = 0; v->key = 0; v->trigger = 1;
            }
        }
        if (p[40] && v->mod_delay) v->mod_delay--;
        else if (p[40] && v->mod_count) {
            if (v->mod_count != 32767) v->mod_count--;
            if (v->mod_tick) v->mod_tick--;
            else {
                v->mod_tick = p[41];
                v->modulation += v->direction == 2 ? -(s16)v->mod_step : (s16)v->mod_step;
                s16 m = v->modulation;
                u16 magnitude = m < 0 ? -m : m;
                if (magnitude >= v->mod_limit) {
                    if (v->direction == 2 && (p[52] & 1)) v->direction = 1;
                    else if (v->direction != 2 && (p[52] & 2)) v->direction = 2;
                    else v->modulation = 0;
                }
            }
        }
}
#endif
#ifdef Z80_AUDIO
static void smooth(void) __naked {
    __asm
    ld hl,(_current_pitch)
    ld e,l
    ld d,h
    ld a,(_current_pitch+2)
    ld b,a
    ld a,l
    and #7
    ld c,a
    ld a,b
    srl a
    rr h
    rr l
    srl a
    rr h
    rr l
    srl a
    rr h
    rr l
    ld a,c
    or a
    jr z,00001$
    inc hl
00001$:
    ex de,hl
    or a
    sbc hl,de
    ld a,b
    sbc a,#0
    ld bc,(_target_pitch)
    sla c
    rl b
    add hl,bc
    adc a,#0
    ld (_current_pitch),hl
    ld (_current_pitch+2),a
    ld hl,(_current_volume)
    ld e,l
    ld d,h
    ld a,l
    and #7
    ld c,a
    srl h
    rr l
    srl h
    rr l
    srl h
    rr l
    ld a,c
    or a
    jr z,00002$
    inc hl
00002$:
    ex de,hl
    or a
    sbc hl,de
    ld bc,(_target_volume)
    sla c
    rl b
    add hl,bc
    ld (_current_volume),hl
    ret
    __endasm;
}
#endif
static void logic(void) {
    audio_logic_ticks++;
#ifdef Z80_AUDIO
    smooth();
#else
    current_pitch = (((current_pitch << 3) - current_pitch) + ((u32)target_pitch << 4)) >> 3;
    current_volume = (current_volume * 7 + (target_volume << 4)) >> 3;
#endif
    for(small i=0;i<6;i++) if(voices[i].active) logic_voice(voices+i);
}

#ifdef Z80_AUDIO
static u16 engine_pitch(Voice *v) {
    static u16 previous_raw=65535,previous_value;
    u16 raw=current_pitch>>4;
    if(raw!=previous_raw) {
        previous_raw=raw;
        u8 block=raw>3118?4:raw>1559?3:raw>779?2:raw>389?1:0;
        previous_value=(engine_ratio(raw)>>block)|((u16)block<<10);
    }
    return (previous_value+v->modulation)&8191;
}
static u16 pitch_value(Voice *v) __naked {
    __asm
    ld a,(hl)
    or a
    jp z,_engine_pitch
    ld c,a
    ld b,#0
    push hl
    ld h,b
    ld l,c
    add hl,hl
    ld de,#_audio_note_pitches
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    pop hl
    ld a,c
    cp #5
    jr nz,00001$
    ld bc,#22
    add hl,bc
    ld c,(hl)
    inc hl
    ld b,(hl)
    ex de,hl
    add hl,bc
    ex de,hl
00001$:
    ld a,d
    and #0x1f
    ld d,a
    ret
    __endasm;
}
#else
static u16 pitch_value(Voice *v) {
    static const u16 notes[12] = {81,86,91,96,102,108,114,121,128,136,144,153};
    u16 value;
    if (v->id == ENGINE) {
#ifdef Z80_AUDIO
        static u16 previous_raw=65535,previous_value;
        u16 raw=current_pitch>>4;
        if(raw==previous_raw) value=previous_value;
        else {
        previous_raw=raw;
#endif
        u32 numerator = (current_pitch >> 4) << 16;
        u16 block = 0;
        while (numerator > 511UL * 50000 && block < 7) { numerator >>= 1; block++; }
        #ifdef Z80_AUDIO
        u16 quotient=0;
        u32 divisor=50000UL<<8;
        for(u8 bits=9;bits;bits--){quotient<<=1;if(numerator>=divisor){numerator-=divisor;quotient|=1;}divisor>>=1;}
        value=quotient | (block<<10);
        previous_value=value;
        }
#else
        value = (u16)(numerator / 50000) | (block << 10);
#endif
    } else {
#ifdef Z80_AUDIO
        value = audio_note_pitches[v->id];
#else
        u16 note = (u8)(audio_notes[v->id] + (s8)audio_instruments[v->id][16]);
        value = (((note / 12) & 7) << 10) | notes[note % 12];
#endif
    }
    if (audio_instruments[v->id][40] == 0x90) value += v->modulation;
    value += (s8)audio_instruments[v->id][17];
    return value & 8191;
}
#endif
#ifdef Z80_AUDIO
static u8 publishing_channel;
static u8 patch_cache[6]={255,255,255,255,255,255};
/* Precomputed TL curves retain every original integer rounding step. */
static void publish_levels(small volume,Voice *v) __naked {
    __asm
    push ix
    push de
    pop ix
    ld 28(ix),a
    ld c,a
    ld a,0(ix)
    add a,a
    ld l,a
    ld h,#0
    ld de,#_audio_level_ids
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    push de
    ld a,e
    call 00010$
    ld e,a
    ld a,#0x40
    call 00020$
    pop de
    ld a,d
    call 00010$
    ld e,a
    ld a,#0x48
    call 00020$
    pop ix
    ret
00010$:
    bit 7,a
    jr z,00011$
    and #127
    ret
00011$:
    srl a
    ld h,a
    ld l,#0
    rr l
    ld e,c
    ld d,#0
    add hl,de
    ld de,#_audio_volume_levels
    add hl,de
    ld a,(hl)
    ret
00020$:
    push bc
    ld b,a
    ld a,(_publishing_channel)
    ld c,#0
    cp #3
    jr c,00021$
    sub #3
    inc c
00021$:
    add a,b
    ld b,a
    ld l,e
    ld h,#0
    push hl
    ld l,b
    ld a,c
    call _write_fm
    pop bc
    ret
    __endasm;
}
static void publish_voice(small i,Voice *v) __naked {
    __asm
    push ix
    push de
    pop ix
    ld (_publishing_channel),a
    ld a,1(ix)
    or 3(ix)
    jp z,00009$
    ld a,2(ix)
    or a
    jr z,00001$
    ld a,(_publishing_channel)
    ld c,a
    ld b,#0
    ld hl,#_patch_cache
    add hl,bc
    ld a,0(ix)
    cp (hl)
    jr nz,00012$
    ld a,c
    ld l,#0
    call _key
    jr 00013$
00012$:
    ld (hl),a
    ld l,a
    ld a,c
    call _patch
00013$:
    ld 2(ix),#0
00001$:
    ld a,1(ix)
    or a
    jp z,00006$
    ld hl,#_audio_active_voices
    inc (hl)
    push ix
    pop hl
    call _pitch_value
    ld a,e
    cp 29(ix)
    jr nz,00002$
    ld a,d
    cp 30(ix)
    jr z,00004$
00002$:
    ld 29(ix),e
    ld 30(ix),d
    ld a,d
    and #0x1c
    add a,a
    push af
    ld a,d
    and #3
    ld d,a
    ld hl,(_region)
    call _z80_frequency
    pop af
    or d
    ld d,a
    ld 24(ix),e
    ld 25(ix),d
    push de
    ld e,d
    ld a,#0xa4
    call 00010$
    pop de
    ld a,#0xa0
    call 00010$
00004$:
    ld hl,(_current_volume)
    srl h
    rr l
    srl h
    rr l
    srl h
    rr l
    srl h
    rr l
    ld a,(_publishing_channel)
    or a
    ld a,l
    jr z,00005$
    cp #10
    jr c,00005$
    sub #10
00005$:
    cp 28(ix)
    jr z,00006$
    push ix
    pop de
    call _publish_levels
00006$:
    ld a,3(ix)
    or a
    jr z,00009$
    ld a,(_publishing_channel)
    ld l,#0
    call _key
    ld a,1(ix)
    or a
    jr nz,00014$
    ; AD15 end_context mutes both operators. Key-off alone can ring for
    ; seconds on the YM2612 with the authored low release-rate patches.
    ld e,#127
    ld a,#0x40
    call 00010$
    ld e,#127
    ld a,#0x48
    call 00010$
00014$:
    ld a,4(ix)
    or a
    jr z,00008$
    ld a,(_publishing_channel)
    ld l,#1
    call _key
00008$:
    ld 3(ix),#0
00009$:
    pop ix
    ret
00010$:
    ld b,a
    ld a,(_publishing_channel)
    ld c,#0
    cp #3
    jr c,00011$
    sub #3
    inc c
00011$:
    add a,b
    ld b,a
    ld l,e
    ld h,#1
    push hl
    ld l,b
    ld a,c
    call _write_fm
    ret
    __endasm;
}
#else
static void publish_voice(small i,Voice *v) {
        if (!v->active && !v->trigger) return;
        small bank = i < 3 ? 0 : 1, ch = i < 3 ? i : i - 3;
        const u8 *p = audio_instruments[v->id];
        if (v->patch) { patch(i, v->id); v->patch = 0; }
        if (v->active) {
            audio_active_voices++;
            u16 pitch = pitch_value(v);
            u16 frequency =
#ifdef Z80_AUDIO
                z80_frequency(region, pitch & 1023)
#else
                audio_frequencies[region][pitch & 1023]
#endif
                | ((pitch >> 10) << 11);
            if (frequency != v->last_pitch) {
                /* The high-frequency latch is shared, so always write BOTH
                   bytes in order. Independent per-register caching is unsafe. */
                write_fm(bank, 0xa4 + ch, frequency >> 8, 1);
                write_fm(bank, 0xa0 + ch, frequency & 255, 1);
                v->last_pitch = frequency;
            }
            u16 volume = current_volume >> 4;
            if (i && volume >= 10) volume -= 10;
#ifdef Z80_AUDIO
            if(volume!=v->last_volume) {
                v->last_volume=volume;
#endif
            for (small op = 0; op < 2; op++) {
                u8 selector=audio_level_ids[v->id][op];
                u16 level=selector&128?selector&127:audio_volume_levels[selector][volume];
                write_fm(bank,0x40+ch+op*8,level,0);
            }
#ifdef Z80_AUDIO
            }
#endif
        }
        if (v->trigger) {
            key(i, 0);
            if (v->key) key(i, 1);
            else if (!v->active) {
                /* Original AD15 end_context explicitly silences both operators. */
                write_fm(bank, 0x40 + ch, 127, 0);
                write_fm(bank, 0x48 + ch, 127, 0);
            }
            v->trigger = 0;
        }
}
#endif
static void publish(void) {
    u32 before = audio_register_writes;
    audio_active_voices = 0;
    for(small i=0;i<6;i++) publish_voice(i,voices+i);
    if (noise_level != last_noise) {
        /* Fast white noise adds treble to paved skids; gravel keeps its clock. */
        psg(noise_level == 13 ? 0xe4 : 0xe5);
        psg(0xf0 | noise_level); last_noise = noise_level;
    }
    u16 writes = audio_register_writes - before;
    if (writes > audio_peak_writes) audio_peak_writes = writes;
}
static void timer_period(void) {
    u16 period = timer_base;
    timer_phase += timer_remainder;
    if (timer_phase >= 230400) { timer_phase -= 230400; period++; }
    write_fm(0, 0x26, 256 - period, 0);
}
void audio_service(u32 refresh) {
    if (!running || audio_fault) return;
#ifdef AUDIO_HOST
    if (!audio_host_timer()) return;
#else
    if (!(BYTE(
#ifdef Z80_AUDIO
        0x4000
#else
        0xa04000
#endif
    ) & 2)) return;
#endif
    write_fm(0, 0x27, 0x2a, 1); /* Timer B load/enable, clear its elapsed flag. */
    timer_period();
    /* Timer status is a flag, not an overflow counter. Geometry can delay a
       poll across several overflows. Recover elapsed logical time using the
       existing refresh counter, and publish only the latest parameters.
       Eight ticks bounds CPU work after a stall; no audio runs in an ISR. */
#ifdef Z80_AUDIO
    u16 count = 1;
#else
    u32 target = ((refresh - reset_refresh) * 100) / refresh_rate;
    u16 count = target > time_ticks ? (target - time_ticks > 8 ? 8 : target - time_ticks) : 1;
#endif
    audio_catchup_ticks += count - 1;
    time_ticks += count;
    while (count--) logic();
    publish();
}
void audio_mute(void) {
    running = 0;
    write_fm(0, 0x27, 0x30, 1); /* Stop both timers and clear flags. */
    for (small i = 0; i < 6; i++) { key(i, 0); voices[i].active = 0; }
    for (small bank = 0; bank < 2; bank++)
        for (small ch = 0; ch < 3; ch++)
            for (small slot = 0; slot < 16; slot += 4)
                write_fm(bank, 0x40 + ch + slot, 127, 0);
    /* Silence all PSG channels, including the optional gravel noise. */
    for (small i = 0; i < 4; i++) psg(0x9f | (i << 5));
    last_noise = 65535;
}
void audio_reset(u32 refresh) {
    audio_mute();
    Voice zero = {0};
    for (small i = 0; i < 6; i++) voices[i] = zero;
    target_pitch = 500 / 11; target_volume = 0;
    current_pitch = current_volume = 0;
    timer_phase = crash_latched = 0; noise_level = 15;
    reset_refresh = refresh; time_ticks = 0;
    timer_period();
    write_fm(0, 0x27, 0x2a, 1);
    running = 1;
}
void audio_init(u16 rate_hz) {
    refresh_rate = rate_hz;
    region = rate_hz == 50;
#ifdef Z80_AUDIO
    timer_base = region ? 32 : 33;
    timer_remainder = region ? 227689UL : 67254UL;
#else
    u32 clock = region ? 7600489UL : 7670454UL;
    timer_base = clock / 230400;
    timer_remainder = clock % 230400;
#endif
    psg(0xe5); /* White noise, fixed middle clock; PSG reset defaults periodic. */
#if !defined(AUDIO_HOST) && !defined(Z80_AUDIO)
    /* No Z80 code is installed/released. Acquire the boot-requested bus before
       the first YM access; IRQs do not touch the chip or its address latch. */
    u16 timeout = 65535;
    while ((*(volatile u16 *)0xa11100) & 0x100)
        if (!--timeout) { audio_fault = 1; return; }
#endif
    write_fm(0, 0x22, 0x0b, 0); /* Shared LFO; only authored AM/VIB patches use it. */
    write_fm(0, 0x27, 0, 0); write_fm(0, 0x2b, 0, 0);
    for (small bank = 0; bank < 2; bank++)
        for (small ch = 0; ch < 3; ch++)
            for (small slot = 0; slot < 16; slot += 4) {
                write_fm(bank, 0x40 + ch + slot, 127, 0);
                write_fm(bank, 0x90 + ch + slot, 0, 0);
            }
    audio_mute();
}
