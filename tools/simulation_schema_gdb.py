"""Executed by GDB, exporting target types without reading target memory."""

import gdb, json, os

root = os.environ["STUNTS_ROOT"]


def schema(t):
    t = t.strip_typedefs()
    if t.code == gdb.TYPE_CODE_ARRAY:
        low, high = t.range()
        assert low == 0
        return {"kind": "array", "length": high + 1, "item": schema(t.target())}
    if t.code in (gdb.TYPE_CODE_STRUCT, gdb.TYPE_CODE_UNION):
        fields = {}
        for f in t.fields()[:1] if t.code == gdb.TYPE_CODE_UNION else t.fields():
            child = schema(f.type)
            if f.name is None:
                fields.update(child["fields"])
            else:
                fields[f.name] = child
        return {"kind": "struct", "fields": fields}
    if t.code == gdb.TYPE_CODE_PTR:
        return {"kind": "pointer"}
    if t.code in (
        gdb.TYPE_CODE_INT,
        gdb.TYPE_CODE_CHAR,
        gdb.TYPE_CODE_ENUM,
        gdb.TYPE_CODE_BOOL,
    ):
        return {"kind": "integer", "bytes": t.sizeof}
    raise RuntimeError(str(t))


result = {}
for line in open(root + "/build/simulation/symbols.txt"):
    parts = line.split()
    if (
        len(parts) != 4
        or (
            parts[2] != "B"
            and parts[3] not in ("cached_plane_heading", "cached_wheel_heading")
        )
        or parts[3].startswith("__")
    ):
        continue
    name = parts[3]
    try:
        v = gdb.parse_and_eval(name)
        t = v.type
        if (
            "[]" in str(t).replace(" ", "")
            and t.strip_typedefs().code == gdb.TYPE_CODE_ARRAY
        ):
            t = t.target().array(int(parts[1], 16) // t.target().sizeof - 1)
        result[name] = {
            "type": str(t),
            "schema": schema(t),
            "address": int(parts[0], 16),
        }
    except gdb.error as e:
        raise RuntimeError(name + ":" + str(e))
json.dump(result, open(root + "/generated/simulation/schema.json", "w"), indent=2)
