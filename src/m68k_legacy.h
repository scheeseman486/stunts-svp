#ifndef STUNTS_M68K_LEGACY_H
#define STUNTS_M68K_LEGACY_H
/* Architecture adapter for GCC's two's-complement 68000 target. The recovered
   source remains unchanged. Explicit casts replace portable sign decoding;
   masked shift counts retain x86's 5-bit shift semantics, including SAR16>=16. */
#include "legacy.h"
typedef char m68k_signed_word_bits[((legacy_s16)(legacy_u16)0x8000U == -32768L) ? 1 : -1];
typedef char
    m68k_signed_long_bits[((legacy_s32)(legacy_u32)0x80000000UL == (-2147483647L - 1)) ? 1 : -1];
typedef char m68k_arithmetic_right_shift[(((legacy_s32)-1 >> 1) == -1) ? 1 : -1];
static inline legacy_u16 m68k_sar16(legacy_u16 value, legacy_u16 count) {
    count &= 31;
    if (count >= 16)
        return (legacy_s16)value < 0 ? 65535U : 0;
    return (legacy_u16)((legacy_s16)value >> count);
}
static inline legacy_u32 m68k_sar32(legacy_u32 value, legacy_u16 count) {
    return (legacy_u32)((legacy_s32)value >> (count & 31));
}
#undef LEGACY_S8_FROM_BITS
#undef LEGACY_S16_FROM_BITS
#undef LEGACY_S32_FROM_BITS
#undef LEGACY_U32_SIGN_EXTEND_S16
#undef LEGACY_U16_SAR
#undef LEGACY_U32_SAR
#define LEGACY_S8_FROM_BITS(value) ((legacy_s8)(legacy_u8)(value))
#define LEGACY_S16_FROM_BITS(value) ((legacy_s16)(legacy_u16)(value))
#define LEGACY_S32_FROM_BITS(value) ((legacy_s32)(legacy_u32)(value))
#define LEGACY_U32_SIGN_EXTEND_S16(value) ((legacy_u32)(legacy_s32)(legacy_s16)(legacy_u16)(value))
#define LEGACY_U16_SAR(value, count) m68k_sar16((legacy_u16)(value), (legacy_u16)(count))
#define LEGACY_U32_SAR(value, count) m68k_sar32((legacy_u32)(value), (legacy_u16)(count))
#endif
