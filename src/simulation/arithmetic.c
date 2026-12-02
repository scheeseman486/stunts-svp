/* Exact replacements for the recovered engine's wide divisions. The 68000
   DIVU instruction accepts a 32-bit numerator and 16-bit divisor. Split a
   larger quotient into two steps, retaining the full remainder between them. */
#include "legacy.h"
static legacy_u32 divide_word(legacy_u32 numerator, legacy_u16 divisor) {
    __asm__("divu.w %1,%0" : "+d"(numerator) : "dm"(divisor) : "cc");
    return numerator;
}
legacy_u32 __wrap_legacy_u32_div_or_zero(legacy_u32 numerator, legacy_u32 denominator) {
    legacy_u32 high, low;
    if (!denominator)
        return 0;
    if (denominator > 65535UL)
        return numerator / denominator;
    if ((numerator >> 16) < denominator)
        return (legacy_u16)divide_word(numerator, denominator);
    high = divide_word(numerator >> 16, denominator);
    low = divide_word((high & 0xffff0000UL) | (legacy_u16)numerator, denominator);
    return (high << 16) | (legacy_u16)low;
}
legacy_s32 __wrap_legacy_s32_div_or_zero(legacy_s32 numerator, legacy_s32 denominator) {
    legacy_u32 n = (legacy_u32)numerator, d = (legacy_u32)denominator, q;
    legacy_u16 negative = (numerator < 0) != (denominator < 0);
    if (!denominator || (n == 0x80000000UL && denominator == -1))
        return 0;
    if (numerator < 0)
        n = 0UL - n;
    if (denominator < 0)
        d = 0UL - d;
    q = __wrap_legacy_u32_div_or_zero(n, d);
    return (legacy_s32)(negative ? 0UL - q : q);
}
