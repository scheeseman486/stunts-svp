"""Build the initial H40 race state from its track and car components."""
import json

from initialization_pointers import factor


def scalars(value, path):
    if isinstance(value, dict):
        for name, child in value.items():
            yield from scalars(child, f'{path}.{name}')
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from scalars(child, f'{path}[{index}]')
    else:
        assert isinstance(value, int), (path, value)
        yield path, value


def state_parts(catalog, layout):
    tracks, cars = layout['tracks'], layout['cars']
    state_index = layout['fields'].index('state')
    baseline = layout['rows'][0][state_index]
    states = []
    for track in range(tracks):
        for car in range(cars):
            snapshot = json.loads((catalog / f'T{track}C{car:02d}/initial.json').read_text())
            states.append(dict(scalars(snapshot['values']['state'], 'state')))

    # The typed fixture varies only by track or by car. Check this for every
    # scalar so a later snapshot change cannot silently alter game state.
    fields = list(states[0])
    assert all(list(state) == fields for state in states)
    state_parts = factor([[state[name] for name in fields] for state in states],
                         fields, tracks, cars)
    assert not state_parts['counts']['pair'], 'Initial state has a track-by-car dependency'
    declarations = []
    stores = [f'_memcpy(&state,{baseline},sizeof(state));']
    for kind, count, index in (('track', tracks, 'menu_track_index'),
                               ('car', cars, 'menu_car_index')):
        # Many fields hold the same starting coordinates. Store each distinct
        # sequence once and reuse it when reconstructing the matching fields.
        slots = {}
        table = f'h40_initial_state_by_{kind}'
        declarations.append('static const struct {')
        for field in state_parts['columns']:
            if field['kind'] != kind:
                continue
            values = tuple(field['values'])
            if values not in slots:
                slot = slots[values] = len(slots)
                declarations.append(f'    __typeof__({field["field"]}) member_{slot};')
            stores.append(f'{field["field"]}={table}[{index}].member_{slots[values]};')
        declarations.append(f'}} {table}[]={{')
        for row in range(count):
            declarations.append('    {' + ','.join(str(values[row]) for values in slots) + '},')
        declarations.append('};')

    return declarations, stores
