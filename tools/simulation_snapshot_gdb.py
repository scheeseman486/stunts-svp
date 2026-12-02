"""Run under host GDB at the first original-compatible simulation tick.
Only initialization is captured. Every subsequent state is computed by 68000.
"""

import gdb, json, os

root = os.environ["STUNTS_ROOT"]
schema = json.load(open(root + "/generated/simulation/schema.json"))


def describe(t):
    t = t.strip_typedefs()
    if t.code == gdb.TYPE_CODE_ARRAY:
        low, high = t.range()
        assert low == 0
        return {"kind": "array", "length": high + 1, "item": describe(t.target())}
    if t.code in (gdb.TYPE_CODE_STRUCT, gdb.TYPE_CODE_UNION):
        fields = {}
        for f in t.fields()[:1] if t.code == gdb.TYPE_CODE_UNION else t.fields():
            child = describe(f.type)
            if f.name is None:
                fields.update(child["fields"])
            else:
                fields[f.name] = child
        return {"kind": "struct", "fields": fields}
    if t.code == gdb.TYPE_CODE_PTR:
        return {"kind": "pointer"}
    return {"kind": "integer", "bytes": t.sizeof}


def value(v, s):
    kind = s["kind"]
    if kind == "integer" or kind == "pointer":
        return int(v)
    if kind == "array":
        return [value(v[i], s["item"]) for i in range(s["length"])]
    return {name: value(v[name], field) for name, field in s["fields"].items()}


counts = {
    "track_primary_route_links": 450,
    "track_alternate_route_links": 450,
    "opponent_route_track_indices": 900,
    "player_aero_resistance_table": 64,
    "opponent_aero_resistance_table": 64,
    "reserved_trackside_camera_words": 64,
    "trackside_camera_ground_heights": 64,
    "roadside_sign_headings": 48,
    "trackside_camera_positions": 64,
    "roadside_sign_positions": 48,
    "track_highscore_table": 364,
    "sprite_background_state_stack": 240,
    "replay_header_buffer": 26,
    "track_element_map": 901,
    "track_terrain_map": 901,
    "replay_input_buffer": int(gdb.parse_and_eval("gameconfig.game_recordedframes")),
    "track_route_element_ids": 901,
    "track_route_traversal_flags": 901,
    "roadside_sign_indices_by_tile": 901,
    "track_and_directory_backup": 1964,
    "track_route_columns": 901,
    "track_route_rows": 901,
    "roadside_sign_shape_indices": 48,
    "planptr": 536,
    "wallptr": 191,
    "steerWhlRespTable_ptr": (
        64 if int(gdb.parse_and_eval("framespersec")) == 20 else 62
    ),
}
resources = {}
for name, count in counts.items():
    v = gdb.parse_and_eval(name)
    s = describe(v.type.target())
    resources[name] = {
        "address": int(v),
        "type": str(v.type.target()),
        "item": s,
        "host_item_bytes": v.type.target().sizeof,
        "values": [value(v[i], s) for i in range(count)],
    }
result = {}
for name, info in schema.items():
    v = gdb.parse_and_eval(name)
    result[name] = value(v, info["schema"])
json.dump(
    {"values": result, "resources": resources},
    open(
        os.environ.get("STUNTS_SNAPSHOT", root + "/generated/simulation/initial.json"), "w"
    ),
    indent=2,
)
