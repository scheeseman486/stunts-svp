#ifndef STUNTS_PAD_H
#define STUNTS_PAD_H
#include "engine/types.h"
enum {
    PAD_UP = 1,
    PAD_DOWN = 2,
    PAD_LEFT = 4,
    PAD_RIGHT = 8,
    PAD_B = 16,
    PAD_C = 32,
    PAD_A = 64,
    PAD_START = 128
};
void pad_init(void);
u16 pad_read(void);
#endif
