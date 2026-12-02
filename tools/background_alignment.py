"""Anchor the compact panorama to the recovered DOS camera convention."""
import json
from project_paths import ROOT


def header(text):
    old = '''/* Center heading zero on the same 3/4-panorama landmark as the old 512px
   art. The viewport occupies the middle of a circular 512px tilemap window,
   leaving room for both signs of horizontal shear. Origin stays 16-aligned
   so pre-sheared odd/even strips retain their parity at every heading wrap. */'''
    assert text.count(old) == 1
    text = text.replace(old, '''/* DOS draws scen at ((angle+512)&1023)-1024, so its screen center
   samples (512+160-angle)&1023. Port yaw is -angle. At zero yaw,
   the compact panorama center is 672*13/32=273; its left edge is
   273-128=145. Keep the existing circular window and strip parity. */''')
    old = 'u16 left = 184 + (((u32)(yaw & 1023) * 13) >> 5);'
    assert text.count(old) == 1
    return text.replace(old, 'u16 left = 145 + (((u32)(yaw & 1023) * 13) >> 5);')


def prepare(directory):
    path = directory/'cockpit_background.h'
    path.write_text(header(path.read_text()))
    # Chase-view tests use the independent original CPU geometry rather than
    # the cockpit geometry overlay, but must share the corrected camera anchor.
    text = (ROOT/'src/engine/background.h').read_text()
    text = text.replace('"types.h"','"engine/types.h"').replace(
        '"../../generated/background-assets/assets.h"',
        '"'+str(ROOT/'generated/background-assets/assets.h')+'"')
    (directory/'aligned_reference_background.h').write_text(header(text))
    report = dict(dos_screen_center=160,dos_zero_heading_source_center=672,
                  panorama_scale=[13,32],target_screen_center=128,
                  target_zero_heading_source_center=273,target_zero_heading_left=145,
                  preceding_left=184,correction_pixels=-39,correction_degrees=-33.75,
                  period=416,source='skybox_render_level_rect / frame_position_camera')
    (directory/'background-alignment.json').write_text(json.dumps(report,indent=2)+'\n')
