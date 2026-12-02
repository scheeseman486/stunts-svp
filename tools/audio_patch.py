"""Compile OPL instruments and measured adaptation into static YM2612 tables.

The two targets share conversion data; their independently compiled sequencers
are compared separately. No profile parsing or new per-tick math runs on Z80.
"""
import json
from project_paths import ROOT

REGISTERS = [0xb0, 0x30, 0x40, 0x50, 0x60, 0x70, 0x80, 0x90,
             0x38, 0x48, 0x58, 0x68, 0x78, 0x88, 0x98, 0xb4]
REACHABLE = [0, 4, 5, 7, 8]

def tables(records):
    profile = json.loads((ROOT/'tools/audio_patch_profile.json').read_text())
    patches, curves, ids = [], [], []
    for index, record in enumerate(records):
        p = record['original_instrument'] or [0]*94
        settings = profile.get(record['id'], {})
        values = [(p[69] << 3) | (7 if p[68] else 4)]
        for offset in [70, 82]:
            op = p[offset:offset+12]
            mul = op[6] if op[11] < 2 else op[6]*2 if op[6] else 1
            def rate(x): return 2*x+1 if x else 0
            values += [min(15, mul), op[4]&63, (0xc0 if op[7] else 0)|rate(op[0]),
                       (0x80 if op[10] else 0)|rate(op[1]), 0 if op[8] else rate(op[3]),
                       (op[2]<<4)|op[3], 0]
        values += [0xc0 | (0x10 if p[80] or p[92] else 0) | (1 if p[79] or p[91] else 0)]
        for reg, value in settings.get('registers', {}).items():
            assert 0 <= value < 128
            values[REGISTERS.index(int(reg, 16))] = value
        patches.append(values)
        levels = []
        for op, delta in enumerate(settings.get('level_offsets', [0, 0])):
            if index in REACHABLE and (op or p[68]):
                base = p[74+op*12]&63
                curve = []
                for volume in range(128):
                    scale = (((volume*127 >> 6)+1) >> 1)
                    level = 63-(((((63-base)*scale) >> 6)+1) >> 1)
                    curve.append(min(126, max(0, level+delta)))
                if curve not in curves: curves.append(curve)
                levels.append(curves.index(curve))
            else:
                levels.append(0x80 | values[REGISTERS.index(0x40+op*8)])
        ids.append(levels)
    def array(name, rows):
        return 'static const u8 '+name+'['+str(len(rows))+']['+str(len(rows[0]))+']={'+','.join('{'+','.join(map(str,row))+'}' for row in rows)+'};\n'
    return array('audio_patches', patches)+array('audio_volume_levels', curves)+array('audio_level_ids', ids)
