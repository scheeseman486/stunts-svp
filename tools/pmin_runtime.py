"""Compile the saved H40 cockpits into display-off artwork and literal VBlank poses."""
import json
import struct
import subprocess

from cockpit_instruments import knob_axis
from cockpit_runtime import declaration, words
from pmin_tachometer import needle_header, sprite_frames
from portrait_codec import decode, encode, pack
from project_paths import ROOT


def oriented(pattern, flags):
    rows = [pattern[i:i+8] for i in range(0, 64, 8)]
    return ''.join(row[::-1] if flags & 0x800 else row
                   for row in (rows[::-1] if flags & 0x1000 else rows))


def canonical_tile(pattern):
    return min((oriented(pattern, flags), flags) for flags in (0, 0x800, 0x1000, 0x1800))


def workshop(car):
    source = json.loads(subprocess.check_output(['node', ROOT / 'tools/pmin_runtime_assets.cjs', car], cwd=ROOT))
    for pose in source['poses']:
        # Plane B scrolls independently of the SVP scissor. Composite the
        # workshop's black backing on Plane A before allocating hardware tiles.
        patterns = pose['patterns4bppHex']
        indices = {pattern:i for i,pattern in enumerate(patterns)}
        view = pose['renderArea']
        for i, name in enumerate(pose['planeWords']):
            x, y = i%32*8, i//32*8
            if view['x'] <= x < view['x']+view['w'] and view['y'] <= y < view['y']+view['h']:
                continue
            pattern = patterns[name & 2047]
            if '0' not in pattern or pattern == '0'*64:
                continue  # Completely blank cells use the opaque border below.
            bank = source['palettes'][name >> 13 & 3]
            pattern = pattern.replace('0', format(bank.index(0, 1), 'x'))
            if pattern not in indices:
                indices[pattern] = len(patterns)
                patterns.append(pattern)
            pose['planeWords'][i] = name & 0xf800 | indices[pattern]
    return source


def compressed_words(name, values, section=None):
    raw = pack(values)
    encoded = encode(raw)
    assert decode(encoded,len(values)) == raw
    data = declaration(name, struct.unpack(f'>{len(encoded)//2}H',encoded))
    if section:
        data = data.replace('[]={', f'[] __attribute__((section("{section}")))={{')
    return data


def patch(pose, cells, first_slot):
    patterns, names = [], []
    for i in cells:
        word = pose['planeWords'][i]
        pattern, flip = canonical_tile(pose['patterns4bppHex'][word & 2047])
        if pattern not in patterns:
            patterns.append(pattern)
        names.append(0x8000 | ((word & 0x7800) ^ flip) | (first_slot + patterns.index(pattern)))
    return patterns, names


