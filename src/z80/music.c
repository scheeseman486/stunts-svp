/* Menu-only RAM-resident event player. No banked cartridge reads. */
typedef unsigned char u8;typedef unsigned short u16;typedef unsigned long u32;
#define MB ((volatile u8*)0x1e00)
#define RING ((volatile u8*)0x0c00)
#include "addresses.h"
static u16 tail;static u32 phase;static u16 period,base;static u32 remainder;
static void fm(u16 address,u8 value){volatile u8 *p=(volatile u8*)(0x4000+((address>>8)*2));while(*(volatile u8*)0x4000&128){}p[0]=address;p[1]=value;}
/* BUSREQ can divide the two byte reads. Recheck the high byte so a
   producer update across a page boundary cannot create a torn pointer. */
static u16 head(void) __naked {
 __asm
00905$:
  ld a,(#0x1e05)
  ld d,a
  ld a,(#0x1e04)
  ld e,a
  ld a,(#0x1e05)
  cp d
  jr nz,00905$
  ret
 __endasm;
}
static void available(u16 n){while(((head()-(tail-0x0c00))&4095)<n)MB[8]=1;}
static u8 get(void){u8 v=*(volatile u8*)tail;if(++tail==0x1c00)tail=0x0c00;return v;}
static void publish(void){MB[9]++;u16 at=tail-0x0c00;MB[6]=at;MB[7]=at>>8;MB[9]++;}
/* Two page-aligned dictionaries avoid per-write pointer saves, word indexing
   and bank arithmetic. The ring pointer stays in HL throughout the packet.
   INC L supplies the page-crossing flag, so the ring-end comparison runs only
   once per 256 bytes instead of once per byte. Every byte still wraps safely,
   including an address/value pair split across 0x1bff and 0x0c00. */
#ifdef MENU_MUSIC_FADE
/* Menu scores retain their register stream. Master attenuation affects
   only the output operators and is composed with the score's own levels. */
static u8 levels[32], output[32], attenuation, volume_slot;
static const u8 carriers[8]={8,8,8,8,12,14,14,15};

static u8 mixed_level(u8 value){
 u8 mixed=value+attenuation;
 return mixed>127?127:mixed;
}

/* Only TL and algorithm writes leave the fast packet loop. Keep the
   carrier state per slot, so a TL write needs no algorithm lookup. */
void music_tone(u16 address,u8 value){
 u8 reg=address,bank=(address>>8)<<4;
 if(reg<0x50){
  u8 index=bank|(reg&15);
  levels[index]=value&127;
  if(output[index]&&attenuation)value=mixed_level(levels[index]);
 }else{
  u8 mask=carriers[value&7],channel=reg&3;
  for(u8 slot=channel;slot<16;slot+=4,mask>>=1){
   u8 index=bank|slot,carrier=mask&1;
   if(output[index]!=carrier){
    output[index]=carrier;
    if(attenuation)fm((address&0x100)|0x40|slot,
                       carrier?mixed_level(levels[index]):levels[index]);
   }
  }
 }
 fm(address,value);
}
/* Use the wait between score packets to update carrier outputs. Check the
   timer again after each slot so the score never waits for a volume sweep. */
static void master_volume_step(void){
 if(volume_slot==32){
  u8 requested=MB[24];
  if(requested==attenuation)return;
  attenuation=requested;
  volume_slot=0;
 }
 u8 index=volume_slot++;
 if(output[index])fm((index&16?0x140:0x40)|(index&15),mixed_level(levels[index]));
 if(volume_slot==32)MB[25]=attenuation;
}
#endif
static void play(u8 count) __naked {
 count;
 __asm
  or a
  ret z
  ld b,a
  ld hl,(_tail)
00901$:
  ld e,(hl)
  inc l
  jr nz,00902$
  inc h
  ld a,h
  cp #0x1c
  jr nz,00902$
  ld h,#0x0c
00902$:
  ld c,(hl)
  inc l
  jr nz,00903$
  inc h
  ld a,h
  cp #0x1c
  jr nz,00903$
  ld h,#0x0c
00903$:
  ld d,#0x08
  ld a,(de)
#ifdef MENU_MUSIC_FADE
  cp #0x40
  jr c,00905$
  cp #0x50
  jr c,00906$
  cp #0xb0
  jr c,00905$
  cp #0xb3
  jr c,00906$
00905$:
#endif
  .db 0x08 ; exchange AF with its alternate bank
  inc d
  ld a,(de)
  ld e,a
  ld d,#0x40
00904$:
  ld a,(#0x4000)
  rlca
  jr c,00904$
  .db 0x08 ; exchange AF with its alternate bank
  ld (de),a
  inc e
  ld a,c
  ld (de),a
  djnz 00901$
  ld (_tail),hl
  ret
#ifdef MENU_MUSIC_FADE
00906$:
  push bc
  push hl
  ld l,a
  inc d
  ld a,(de)
  rrca
  ld h,a
  ld a,c
  push af
  inc sp
  call _music_tone ; SDCC takes address in HL and pops the byte argument
  pop hl
  pop bc
  djnz 00901$
  ld (_tail),hl
  ret
#endif
 __endasm;
}
static void timer(void){period=base;phase+=remainder;if(phase>=230400UL){phase-=230400UL;period++;}fm(0x26,256-period);fm(0x27,0x2a);}
static void increment(u8 off){for(u8 n=0;n<4;n++){u8 v=MB[off+n]+1;MB[off+n]=v;if(v)break;}}
void main(void){
 tail=0x0c00;phase=0;base=MB[2]?32:33;remainder=MB[2]?227689UL:67254UL;
 fm(0x22,0x0b);fm(0x27,0);fm(0x2b,0);
#ifdef MENU_MUSIC_FADE
 attenuation=0;volume_slot=32;MB[25]=0;
 for(u8 i=0;i<32;i++){
  levels[i]=127;
  output[i]=(i&15)>=12&&(i&3)<3;
 }
#endif
 for(u8 c=0;c<6;c++){fm(0x28,c<3?c:c+1);for(u8 s=0;s<4;s++)fm(0x40+(c%3)+s*4+(c>=3?256:0),127);}
 *(volatile u8*)0x7f11=0x9f;*(volatile u8*)0x7f11=0xbf;*(volatile u8*)0x7f11=0xdf;*(volatile u8*)0x7f11=0xff;
 MB[0]=0x4d;while(!MB[1]){}
 timer();
 for(;;){
  available(1);u8 n=get();if(n==255){MB[10]++;increment(20);MB[10]++;publish();available(1);n=get();}available((u16)n*2);MB[10]++;
  play(n);
  u16 carry=n;for(u8 i=0;i<4;i++){carry+=MB[16+i];MB[16+i]=carry;carry>>=8;}
  increment(12);MB[10]++;publish();
  if(MB[3]
#ifdef MENU_MUSIC_FADE
     && MB[24]==MB[25]
#endif
  ){for(u8 c=0;c<6;c++)fm(0x28,c<3?c:c+1);MB[0]=0x53;for(;;){}}
  while(!(*(volatile u8*)0x4000&2)){
#ifdef MENU_MUSIC_FADE
   master_volume_step();
#endif
  }
  timer();
 }
}
