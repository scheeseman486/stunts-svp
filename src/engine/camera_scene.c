/* Full camera poles/inversion diagnostic; original meshes stay in view-space
   fixtures so every pose exercises actual SSP transforms, clipping and raster. */
#include "scene.h"
#include "models.h"
static s16 product(s16 a, s16 b) { return ((s32)a * b) >> 14; }
u16 scene_frame(u16 sample) { return sample % 12; }
void scene_render(u16 frame, u16 detail, RasterSink sink, void *ctx, RenderStats *stats) {
    static const u16 pitches[24] = {
        0,0,0,0,0,0,128,192,255,256,257,384,
        511,512,513,640,767,768,769,896,1023,256,768,512
    };
    static const u16 rolls[24] = {
        0,32,128,256,512,768,64,128,16,64,128,256,
        64,128,192,384,16,64,128,256,1023,512,512,768
    };
    u16 index = frame % 12 + detail * 12;
    Camera camera = {{0,145,0}, (frame*53)&1023, pitches[index],168,64,rolls[index],1};
    Instance objects[3] = {
        {&mesh_ramp, {-220,-70,900},0,256,0,0,0},
        {&mesh_road, {0,-100,600},0,256,0,0,1},
        {detail ? &mesh_pmin : &mesh_pmin_low, {80,-40,470},0,256,0,0,0}
    };
    s16 inverse[9];
    geometry_rotation(inverse,camera.yaw,-camera.pitch,camera.roll);
    for(u16 i=0;i<3;i++) {
        Vec3 p=objects[i].position;
        objects[i].position=(Vec3){
            camera.position.x+product(p.x,inverse[0])+product(p.y,inverse[1])+product(p.z,inverse[2]),
            camera.position.y+product(p.x,inverse[3])+product(p.y,inverse[4])+product(p.z,inverse[5]),
            camera.position.z+product(p.x,inverse[6])+product(p.y,inverse[7])+product(p.z,inverse[8])
        };
        objects[i].yaw=camera.yaw;
        objects[i].pitch=-camera.pitch;
        objects[i].roll=camera.roll;
    }
    geometry_render(objects,3,&camera,sink,ctx,stats);
}
u16 scene_color(u16 index) { return scene_palette[index&15]; }