def install_shared(catalog, images, steering):
    pmin, jagu, p962 = (workshop(car) for car in ('PMIN','JAGU','P962'))
    region = jagu['sharedTilemaps']
    assert region['source'] == 'PMIN/PMIN.cockpit'
    box = region['gearbox']
    tiles, names = patch(pmin['poses'][3], box, 0)
    assert p962['sharedTilemaps'] == region
    for source in (pmin, jagu, p962):
        for pose in source['poses'][3:]:
            assert patch(pose, box, 0) == (tiles, names)
        for name in names:
            for ink in set(tiles[name & 2047]):
                bank, slot = name >> 13 & 3, int(ink,16)
                assert source['palettes'][bank][slot] == pmin['palettes'][bank][slot]
    data = [word for tile in tiles for word in words(tile)]
    (catalog/'shared_gearbox.h').write_text(compressed_words('shared_gearbox_packed',data) +
                                           f'#define SHARED_GEARBOX_TILES {len(tiles)}\n')
    install(catalog,'PMIN',images,steering,pmin,tiles)
    install(catalog,'JAGU',images,steering,jagu,tiles)
    install(catalog,'P962',images,steering,p962,tiles)

    audi, ansx = workshop('AUDI'), workshop('ANSX')
    regions = audi['sharedTilemaps']
    assert regions['source'] == 'ANSX/ANSX.cockpit'
    roof, box = regions['roof'], regions['gearbox']
    assert roof == list(range(64,96))
    assert box == [32*y+x for y in range(19,27) for x in range(25,30)]
    box_tiles, box_names = patch(audi['poses'][3], box, 0)
    roof_tiles, roof_names = patch(audi['poses'][0], roof, 512)
    for source in (audi,ansx):
        for pose in source['poses']:
            assert patch(pose,roof,512) == (roof_tiles,roof_names)
            if pose['gearbox']:
                assert patch(pose,box,0) == (box_tiles,box_names)
    assert ansx['palettes'][1] == audi['palettes'][1]
    fgto = workshop('FGTO')
    assert fgto['sharedTilemaps'] == dict(source=regions['source'],roof=roof,gearbox=[])
    for pose in fgto['poses']:
        assert patch(pose,roof,512) == (roof_tiles,roof_names)
    for name in roof_names:
        pattern = roof_tiles[(name & 2047)-512]
        bank = (name >> 13) & 3
        for digit in set(pattern):
            slot = int(digit,16)
            assert fgto['palettes'][bank][slot] == ansx['palettes'][bank][slot]
    install(catalog,'FGTO',images,steering,fgto,roof_tiles)
    shared_tiles = roof_tiles + [tile for tile in box_tiles if tile not in roof_tiles]
    data = [word for tile in shared_tiles for word in words(tile)]
    (catalog/'shared_dashboard.h').write_text(compressed_words('shared_dashboard_packed',data) +
                              f'#define SHARED_DASHBOARD_TILES {len(shared_tiles)}\n')
    for car,source in [('ANSX',ansx),('AUDI',audi)]:
        install(catalog,car,images,steering,source,shared_tiles)


def knob_declaration(car, source):
    knob = source['knob']
    prefix = car.lower()
    if (source.get('sharedSprites') or {}).get('gearKnob'):
        assert source['sharedSprites']['gearKnob'] == 'COUN/static.cockpit.json', f'{car} requires the shared COUN knob'
        coun = json.loads((ROOT/'cockpits/layouts/COUN/static.cockpit.json').read_text())
        assert knob['patterns'] == coun['gearKnob']['patterns']
        for digit in set(''.join(knob['patterns']))-{'0'}:
            slot = int(digit,16)
            assert source['palettes'][knob['bank']][slot] == coun['palettes'][coun['gearKnob']['bank']][slot]
        return f'#define {prefix}_knob cockpit_knob\n'
    return declaration(prefix+'_knob', [word for pattern in knob['patterns'] for word in words(pattern)])


