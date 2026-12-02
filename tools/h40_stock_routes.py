"""Remove captured resources whose only H40 reads are legacy sentinels."""
import json

from h40_initialization import state_parts
from h40_stock_route_data import RESOURCES, emit_guides
from initialization_pointers import emit, factor


def rewrite_initialization(catalog, removed, declarations=(), stores=()):
    layout_file = catalog / 'menu_initial_layout.json'
    header = catalog / 'menu_initial.h'
    layout = json.loads(layout_file.read_text())
    fields = layout['fields']
    assert set(removed) <= set(fields), removed
    kept = [i for i, name in enumerate(fields) if name not in removed]
    compact = factor([[row[i] for i in kept] for row in layout['rows']],
                     [fields[i] for i in kept], layout['tracks'], layout['cars'])
    code = emit(compact)
    code[1] = code[1].replace('[][93]', f'[][{len(kept)}]', 1)
    assert code[-1] == '}'
    layout_file.write_text(json.dumps(compact, indent=2) + '\n')
    preamble, marker, _ = header.read_text().partition('#ifdef INITIAL_POINTER_REFERENCE\n')
    assert marker
    header.write_text('\n'.join([preamble, *declarations, *code[:-1], *stores, '}', '']))


def prepare_initialization(catalog, stock_tracks):
    layout = json.loads((catalog / 'menu_initial_layout.json').read_text())
    assert len(stock_tracks) == layout['tracks']
    maps = {'track_element_map': 0, 'track_terrain_map': 901}
    for track, source in enumerate(stock_tracks):
        raw = source['data']
        assert len(raw) == 1802
        for car in range(layout['cars']):
            fixture = json.loads((catalog / f'T{track}C{car:02d}/initial.json').read_text())
            backup = fixture['resources']['track_and_directory_backup']
            assert fixture['values']['track_and_directory_backup'] == backup['address']
            assert backup['values'][1963] == 0, (track, car)
            for name, offset in maps.items():
                resource = fixture['resources'][name]
                assert fixture['values'][name] == resource['address']
                assert resource['values'] == raw[offset:offset + 901], (track, car, name)
    declarations, stores = state_parts(catalog, layout)
    declarations.append('extern const legacy_u8 editor_stock_tracks[][1802];')
    for name, offset in maps.items():
        stores.append(f'{name}=(legacy_u8 *)(editor_stock_tracks[menu_track_index]+{offset});')
    emit_guides(catalog, stock_tracks, layout['cars'])
    removed = {'track_and_directory_backup', 'opponent_route_track_indices', 'state', *maps, *RESOURCES}
    rewrite_initialization(catalog, removed, declarations, stores)
