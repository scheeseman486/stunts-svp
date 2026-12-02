"""Rebuild stock route tables from a compact description of each accepted course."""
import json
from struct import iter_unpack


RESOURCES = (
    'track_primary_route_links', 'track_alternate_route_links',
    'track_route_element_ids', 'track_route_traversal_flags',
    'track_route_columns', 'track_route_rows', 'trackside_camera_positions',
    'roadside_sign_indices_by_tile', 'roadside_sign_positions',
)


def emit_guides(catalog, stock_tracks, car_count):
    lines = ['/* Stock route data, verified against the original course fixtures. */']
    records = []

    def array(kind, name, values):
        if not values:
            return '0'
        lines.append(f'static const {kind} {name}[]={{'+','.join(map(str, values))+'};')
        return name

    def vectors(name, values):
        return array('struct VECTOR', name, [
            '{'+','.join(str(v[axis]) for axis in ('x', 'y', 'z'))+'}' for v in values])

    for track, source in enumerate(stock_tracks):
        fixtures = [json.loads((catalog / f'T{track}C{car:02d}/initial.json').read_text())
                    for car in range(car_count)]
        first = fixtures[0]
        resources = {name: first['resources'][name]['values'] for name in RESOURCES}
        count = first['values']['track_pieces_counter']
        camera_count = first['values']['trackside_camera_count']
        for fixture in fixtures:
            assert fixture['values']['track_pieces_counter'] == count
            assert fixture['values']['trackside_camera_count'] == camera_count
            for name, values in resources.items():
                resource = fixture['resources'][name]
                assert fixture['values'][name] == resource['address'], (track, name)
                assert resource['values'] == values, (track, name)

        rows = resources['track_route_rows']
        columns = resources['track_route_columns']
        flags = resources['track_route_traversal_flags']
        ids = resources['track_route_element_ids']
        assert 0 < count < 450
        assert not any(rows[count:] + columns[count:] + flags[count:] + ids[count:])
        assert all(0 <= value < 30 for value in rows[:count] + columns[:count])
        coords = [row * 32 + col for row, col in zip(rows[:count], columns[:count])]
        elements = [source['data'][(29 - row) * 30 + col]
                    for row, col in zip(rows[:count], columns[:count])]
        patches = []
        for kind, actual, default in (
            (0, resources['track_primary_route_links'], [i + 1 if i < count else -1 for i in range(450)]),
            (1, resources['track_alternate_route_links'], [-1] * 450),
            (2, [value & 255 for value in ids[:count]], elements),
        ):
            assert len(actual) == len(default)
            patches.extend((kind << 14 | i, value & 65535)
                           for i, (value, initial) in enumerate(zip(actual, default))
                           if value != initial)
        cameras = resources['trackside_camera_positions']
        sign_indices = resources['roadside_sign_indices_by_tile']
        signs = resources['roadside_sign_positions']
        assert len(sign_indices) == 901 and len(cameras) == 64 and len(signs) == 48
        assert 0 <= camera_count <= len(cameras)
        marks = [value << 10 | i for i, value in enumerate(sign_indices) if value != 255]
        assert all(0 <= mark >> 10 < len(signs) for mark in marks)
        sign_count = max((mark >> 10 for mark in marks), default=-1) + 1
        assert all(not any(v.values()) for v in cameras[camera_count:] + signs[sign_count:])
        arrays = [
            array('u16', f'stock_coords_{track}', coords),
            array('u8', f'stock_flags_{track}', [flag & 255 for flag in flags[:count]]),
            array('u16', f'stock_patches_{track}', [word for patch in patches for word in patch]),
            vectors(f'stock_cameras_{track}', cameras[:camera_count]),
            vectors(f'stock_signs_{track}', signs[:sign_count]),
            array('u16', f'stock_marks_{track}', marks),
        ]
        sizes = (count, len(patches), camera_count, sign_count, len(marks))
        records.append('    {'+', '.join(arrays + list(map(str, sizes)))+'},')
    lines += ['static const StockRouteGuide stock_route_guides[]={', *records, '};']
    (catalog / 'stock_route_guides.h').write_text('\n'.join(lines)+'\n')


def emit_opponent_guides(catalog, paths, track_count):
    """Record consecutive runs in each verified original opponent path."""
    variants = {}
    indices = []
    for track in range(track_count):
        row = []
        for data in paths[track]:
            raw = bytes(v & 255 for v in data)
            path = [node for node, in iter_unpack('<H', raw)]
            assert len(path) == 450 and path[0] == 0
            count = max(i for i, node in enumerate(path) if node) + 1
            assert count < 255 and all(0 <= node < 255 for node in path)
            runs = []
            for node in path[:count]:
                if runs and sum(runs[-1]) == node:
                    start, length = runs[-1]
                    runs[-1] = (start, length + 1)
                else:
                    runs.append((node, 1))
            assert all(0 < length < 255 for _, length in runs)
            rebuilt = [node for start, length in runs for node in range(start, start + length)]
            assert rebuilt + [0] * (450 - count) == path
            key = (count, *(start << 8 | length for start, length in runs), 0)
            row.append(variants.setdefault(key, len(variants)))
        indices.append(row)

    result = ['/* Exact stock opponent traversal in runs of consecutive route nodes. */']
    for key, i in variants.items():
        result.append(f'static const u16 opponent_guide_{i}[]={{'+','.join(map(str,key))+'};')
    result.append('static const u16 *const opponent_guides[][6] = {')
    for row in indices:
        result.append('    {'+', '.join(f'opponent_guide_{i}' for i in row)+'},')
    result.append('};')
    (catalog / 'stock_opponent_guides.h').write_text('\n'.join(result)+'\n')
