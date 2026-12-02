"""Factor initialization selections by their actual track/car dependencies."""
import hashlib
import json
from pathlib import Path
from project_paths import ROOT, ARTIFACTS

BASELINE = ARTIFACTS/'baselines/initialization-pointers'
MANIFEST = '1543f953b90c6dfccdebc5c2f02e5d58eb89537add30f13a51252f151794632d'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def factor(rows, fields, tracks, cars):
    assert len(rows) == tracks*cars and all(len(r) == len(fields) for r in rows)
    groups = dict(constant=[], track=[], car=[], pair=[])
    columns = []
    for column, field in enumerate(fields):
        values = [r[column] for r in rows]
        if len(set(values)) == 1:
            kind, stored = 'constant', values[:1]
        elif all(len(set(values[t*cars:(t+1)*cars])) == 1 for t in range(tracks)):
            kind, stored = 'track', values[::cars]
        elif all(values[t*cars:(t+1)*cars] == values[:cars] for t in range(tracks)):
            kind, stored = 'car', values[:cars]
        else:
            kind, stored = 'pair', values
        slot = len(groups[kind])
        groups[kind].append(stored)
        columns.append(dict(field=field, kind=kind, slot=slot, values=stored))
    # Expand every selector before emitting any C, with no field exceptions.
    for t in range(tracks):
        for c in range(cars):
            decoded = [col['values'][dict(constant=0,track=t,car=c,pair=t*cars+c)[col['kind']]]
                       for col in columns]
            assert decoded == rows[t*cars+c]
    return dict(fields=list(fields), tracks=tracks, cars=cars, rows=rows, columns=columns,
                counts={kind:len(values) for kind,values in groups.items()},
                original_pointer_bytes=len(rows)*len(fields)*4,
                factored_pointer_bytes=sum(len(col['values'])*4 for col in columns if col['kind'] != 'constant'))


def emit(layout):
    rows, columns = layout['rows'], layout['columns']
    result = ['#ifdef INITIAL_POINTER_REFERENCE',
              'static const void *const menu_initial_values[][93]={' +
              ','.join('{'+','.join(row)+'}' for row in rows) + '};']
    for i in range(len(columns)):
        result.append(f'#define MENU_INITIAL_COLUMN_{i} p[{i}]')
    result.append('#else /* INITIAL_POINTER_REFERENCE */')
    for kind in ('track','car','pair'):
        selected = [col for col in columns if col['kind'] == kind]
        count = dict(track=layout['tracks'],car=layout['cars'],pair=len(rows))[kind]
        if selected:
            result.append(f'static const void *const menu_initial_by_{kind}[][{len(selected)}]={{' +
                          ','.join('{'+','.join(col['values'][i] for col in selected)+'}'
                                   for i in range(count)) + '};')
    for i, col in enumerate(columns):
        expression = col['values'][0] if col['kind'] == 'constant' else f"{col['kind']}[{col['slot']}]"
        result.append(f'#define MENU_INITIAL_COLUMN_{i} {expression}')
    result += ['#endif /* INITIAL_POINTER_REFERENCE */', 'void simulation_initialize(void) {',
               '#ifdef INITIAL_POINTER_REFERENCE',
               'const void *const *p=menu_initial_values[menu_track_index*MENU_CAR_COUNT+menu_car_index];',
               '#else /* INITIAL_POINTER_REFERENCE */']
    for kind, index in [('track','menu_track_index'),('car','menu_car_index'),
                        ('pair','menu_track_index*MENU_CAR_COUNT+menu_car_index')]:
        if layout['counts'][kind]:
            result.append(f'const void *const *{kind}=menu_initial_by_{kind}[{index}];')
    result.append('#endif /* INITIAL_POINTER_REFERENCE */')
    result += [f'_memcpy(&{col["field"]},MENU_INITIAL_COLUMN_{i},sizeof({col["field"]}));'
               for i,col in enumerate(columns)]
    result.append('}')
    return result


def validate_linked(elf_path, catalog, reference=False):
    from scene_asset_identity import elf
    layout = json.loads((Path(catalog)/'menu_initial_layout.json').read_text())
    _, _, _, symbols = elf(elf_path)
    tables = {s['name']:s['size'] for s in symbols if s['type'] == 1 and
              (s['name'] == 'menu_initial_values' or s['name'].startswith('menu_initial_by_'))}
    expected = ({'menu_initial_values':layout['original_pointer_bytes']} if reference else {
        'menu_initial_by_'+kind:layout['counts'][kind]*count*4
        for kind,count in [('track',layout['tracks']),('car',layout['cars']),('pair',layout['tracks']*layout['cars'])]
        if layout['counts'][kind]})
    assert tables == expected, ('Initialization pointer layout mismatch; regenerate the catalog',tables,expected)
    return dict(format='full-reference' if reference else 'factored', table_bytes=sum(tables.values()), tables=tables)


def proof():
    assert sha(BASELINE/'manifest.json') == MANIFEST
    p=ROOT/'docs/implementation/initialization-pointer-validation.json'
    r=json.loads(p.read_text())
    assert r['passed'] and r['selections_per_catalog'] == 7161
    assert r['reference_rom_sha256'] == 'ef13ebfdaafc4c6bf9c1d94457772b6f6b8f3ef9e0495d5a59951d66eb63e6ee'
    assert len(r['cases']) == 4 and r['negative_controls_rejected'] == 2
    for c in r['cases']:
        assert c['errors'] == 0 and c['globals_checked'] in (7161,42966)
    for n,d in r['source_sha256'].items():
        assert sha(ROOT/n) == d, n
    return dict(passed=True,report_sha256=sha(p),table_bytes=1236)
