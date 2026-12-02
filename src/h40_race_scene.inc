#include "h40_race_intro.h"
#include "h40_replay.h"

Vec3 race_intro_origin;

static void race_intro_draw(const TrackPose *car, u16 angle) {
    u16 yaw=-car->angles.x, paint=angle>>6;
    if(paint>3)paint=3;
    Vec3 position=race_intro_origin;
    Instance truck;
    model(&truck,RACE_CARRIER_MESH+paint,&position,yaw,0);
    volatile Vec3 *dest=(volatile Vec3 *)(0x300000UL+(u32)truck.mesh->vertex_dram*2);
    const Vec3 *vertices=truck.mesh->vertices;
    for(u16 i=0;i<truck.mesh->vertex_count;i++)dest[i]=vertices[i];
    /* The original start animation moves the two inner door edges. The
       outer hinge vertices, loading ramp and other faces stay in place. */
    s16 x=product(scene_sine[(angle+256)&1023],36)-36;
    s16 z=56+product(scene_sine[angle&1023],36);
    dest[8].x=dest[9].x=x;
    dest[10].x=dest[11].x=-x;
    dest[8].z=dest[9].z=dest[10].z=dest[11].z=z;
    /* This portion of the opponent vertex arena is ours for this shot. The
       next live frame must repopulate it before submitting the opponent. */
    opponent_mesh.vertex_count=0;
    submit(&truck);
}
