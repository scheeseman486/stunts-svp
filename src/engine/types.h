#ifndef STUNTS_SVP_TYPES_H
#define STUNTS_SVP_TYPES_H
typedef unsigned char u8;
typedef signed char s8;
typedef unsigned short u16;
typedef signed short s16;
#if defined(__m68k__) || defined(__SDCC)
typedef unsigned long u32;
typedef signed long s32;
#else
typedef unsigned int u32;
typedef signed int s32;
#endif
typedef char check_u16[(sizeof(u16) == 2) ? 1 : -1];
typedef char check_u32[(sizeof(u32) == 4) ? 1 : -1];
#endif
