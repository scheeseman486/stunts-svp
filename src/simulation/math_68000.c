/* 68000 implementations preserve the original's per-product Q14 truncation
   and word wrap. The port's linker aligns every packed object to two bytes. */
#include "math/math.h"
static legacy_s16 product(legacy_s16 a, legacy_s16 b) {
#ifdef __m68k__
    legacy_s32 value;
    /* The word result uses only product bits 14..29. Shift those into the
       upper word, then SWAP, preserving each product's original truncation. */
    __asm__("muls.w %2,%0\n add.l %0,%0\n add.l %0,%0\n swap %0"
            : "=&d"(value) : "0"((legacy_s32)a), "dm"(b) : "cc");
    return (legacy_s16)value;
#else
    return (legacy_s16)(((legacy_s32)a * b) >> 14);
#endif
}
legacy_s16 position_to_word(legacy_s32 position) {
    return (legacy_s16)(position >> 6);
}
void physics_position_to_vector(struct VECTOR *destination, const struct VECTORLONG *source) {
    const legacy_s32 *s = (const legacy_s32 *)source;
    legacy_s16 *d = (legacy_s16 *)destination;
    d[0] = (legacy_s16)(s[0] >> 6);
    d[1] = (legacy_s16)(s[1] >> 6);
    d[2] = (legacy_s16)(s[2] >> 6);
}
/* MATRIX_VECTOR_68000_BEGIN */
#if defined(__m68k__) && !defined(MATRIX_VECTOR_REFERENCE)
/* Column-major input; every product truncates before signed-word addition.
   Flat/identity paths require output to be disjoint from all matrix words.
   Input/output overlap remains sequential, including partial overlap. */
