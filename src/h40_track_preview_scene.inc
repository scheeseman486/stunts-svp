/* The H40 base appends this to the catalogue-owned scene translation unit. */
#include "h40_track_preview.h"
#include "editor_assets.h"

static u16 preview_ground(const u8 *track,u16 column,u16 row) {
    u16 tile=track[901+row*30+column];
    return tile<19?tile:0;
}

static void preview_terrain(u16 tile,u16 column,u16 row,PreviewMeshDraw draw) {
    if(!tile)return;
    const TerrainType *terrain=terrain_types+tile;
    draw(track_meshes[terrain->mesh],column*1024+512,terrain->height,
         (29-row)*1024+512,terrain->yaw,0);
}

void h40_preview_cell(const u8 *track,u16 column,u16 row,PreviewMeshDraw draw) {
    u16 terrain=preview_ground(track,column,row);
    u16 element=track[(29-row)*30+column];
    if(element>=186)return; /* Includes all three footprint continuation codes. */
    if(element&&terrain>=7&&terrain<=10){
        element=editor_hillroads[terrain-7][element];terrain=0;
    }
    const TrackType *object=track_types+element;
    s16 height=terrain==6?terrain_types[6].height:0;
    s16 x=column*1024+(object->multi&2?1024:512);
    s16 z=(29-row)*1024+(object->multi&1?0:512);
    if(height&&element){
        draw(track_meshes[track_hill_fills[object->multi&3]],x,height,z,0,1);
    }else if(element>=105&&element<=108&&column+1<30&&row+1<30){
        for(u16 dy=0;dy<2;dy++)for(u16 dx=0;dx<2;dx++)
            preview_terrain(preview_ground(track,column+dx,row+dy),column+dx,row+dy,draw);
    }else preview_terrain(terrain,column,row,draw);
    if(!element||object->low==65535)return;
    u16 overlay=object->overlay;
    if(overlay){
        u16 id=overlay<215?track_types[overlay].low:terrain_types[overlay-215].mesh;
        if(id!=65535)draw(track_meshes[id],x,height,z,object->yaw,0);
    }
    draw(track_meshes[object->low],x,height,z,object->yaw,object->flags);
}
