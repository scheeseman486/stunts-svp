"""Export the pinned replay engine's first-tick state in the compiler's schema."""

from contextlib import ExitStack, contextmanager
import json
import os
import re

from project_paths import NATIVE_DEBUG, ROOT, SIMULATION


# These extents match the resources the original replay initializer publishes.
RESOURCES = {
    'track_primary_route_links': 450,
    'track_alternate_route_links': 450,
    'opponent_route_track_indices': 900,
    'player_aero_resistance_table': 64,
    'opponent_aero_resistance_table': 64,
    'reserved_trackside_camera_words': 64,
    'trackside_camera_ground_heights': 64,
    'roadside_sign_headings': 48,
    'trackside_camera_positions': 64,
    'roadside_sign_positions': 48,
    'track_highscore_table': 364,
    'sprite_background_state_stack': 240,
    'replay_header_buffer': 26,
    'track_element_map': 901,
    'track_terrain_map': 901,
    'replay_input_buffer': 'gameconfig.game_recordedframes',
    'track_route_element_ids': 901,
    'track_route_traversal_flags': 901,
    'roadside_sign_indices_by_tile': 901,
    'track_and_directory_backup': 1964,
    'track_route_columns': 901,
    'track_route_rows': 901,
    'roadside_sign_shape_indices': 48,
    'planptr': 536,
    'wallptr': 191,
    'steerWhlRespTable_ptr': 'framespersec == 20 ? 64 : 62',
}


EXTRA_TYPES = {
    'opponent_aero_resistance_table': 'legacy_s16',
    'player_aero_resistance_table': 'legacy_s16',
    'replay_header_buffer': 'legacy_s8',
    'reserved_trackside_camera_words': 'legacy_s16',
    'roadside_sign_headings': 'legacy_s16',
    'roadside_sign_shape_indices': 'legacy_u8',
    'sprite_background_state_stack': 'legacy_s8',
    'track_highscore_table': 'legacy_s8',
    'trackside_camera_ground_heights': 'legacy_s16',
}


def replay_snapshot_command(drive, replay):
    bundled = os.environ.get('STUNTS_TYPED_REPLDUMP')
    args = ['--data-dir', drive, replay, '1']
    if bundled:
        # The replay loader can copy a long Windows path into a legacy
        # directory field. Resolve the basename relative to the data directory.
        return [bundled, '--data-dir', drive, replay.name, '1']
    return [
        'gdb', '-nx', '--batch', '-ex', 'set startup-with-shell off',
        '-ex', 'set debuginfod enabled off', '-ex', 'break update_gamestate',
        '-ex', 'run', '-ex', 'source tools/simulation_snapshot_gdb.py',
        '--args', NATIVE_DEBUG / 'repldump', *args,
    ]


def snapshot_source():
    schema = json.loads((SIMULATION / 'schema.json').read_text())
    lines = [
        '#include <stdint.h>', '#include <stdio.h>', '#include <stdlib.h>',
        '#include "externs.h"', '#include "track/track_collision.h"',
        '#include "physics/physics_internal.h"', '#include "wheel_transform.h"',
        '#include "residue.h"',
    ]
    for name, info in schema.items():
        match = re.fullmatch(r'([^\[]+)(.*)', info['type'])
        lines.append(f'extern {match[1].strip()} {name}{match[2]};')
    lines.extend([
        'void stunts_write_snapshot(void) {',
        'const char *path = getenv("STUNTS_SNAPSHOT");',
        'if (!path) return;',
        'FILE *out = fopen(path, "wb");',
        'if (!out) exit(1);',
    ])

    def emit(text):
        lines.append(f'fputs({json.dumps(text)}, out);')

    def values(expression, shape, depth=0):
        kind = shape['kind']
        if kind == 'integer':
            lines.append(f'fprintf(out, "%lld", (long long)({expression}));')
        elif kind == 'pointer':
            lines.append(f'fprintf(out, "%llu", (unsigned long long)(uintptr_t)({expression}));')
        elif kind == 'array':
            index = f'i{depth}'
            emit('[')
            lines.append(f'for (unsigned {index} = 0; {index} < ({shape["length"]}); ++{index}) {{')
            lines.append(f"if ({index}) fputc(',', out);")
            values(f'{expression}[{index}]', shape['item'], depth + 1)
            lines.append('}')
            emit(']')
        else:
            emit('{')
            for index, (name, field) in enumerate(shape['fields'].items()):
                emit((',' if index else '') + json.dumps(name) + ':')
                values(f'{expression}.{name}', field, depth)
            emit('}')

    emit('{"values":{')
    for index, (name, info) in enumerate(schema.items()):
        emit((',' if index else '') + json.dumps(name) + ':')
        values(name, info['schema'])
    emit('},"resources":{')
    for index, (name, length) in enumerate(RESOURCES.items()):
        # Find the pointed-to type in the target schema. Every structured
        # resource also has a corresponding value somewhere in that schema.
        target = schema[name]['type'].removesuffix(' *') if name in schema else EXTRA_TYPES[name]
        if target.startswith('struct '):
            item = resource_shape(target, schema)
        else:
            item = {'kind': 'integer', 'bytes': 1 if target.endswith('8') else 2}
        emit((',' if index else '') + json.dumps(name) + ':{"address":')
        values(name, {'kind': 'pointer'})
        emit(',"type":' + json.dumps(target) + ',"item":' + json.dumps(item) + ',"host_item_bytes":')
        lines.append(f'fprintf(out, "%u", (unsigned)sizeof({name}[0]));')
        emit(',"values":')
        values(name, {'kind': 'array', 'length': length, 'item': item})
        emit('}')
    emit('}}\n')
    lines.extend([
        'if (fclose(out)) exit(1);',
        'const char *raw = getenv("STUNTS_INITIAL_RAW");',
        'if (raw) {',
        '    out = fopen(raw, "wb");',
        '    if (!out || fwrite(&state, 1, sizeof(state), out) != sizeof(state) || fclose(out)) exit(1);',
        '}',
        'exit(0);',
        '}',
    ])
    return '\n'.join(lines) + '\n'


