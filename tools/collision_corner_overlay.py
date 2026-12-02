"""Insert one bounded fast call into a generated mirror, never pinned sources."""
from project_paths import ROOT

SOURCE = ROOT / 'third_party/restunts-bb11/src/restunts/c/physics/physics_collision.c'
START = '\tstruct VECTOR local_corner;'
END = '\n}\n\nstatic legacy_s16 collision_corners_inside'
DECL = '''
#ifdef COLLISION_CORNER_FAST
#include "math/math.h"
extern void collision_transform_corners(const struct MATRIX *, const struct VECTOR *,
                                        legacy_s16, legacy_s16, struct VECTOR *);
#endif
'''
CALL = '''
#ifdef COLLISION_CORNER_FAST
    collision_transform_corners(rotation, world_coordinates + COLLISION_POSITION_INDEX,
        collision_points[COLLISION_EXTENT_POINT_INDEX].px,
        collision_points[COLLISION_RADIUS_POINT_INDEX].px, corners);
#else
'''


def overlay(text):
    begin = text.index(START, text.index('static void build_collision_corners('))
    end = text.index(END, begin)
    return DECL + text[:begin] + CALL + text[begin:end] + '\n#endif' + text[end:]


def verify(text):
    from shared_physics_overlay import overlay as shared_overlay
    expected = shared_overlay("physics/physics_collision.c", overlay(SOURCE.read_text()))
    assert text == expected, 'Unqualified collision source overlay'
    return True
