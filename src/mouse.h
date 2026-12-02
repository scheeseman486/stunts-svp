#ifndef STUNTS_MOUSE_H
#define STUNTS_MOUSE_H
#include "engine/types.h"
enum { MOUSE_LEFT = 1, MOUSE_RIGHT = 2, MOUSE_MIDDLE = 4, MOUSE_START = 8 };
typedef struct {
    s16 dx, dy; /* screen coordinates: positive right/down */
    u16 buttons, connected, overflow;
} MouseSample;
/* UI-only owner of port 2. Port 1 and the racing input path are untouched. */
void mouse_init(void);
void mouse_poll(MouseSample *sample);
#endif
