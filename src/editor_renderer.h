#ifndef STUNTS_EDITOR_RENDERER_H
#define STUNTS_EDITOR_RENDERER_H
#include "editor.h"
/* Menus and custom-track preparation are exclusive owners of this arena. */
#ifdef __m68k__
typedef union { u32 align; u8 bytes[16384]; } EditorWorkspace;
#else
/* Native diagnostics use wider Draw text pointers than the cartridge build. */
typedef union { u32 align; u8 bytes[16384+512]; } EditorWorkspace;
#endif
#define EDITOR_INPUT_QUEUE_BYTES 128
#define EDITOR_DYNAMIC_COUNT 640
#define EDITOR_REF_BYTES (EDITOR_DYNAMIC_COUNT*2)
u16 *editor_refs(void);
/* Read one losslessly packed baked tile into existing staging/scratch words. */
void editor_baked_read(u16 *words,u16 id);
extern u16 editor_baked_decodes,editor_baked_misses,editor_baked_hits;
extern EditorWorkspace editor_workspace;
typedef struct {u16 offset,count;} EditorVramRun;
#define EDITOR_PLANE_WORDS (64*28)
/* Editor-owned board DRAM; bounded 0x5xxx SVP UI jobs operate on shadow maps,
   background snapshots and scratch inside the inactive dialog-cache arena.
   The persistent Help plan uses otherwise idle high DRAM, outside all menu
   families and the dispatcher/runtime configuration words.
   Racing regains ownership after editor_track_prepare(). */
#define EDITOR_DRAM_CACHE_END (0x31dc00UL+(EDITOR_PLANE_WORDS+EDITOR_DYNAMIC_COUNT)*2UL)
typedef char editor_dram_below_runtime_config[(EDITOR_DRAM_CACHE_END<=0x31f000UL)?1:-1];
#define EDITOR_HELP_PLAN_ADDRESS 0x31f400UL
#define EDITOR_HELP_PLAN_WORDS (28*16)
typedef char editor_help_plan_bounded[(EDITOR_HELP_PLAN_ADDRESS>=0x31f3caUL&&EDITOR_HELP_PLAN_ADDRESS+EDITOR_HELP_PLAN_WORDS*2UL<=0x320000UL)?1:-1];
#ifdef __m68k__
static __inline__ volatile u16 *editor_shadow(void){return (volatile u16 *)0x300000UL;}
static __inline__ volatile u16 *editor_map_cache(void){return (volatile u16 *)0x302000UL;}
static __inline__ volatile u16 *editor_native_cache(void){return (volatile u16 *)0x306000UL;}
static __inline__ volatile u16 *editor_dialog_cache(void){return (volatile u16 *)0x31b800UL;}
static __inline__ volatile u16 *editor_background_cache(void){return (volatile u16 *)0x31dc00UL;}
static __inline__ volatile u16 *editor_help_plan(void){return (volatile u16 *)EDITOR_HELP_PLAN_ADDRESS;}
#else
volatile u16 *editor_shadow(void) __attribute__((const));
volatile u16 *editor_map_cache(void) __attribute__((const));
volatile u16 *editor_native_cache(void) __attribute__((const));
volatile u16 *editor_dialog_cache(void) __attribute__((const));
volatile u16 *editor_background_cache(void) __attribute__((const));
volatile u16 *editor_help_plan(void) __attribute__((const));
#endif
void editor_vram_address(u16);
void editor_vram_word(u16);
u16 editor_vram_read(u16);
void editor_vram_read_words(u16 at,u16 *words,u16 count);
void editor_commit_frame(const volatile u16 *shadow,const EditorVramRun *runs,u16 count,const u16 *slots,const u16 words[][16],u16 uploads);
void editor_menu_commit(u16 first,u16 count);
void editor_render_reset(void);
#ifdef H40_OPTIONS
u16 editor_options_prepare(Editor *,u16 urgent);
#endif
#ifdef __m68k__
void editor_render_service(void);
#else
static inline void editor_render_service(void) {}
#endif
#endif
