#ifndef STUNTS_H40_INTRO_STUDIO_H
#define STUNTS_H40_INTRO_STUDIO_H
#define INTRO_VDP_OWNER 5
#define STUDIO_CLOCK_ADDRESS 0xff0166

#ifndef __ASSEMBLER__
#include "engine/geometry.h"

/* Reserved SVP camera-roll word for an unrolled H32 studio view. */
#define STUDIO_ASPECT_ROLL 0x8000
#define STUDIO_ASPECT_X_Q14 0x3333 /* 256/320 in Q14 */

/* Called by the cold-boot owner while the gameplay and showroom queues are idle. */
u16 h40_studio_render(Instance *, u16, const Camera *, const Vec3 *, const u8 *,
                      u16 *, u16, u16, void (*service)(void));
const Mesh *h40_studio_countach(void);
#endif
#endif
