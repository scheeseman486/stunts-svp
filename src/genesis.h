#ifndef STUNTS_SVP_GENESIS_H
#define STUNTS_SVP_GENESIS_H
#include "engine/types.h"
#include "engine/background.h"
#define W(a) (*(volatile u16 *)(a))
#define L(a) (*(volatile u32 *)(a))
#define CTRL W(0xc00004)
#define DATA W(0xc00000)
#define XST W(0xa15000)
#define STATUS W(0xa15004)
#define RESULT L(0xff0000)
#define META ((volatile u16 *)0xff0010)
#define MARK(n) (CTRL = 0x9c00 | (n))
void video_init(void);
void svp_wait(u16 expected);
#ifdef H40_OPTIONS
u32 transition_art_begin(const u16 *source, u16 words);
void transition_art_finish(u32 config);
#endif
void svp_wait_serviced(u16 expected, void (*service)(void));
/* The VBL uploader owns a completed DRAM bank until its tile table is shown. */
void video_pipeline_start(void);
void video_queue(const Background *);
void video_drain(void);
u16 video_available(void);
void video_vblank(void);
extern volatile u32 video_refreshes, video_ticks;

#endif
