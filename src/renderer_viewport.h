#ifndef STUNTS_RENDERER_VIEWPORT_H
#define STUNTS_RENDERER_VIEWPORT_H
#include "engine/types.h"
/* Native pixels in the fixed 256x160 projection. This descriptor belongs to
   one submitted image, including the automatic dictionary pass. Call only
   while the caller owns the DSP (no pending frame/geometry command). Vehicle
   changes also drain the video uploader and reload the static maps while the
   display is blank; changing this descriptor alone does not change artwork. */
typedef struct { u16 left, width; } RendererViewport;
#ifdef REPLAY_VIEW_H
#define RENDERER_VIEWPORT_WORDS 14
#else
#define RENDERER_VIEWPORT_WORDS 13
#endif
#define RENDERER_VIEWPORT_MAGIC 0x5650
static __inline__ u16 renderer_viewport_publish_masked(const RendererViewport *view, u16 top, u16 height, u16 mask_left) {
    volatile u16 *dest=(volatile u16*)0x31f260UL;
    u16 x=view->left,w=view->width,cols=w/8,left=x/8;
#ifdef REPLAY_VIEW_H
    u16 stored_top = top & ~15;
    u16 stored_height = (top + height + 15) / 16 * 16 - stored_top;
    u16 invalid_height = height & 7;
#else
    u16 stored_top = top;
    u16 stored_height = height;
    u16 invalid_height = height & 15;
#endif
    if(x>248 || w<8 || w>256 || x+w>256 || (x&7) || (w&7) ||
       top>144 || height>160 || ((top&15) && !(top==8 && ((mask_left && height==128) || (!mask_left && height==120)))) || invalid_height || !height || stored_top+stored_height>160 ||
       *(volatile u16*)0x31f220UL) return 0;
    dest[0]=0;
    dest[1]=x;dest[2]=x+w;dest[3]=top;dest[4]=top+height;
    dest[5]=left;dest[6]=cols;dest[7]=cols*(stored_height/8);
    dest[8]=stored_top*64+left*32;dest[9]=cols*2;
    dest[10]=(32-cols)*32;dest[11]=65-cols;dest[12]=cols*32;
#ifdef REPLAY_VIEW_H
    dest[13]=mask_left;
#endif
    dest[0]=RENDERER_VIEWPORT_MAGIC;
    return 1;
}
static __inline__ u16 renderer_viewport_publish_rows(const RendererViewport *view, u16 top, u16 height) {
    return renderer_viewport_publish_masked(view,top,height,0);
}
static __inline__ u16 renderer_viewport_publish(const RendererViewport *view) {
    return renderer_viewport_publish_rows(view,16,128);
}
#endif
