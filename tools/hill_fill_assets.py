"""Merge the original coplanar hill-fill tiles into one footprint-sized mesh."""
import copy
import math


def generate(registry, models, base_id, prefix="model_"):
    base = models[registry[base_id]]
    assert len(base["faces"]) == 2
    assert all(v[1] == 0 and v[0] in (-513, 0, 513) and v[2] in (-513, 0, 513)
               for v in base["vertices"])
    ids = [base_id]
    for multi in range(1, 4):
        mesh = copy.deepcopy(base)
        face=copy.deepcopy(base["faces"][0])
        face["vertices"]=base["source_primitives"][0]["indices"].copy()
        # Visibility of this upward horizontal plane is tested once at submit;
        # avoid a per-primitive projected-area calculation on the SVP.
        face["flags"]|=1
        mesh["faces"]=[face]
        for vertex in mesh["vertices"]:
            for axis, bit in [(0, 2), (2, 1)]:
                if multi & bit and vertex[axis]:
                    # The original fills are centered +/-512 apart. Preserve
                    # their union's +/-1025 perimeter, including its overlap.
                    vertex[axis] += 512 if vertex[axis] > 0 else -512
        mesh["radius"] = math.ceil(math.sqrt(max(sum(c * c for c in v) for v in mesh["vertices"])))
        mesh["hill_fill_footprint"] = [1 + bool(multi & 2), 1 + bool(multi & 1)]
        name = f"{prefix}{len(registry):03d}"
        ids.append(len(registry))
        registry.append(name)
        models[name] = mesh
    return ids


def declarations(ids):
    return ["#define TRACK_HILL_FILL_METADATA 1",
            "static const u16 track_hill_fills[4] ASSET={" + ",".join(map(str, ids)) + "};"]
