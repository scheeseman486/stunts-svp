#ifndef STUNTS_H40_CRASH_FIRE_H
#define STUNTS_H40_CRASH_FIRE_H

#include "engine/types.h"

enum { FIRE_INSTANCE = 0x20 };
/* Sort and raster own F940..F94D. F94E carries the prepared crash actors. */
#define CRASH_FIRE_ACTORS (*(volatile u16 *)0x31f29c)
void h40_crash_fire_project(u16 actor, u16 mesh, const volatile s16 *descriptor);
u16 h40_crash_fire_append(u16 commands, u16 tick);

#endif