def resource_shape(target, schema):
    integer = {'kind': 'integer', 'bytes': 2}
    vector = {'kind': 'struct', 'fields': dict.fromkeys(('x', 'y', 'z'), integer)}
    if target == 'struct VECTOR':
        return vector
    if target == 'struct TRACK_WALL':
        return {'kind': 'struct', 'fields': dict.fromkeys(('orientation', 'x', 'z'), integer)}
    if target == 'struct PLANE':
        matrix = next(info['schema'] for info in schema.values() if info['type'] == 'struct MATRIX')
        return {'kind': 'struct', 'fields': {
            'plane_yz': integer, 'plane_xy': integer, 'plane_origin': vector,
            'plane_normal': vector, 'plane_rotation': matrix,
        }}
    raise ValueError(f'Unknown replay resource type {target}')


@contextmanager
def install_snapshot_source():
    """Add a first-tick export to the dependency in the disposable packaging tree."""
    restunts = ROOT / 'third_party/restunts-bb11'
    with ExitStack() as restore:
        configure_snapshot(restunts, restore)
        yield


def configure_snapshot(restunts, restore):
    generated = ROOT / 'tools/typed_replay_snapshot.c'
    generated.write_text(snapshot_source())
    restore.callback(generated.unlink)

    repldump = restunts / 'src/restunts/repldump/repldump.c'
    restore.callback(repldump.write_bytes, repldump.read_bytes())
    source = repldump.read_text()
    point = '\t\tupdate_gamestate();'
    if source.count(point) != 1:
        raise ValueError('The upstream replay update hook has changed')
    repldump.write_text(source.replace(point, '''
        if (!snapshot_written) {
            void stunts_write_snapshot(void);
            stunts_write_snapshot();
            snapshot_written = 1;
        }
''' + point).replace(
        '\twhile (gameconfig.game_recordedframes > state.game_frame) {',
        '\tint snapshot_written = 0;\n\twhile (gameconfig.game_recordedframes > state.game_frame) {',
        1,
    ))
    local_symbols = {
        'kevinrnd.c': ('g_kevinrandom_seed',),
        'math/math.c': ('math_mat_rot_temp', 'math_mat_x_rot', 'math_mat_y_rot', 'math_mat_z_rot'),
        'owoot/owoot_wheels.c': ('wheel_controls',),
    }
    for name, symbols in local_symbols.items():
        path = restunts / 'src/restunts/c' / name
        restore.callback(path.write_bytes, path.read_bytes())
        source = path.read_text()
        for symbol in symbols:
            pattern = rf'^static (?=[^\n;()]*\b{symbol}\b[^\n;]*;)'
            source, count = re.subn(pattern, '', source, flags=re.MULTILINE)
            if count != 1:
                raise ValueError(f'The upstream declaration of {symbol} has changed')
        path.write_text(source)
    cmake_file = restunts / 'CMakeLists.txt'
    restore.callback(cmake_file.write_bytes, cmake_file.read_bytes())
    with cmake_file.open('a') as cmake:
        cmake.write('''
target_sources(repldump PRIVATE "${CMAKE_CURRENT_LIST_DIR}/../../tools/typed_replay_snapshot.c")
target_include_directories(repldump PRIVATE "${CMAKE_CURRENT_LIST_DIR}/../../src/simulation")
add_executable(stunts_adlib_reference "${CMAKE_CURRENT_LIST_DIR}/../../tools/music_adlib_reference.c"
    ${core}/audio/audio_engine.c ${core}/audio/audio_context.c
    ${core}/audio/audio_channels.c ${core}/audio/audio_sequence.c)
target_link_libraries(stunts_adlib_reference PRIVATE restunts_options restunts_opl)
target_compile_definitions(stunts_adlib_reference PRIVATE RESTUNTS_SDL3)
target_compile_options(stunts_adlib_reference PRIVATE -O2 -fwrapv -ffunction-sections -fdata-sections)
target_link_options(stunts_adlib_reference PRIVATE -Wl,--gc-sections)
if(MINGW)
    target_compile_options(stunts_adlib_reference PRIVATE -flto)
    target_link_options(stunts_adlib_reference PRIVATE -flto)
endif()
''')