def install(catalog, car, images, steering, source=None, shared=None):
    prefix = car.lower()
    if source is None:
        source = workshop(car)
    poses = source['poses']
    initial = poses[0]
    view = initial['renderArea']
    covered = initial['worldRenderMask']['skipScreenCells']
    if car == 'PMIN':
        assert view == dict(x=0, y=8, w=256, h=136) and covered == [558, 559, 560, 561]
    elif car in ('JAGU','P962'):
        assert view == dict(x=0,y=24,w=256,h=128) and covered == list(range(584,600))
    else:
        assert view == dict(x=0, y=24, w=256, h=120) and not covered
    world_limit = view['w'] * view['h'] // 64 - len(covered) + bool(covered or view['h'] % 16)  # One uniform tile for pair-alignment padding.
    first_world_row = view['y'] // 8
    slots = [bank + i for bank in (0, 640) for i in range(world_limit, 640)]
    # Reuse the resident opaque black border for solid-black plane cells.
    black = ('border', 0)
    maps = []
    used = []
    for pose in poses:
        assert pose['worldRenderMask']['skipScreenCells'] == covered
        assert pose['renderArea'] == view and pose['cramWrites'] == initial['cramWrites']
        cells = []
        for i, name in enumerate(pose['planeWords']):
            if first_world_row <= i // 32 < first_world_row + view['h']//8 and i not in covered:
                cells.append(None)
            else:
                pattern = pose['patterns4bppHex'][name & 2047]
                bank = source['palettes'][(name >> 13) & 3]
                solid_black = len(set(pattern)) == 1 and bank[int(pattern[0], 16)] == 0
                attr = name & 0xf800
                if not solid_black:
                    pattern, flip = canonical_tile(pattern)
                    attr ^= flip
                cells.append(black if solid_black else (pattern, attr))
        maps.append(cells)
        used.append({cell[0] for cell in cells if cell and cell != black})

    # Install each left/right sprite pair once in consecutive hardware slots.
    # Reserve space for contiguous sprite blocks before selecting the shared prefix.
    dash = initial['spriteWords'][1:]
    simulation = json.loads((catalog / {'PMIN':'T0C09','VETT':'T0C10','ANSX':'T0C00','AUDI':'T0C01','FGTO':'T0C03','JAGU':'T0C04','LANC':'T0C05','LM02':'T0C06','P962':'T0C07','PC04':'T0C08'}[car] / 'initial.json').read_text())['values']['simd_player']
    if car == 'PMIN':
        tach, rpm_tiles = needle_header(simulation, source['wheels'], images)
    else:
        tach, rpm_tiles = sprite_frames(prefix, source['needles'],source['tach']['ink'],images)
    speed_tiles = 0
    if 'speedNeedles' in source:
        frames, speed_tiles = sprite_frames(prefix,source['speedNeedles'],source['speed']['ink'],images,'speed')
        tach += frames
    knob_patterns = len(source['knob']['patterns'])
    # The legacy knob slot has room for four tiles before the HUD glyphs.
    large_knob_tiles = knob_patterns if knob_patterns > 4 else 0
    resident = len(shared or [])
    if shared:
        reserved = rpm_tiles + speed_tiles + 4 + large_knob_tiles
        reserved += sum(((s>>10&3)+1)*((s>>8&3)+1) for _,s,_,_ in dash[::2])
        while resident and max(len(u | set(shared[:resident])) for u in used) + reserved > len(slots):
            resident -= 1
    static = list((shared or [])[:resident])
    sat = []
    assert len(dash) % 2 == 0
    for left, right in zip(dash[::2], dash[1::2]):
        y, shape, attr, x = left
        length = (((shape >> 10) & 3) + 1) * (((shape >> 8) & 3) + 1)
        start = attr & 2047
        assert right[2] == attr ^ 0x800 and right[1] >> 8 == shape >> 8
        slot = slots[len(static)]
        assert slots[len(static) + length - 1] == slot + length - 1
        static.extend(initial['patterns4bppHex'][start:start + length])
        for y, shape, attr, x in (left, right):
            sat.extend([y, shape & 0xff00, (attr & 0xf800) | slot, x])

    extra = []
    if car == 'VETT':
        speed = source['speed']
        # Each digit occupies one SAT entry. Reuse identical glyphs, including
        # the transparent leading space, across all positions and wheel masks.
        indices = []
        for pose in source['digits']:
            for position, place in enumerate(pose):
                for digit, pixels in enumerate([*place, []]):
                    if position == 0 and digit not in (1, 2, 10):
                        indices.append(0)  # Unreachable for the 8-bit MPH readout.
                        continue
                    tile = ['0'] * 64
                    for x, y in pixels:
                        assert 0 <= x < 8 and 0 <= y < 8
                        tile[8*y+x] = format(speed['ink'], 'x')
                    pattern, flip = canonical_tile(''.join(tile))
                    if pattern not in static:
                        static.append(pattern)
                    indices.append(0x8000 | speed['bank'] << 13 | flip | slots[static.index(pattern)])
        bcd = [((mph//100 or 10) << 8) | ((mph//10%10 if mph >= 10 else 10) << 4) | mph%10
               for mph in range(256)]
        extra.append(declaration('vett_bcd', bcd))
        extra.append(declaration('vett_digit_tiles', indices))
        extra.append(declaration('vett_digit_x', [128+speed['x']+dx for dx in speed['offsets']]))
        extra.append(f"#define VETT_DIGIT_Y {128+speed['y']}\n")
    # Shared artwork is decoded once with the display off. Keep as many
    # shared tiles resident as this car's six original pose layouts allow.
    # Any remainder is the common prefix of the gearbox-on literal blocks.
    shared_tail = (shared or [])[resident:]
    if shared_tail:
        assert car in ('ANSX','PMIN'), f'{car} needs a fully resident shared atlas'
    assert not (set(shared_tail) & set.intersection(*used)), 'Mutable gearbox prefix must be exclusive to visible poses'
    lookup = {pattern:slot for pattern,slot in zip(static,slots) if pattern is not None}
    for pattern in sorted(set.intersection(*used)):
        if pattern not in lookup:
            lookup[pattern] = slots[len(static)]
            static.append(pattern)
    dynamic = max(len(patterns - lookup.keys()) for patterns in used)
    # Keep the literal pose in one contiguous upper-bank block even when
    # the shortened viewport leaves spare slots in the lower bank.
    static.extend(['0'*64] * max(0, 640-world_limit-len(static)))
    assert len(static) + dynamic <= len(slots) - 4  # Four HUD glyphs end at tile 1279.

    names = []
    literal = []
    for patterns, cells in zip(used, maps):
        changed = sorted(patterns - lookup.keys())
        has_prefix = bool(shared_tail) and poses[len(names)]['gearbox']
        if has_prefix:
            assert set(shared_tail) <= set(changed)
            changed = shared_tail + [tile for tile in changed if tile not in shared_tail]
        slots_by_pattern = {**lookup, **dict(zip(changed, slots[len(static):]))}
        plane = []
        for cell in cells:
            if cell is None:
                plane.append(0)
            elif cell == black:
                plane.append(0xa7f8)  # Existing opaque black border.
            else:
                plane.append(0x8000 | cell[1] | slots_by_pattern[cell[0]])
        names.append(plane)
        literal.append([word for pattern in (changed[len(shared_tail):] if has_prefix else changed) for word in words(pattern)]
                       + [0] * ((dynamic - len(changed)) * 16))

    changed_rows = [i // 32 for i in range(896) if len({plane[i] for plane in names}) > 1]
    first_row, last_row = min(changed_rows), max(changed_rows)+1
    rows = last_row-first_row
    assert first_row >= first_world_row + view['h']//8 and dynamic*32 + rows*128 + 320 <= 4000
    atlas = [word for pattern in static[resident:] for word in words(pattern)] + names[0]
    knob = source['knob']
    if car == 'FGTO':
        assert not shared_tail, 'FGTO roof must stay resident for all six steering poses'
    timer = initial['raceTimer']
    out = extra + [
        f'#define {car}_TIMER_X {timer["x"]}\n#define {car}_TIMER_Y {timer["y"]}\n',
        f'#define {car}_SHARED {resident}\n#define {car}_SHARED_TAIL {len(shared_tail)}\n',
        f'#define {car}_WORLD_LIMIT {world_limit}\n#define {car}_STATIC {len(static)}\n#define {car}_DYNAMIC {dynamic}\n',
        f'#define {car}_PACK_WORDS {len(atlas)}\n#define {car}_FIRST_ROW {first_row}\n#define {car}_ROWS {rows}\n',
        compressed_words(prefix+'_packed',atlas, '.cockpit_static' if car=='FGTO' else None),
        declaration(prefix+'_dash_sat', sat) if sat else f'#define {prefix}_dash_sat 0\n',
        f'#define {car}_DASH_SPRITES {len(sat)//4}\n',
        f'#define {car}_MASK_LEFT {covered[0]%32 if covered else 0}\n',
        declaration(prefix+'_dots', [(p['x'] << 8) | p['y'] for p in initial['steeringDot']['positions']]),
        declaration(prefix+'_cram', [v for run in initial['cramWrites']
                                  for v in [run['startWord'], len(run['words']), *run['words']]]),
        knob_declaration(car,source),
    ]
    for i, plane in enumerate(names):
        steering[f'{prefix}_pose{i}'] = literal[i]
        steering[f'{prefix}_names{i}'] = [v for y in range(first_row,last_row)
                                         for v in plane[y*32:y*32+32]*2]
    for name in (prefix+'_pose',prefix+'_names'):
        entries = ','.join(f'{name}{i}' for i in range(len(poses)))
        out.append(f'static const u16 *const {name}[]={{' + entries + '};\n')

    if car != 'PMIN':
        gauge = source['tach']
        if 'speedNeedles' in source:
            speed = source['speed']
            step = speed['step'] * 256
            assert step == int(step) and step > 0
            out.append(f"#define {car}_SPEED_STEP {int(step)}\n#define {car}_SPEED_ATTR {0x8000 | speed['bank'] << 13}\n")
        extra_budget = (rpm_tiles + speed_tiles) * 32 + 256
        assert dynamic*32 + rows*128 + extra_budget <= 4000, (car,dynamic,rows,extra_budget)
        out.append(f"#define {car}_RPM_STEP {gauge['step']}\n#define {car}_RPM_ATTR {0x8000 | gauge['bank'] << 13}\n")
        out.append(declaration(prefix+'_dot', words(initial['steeringDot']['pattern'])))
        assert initial['steeringDot']['bank'] == 1

    rpm_tile = slots[len(static) + dynamic]
    assert rpm_tile + rpm_tiles + speed_tiles <= 1276, (rpm_tile, rpm_tiles, speed_tiles)
    if speed_tiles:
        out.append(f'#define {car}_SPEED_TILE {rpm_tile + rpm_tiles}\n')
    out.append(f'#define {car}_RPM_TILE {rpm_tile}\n')
    for axis in ('x', 'y'):
        points = simulation['knob_points']
        positions = knob['positions']
        anchors = [(points[i]['p'+axis], positions[str(i)][axis]) for i in range(1, len(points)) if str(i) in positions]
        if axis == 'y':
            anchors.append((points[0]['py'], positions['N']['y']))
        assert len(set(anchors)) == len(dict(anchors))
        out.append(declaration(prefix+'_knob_'+axis, [knob_axis(i, anchors) for i in range(64)]))
    for gear in ('R', 'N'):
        point = knob['positions'][gear]
        out.append(f"#define {car}_KNOB_{gear} {(point['x'] << 8) | point['y']}\n")
    knob_tile = 0x7fa
    if large_knob_tiles:
        knob_tile = rpm_tile + rpm_tiles + speed_tiles
        assert knob_tile + len(knob['patterns']) <= 1276
    w,h = knob.get('w',2),knob.get('h',2)
    assert len(knob['patterns']) == w*h
    out.append(f'#define {car}_KNOB_SHAPE {((w-1)<<10)|((h-1)<<8)}\n')
    out.append(f"#define {car}_KNOB_TILE {0x8000 | (knob['bank'] << 13) | knob_tile}\n")
    assets = ''.join(out)
    if car in ('JAGU','LANC','LM02','P962','PC04'):
        # Keep these descriptors and static art after the horizon streams.
        # The directly uploaded frames and steering strips have their own banks.
        section = '[] __attribute__((section(".cockpit_static")))={'
        assets,tach = (header.replace('[]={',section) for header in (assets,tach))
    (catalog / (prefix+'_assets.h')).write_text(assets)
    (catalog / (prefix+'_tach.h')).write_text(tach)


def install_dma_assets(catalog, images, steering):
    """Place direct ROM spans without splitting a VDP transfer at a bank edge."""
    capacities = ((0x80000 - 0x65000) // 2, (0xa0000 - 0x80000) // 2)
    banks = [[], []]
    spans = {}
    payloads = list(steering.items()) + [(name, data) for data, name in images.items()]
    for name, data in sorted(payloads, key=lambda item: -len(item[1])):
        bank = next(i for i, (used, capacity) in enumerate(zip(banks, capacities))
                    if len(used) + len(data) <= capacity)
        spans[name] = [bank, len(banks[bank]), len(data)]
        banks[bank].extend(data)
    lines = []
    for bank, data in enumerate(banks):
        words = declaration(f'cockpit_dma_{bank}', data).removeprefix('static ')
        lines.append(words.replace('[]={', f'[] __attribute__((section(".cockpit_dma{bank}")))={{'))
    for name, (bank, offset, size) in spans.items():
        # Keep the linked extents available to the cockpit import checks.
        lines.append(f'__asm__(".set {name},cockpit_dma_{bank}+{offset * 2}\\n'
                     f'.type {name},@object\\n.size {name},{size * 2}");\n')
        lines.append(f'#define {name} (cockpit_dma_{bank} + {offset})\n')
    (catalog/'cockpit_dma_assets.h').write_text(''.join(lines))
    (catalog/'cockpit_dma_spans.json').write_text(json.dumps(spans,indent=2)+'\n')