__asm__(
    ".section .text.mat_mul_vector,\"ax\"\n"
    ".globl mat_mul_vector\n"
    ".type mat_mul_vector,@function\n"
    "mat_mul_vector:\n"
    "move.l %a2,-(%sp)\n"
    "movea.l 8(%sp),%a0\n"
    "movea.l 12(%sp),%a1\n"
    "movea.l 16(%sp),%a2\n"
#ifndef MATRIX_VECTOR_DENSE
    "cmpi.w #16384,8(%a1)\n"
    "bne.w 9f\n"
    "move.w 2(%a1),%d0\n"
    "or.w 6(%a1),%d0\n"
    "or.w 10(%a1),%d0\n"
    "or.w 14(%a1),%d0\n"
    "bne.w 9f\n"
    "move.l %a2,%d0\n"
    "sub.l %a1,%d0\n"
    "addq.l #4,%d0\n"
    "cmpi.l #22,%d0\n"
    "bcs.w 9f\n"
    "move.w 4(%a1),%d0\n"
    "or.w 12(%a1),%d0\n"
    "bne.s 8f\n"
    "cmpi.w #16384,(%a1)\n"
    "bne.s 8f\n"
    "cmpi.w #16384,16(%a1)\n"
    "bne.s 8f\n"
    "move.w (%a0),(%a2)+\n"
    "move.w 2(%a0),(%a2)+\n"
    "move.w 4(%a0),(%a2)+\n"
    "bra.w 7f\n"
    "8:\n"
    "move.w 0(%a0),%d0\n"
    "muls.w 0(%a1),%d0\n"
    "add.l %d0,%d0\n"
    "add.l %d0,%d0\n"
    "swap %d0\n"
    "move.w %d0,%d1\n"
    "move.w 4(%a0),%d0\n"
    "muls.w 12(%a1),%d0\n"
    "add.l %d0,%d0\n"
    "add.l %d0,%d0\n"
    "swap %d0\n"
    "add.w %d0,%d1\n"
    "move.w %d1,(%a2)+\n"
    "move.w 2(%a0),(%a2)+\n"
    "move.w 0(%a0),%d0\n"
    "muls.w 4(%a1),%d0\n"
    "add.l %d0,%d0\n"
    "add.l %d0,%d0\n"
    "swap %d0\n"
    "move.w %d0,%d1\n"
    "move.w 4(%a0),%d0\n"
    "muls.w 16(%a1),%d0\n"
    "add.l %d0,%d0\n"
    "add.l %d0,%d0\n"
    "swap %d0\n"
    "add.w %d0,%d1\n"
    "move.w %d1,(%a2)+\n"
    "bra.w 7f\n"
#endif
    "9:\n"
    /* Axis-only vectors occur in wheel travel, up vectors and suspension.
       Reject output overlap before keeping the source component in a register;
       the general path retains sequential read/write semantics for aliases. */
#if !defined(MATRIX_VECTOR_SPARSE_DISABLE) && !defined(MATRIX_VECTOR_DENSE)
    "move.w (%a0),%d0\n"
    "or.w 2(%a0),%d0\n"
    "beq.w 90f\n"
    "move.w (%a0),%d0\n"
    "or.w 4(%a0),%d0\n"
    "beq.w 91f\n"
    "move.w 2(%a0),%d0\n"
    "or.w 4(%a0),%d0\n"
    "bne.w 99f\n"
    "moveq #0,%d1\n"
    "move.w (%a0),%d1\n"
    "bra.w 92f\n"
    "90:\n"
    "moveq #12,%d1\n"
    "swap %d1\n"
    "move.w 4(%a0),%d1\n"
    "bra.w 92f\n"
    "91:\n"
    "moveq #6,%d1\n"
    "swap %d1\n"
    "move.w 2(%a0),%d1\n"
    "92:\n"
    "move.l %a2,%d0\n"
    "sub.l %a0,%d0\n"
    "addq.l #4,%d0\n"
    "cmpi.l #10,%d0\n"
    "bcs.w 99f\n"
    "move.l %a2,%d0\n"
    "sub.l %a1,%d0\n"
    "addq.l #4,%d0\n"
    "cmpi.l #22,%d0\n"
    "bcs.w 99f\n"
    "swap %d1\n"
    "adda.w %d1,%a1\n"
    "swap %d1\n"
    "move.w 0(%a1),%d0\n"
    "muls.w %d1,%d0\n"
    "add.l %d0,%d0\n"
    "add.l %d0,%d0\n"
    "swap %d0\n"
    "move.w %d0,(%a2)+\n"
    "move.w 2(%a1),%d0\n"
    "muls.w %d1,%d0\n"
    "add.l %d0,%d0\n"
    "add.l %d0,%d0\n"
    "swap %d0\n"
    "move.w %d0,(%a2)+\n"
    "move.w 4(%a1),%d0\n"
    "muls.w %d1,%d0\n"
    "add.l %d0,%d0\n"
    "add.l %d0,%d0\n"
    "swap %d0\n"
    "move.w %d0,(%a2)+\n"
    "bra.w 7f\n"
    "99:\n"
#endif
    "move.w 0(%a1),%d0\n"
    "muls.w 0(%a0),%d0\n"
    "add.l %d0,%d0\n"
    "add.l %d0,%d0\n"
    "swap %d0\n"
    "move.w %d0,%d1\n"
    "move.w 6(%a1),%d0\n"
    "muls.w 2(%a0),%d0\n"
    "add.l %d0,%d0\n"
    "add.l %d0,%d0\n"
    "swap %d0\n"
    "add.w %d0,%d1\n"
    "move.w 12(%a1),%d0\n"
    "muls.w 4(%a0),%d0\n"
    "add.l %d0,%d0\n"
    "add.l %d0,%d0\n"
    "swap %d0\n"
    "add.w %d0,%d1\n"
    "move.w %d1,(%a2)+\n"
    "move.w 2(%a1),%d0\n"
    "muls.w 0(%a0),%d0\n"
    "add.l %d0,%d0\n"
    "add.l %d0,%d0\n"
    "swap %d0\n"
    "move.w %d0,%d1\n"
    "move.w 8(%a1),%d0\n"
    "muls.w 2(%a0),%d0\n"
    "add.l %d0,%d0\n"
    "add.l %d0,%d0\n"
    "swap %d0\n"
    "add.w %d0,%d1\n"
    "move.w 14(%a1),%d0\n"
    "muls.w 4(%a0),%d0\n"
    "add.l %d0,%d0\n"
    "add.l %d0,%d0\n"
    "swap %d0\n"
    "add.w %d0,%d1\n"
    "move.w %d1,(%a2)+\n"
    "move.w 4(%a1),%d0\n"
    "muls.w 0(%a0),%d0\n"
    "add.l %d0,%d0\n"
    "add.l %d0,%d0\n"
    "swap %d0\n"
    "move.w %d0,%d1\n"
    "move.w 10(%a1),%d0\n"
    "muls.w 2(%a0),%d0\n"
    "add.l %d0,%d0\n"
    "add.l %d0,%d0\n"
    "swap %d0\n"
    "add.w %d0,%d1\n"
    "move.w 16(%a1),%d0\n"
    "muls.w 4(%a0),%d0\n"
    "add.l %d0,%d0\n"
    "add.l %d0,%d0\n"
    "swap %d0\n"
    "add.w %d0,%d1\n"
    "move.w %d1,(%a2)+\n"
    "7:\n"
    "movea.l (%sp)+,%a2\n"
    "rts\n"
    ".size mat_mul_vector,.-mat_mul_vector\n"
    ".text\n"
);
#else
void mat_mul_vector(struct VECTOR *input, struct MATRIX *matrix, struct VECTOR *output) {
    const legacy_s16 *m = (const legacy_s16 *)matrix, *v = (const legacy_s16 *)input;
    legacy_s16 *d = (legacy_s16 *)output;
    d[0] = product(m[0], v[0]) + product(m[3], v[1]) + product(m[6], v[2]);
    d[1] = product(m[1], v[0]) + product(m[4], v[1]) + product(m[7], v[2]);
    d[2] = product(m[2], v[0]) + product(m[5], v[1]) + product(m[8], v[2]);
}
#endif
/* MATRIX_VECTOR_68000_END */
void mat_mul_vector2(struct VECTOR *input, struct MATRIX *matrix, struct VECTOR *output) {
    mat_mul_vector(input, matrix, output);
}
void mat_multiply(struct MATRIX *right, struct MATRIX *left, struct MATRIX *output) {
    const legacy_s16 *r = (const legacy_s16 *)right, *l = (const legacy_s16 *)left;
    legacy_s16 *d = (legacy_s16 *)output;
    legacy_u16 row, col;
    for (row = 0; row < 3; row++)
        for (col = 0; col < 3; col++)
            d[row * 3 + col] = product(r[row * 3], l[col]) + product(r[row * 3 + 1], l[col + 3]) +
                               product(r[row * 3 + 2], l[col + 6]);
}
