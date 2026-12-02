"""Offline resource bounds for the converted track meshes and existing LODs."""

def declarations(registry, models, pairs):
    low = list(range(len(registry)))
    assigned = set()
    for high, coarse in pairs:
        if high == 65535 or coarse == 65535 or high in assigned:
            continue
        a, b = models[registry[high]], models[registry[coarse]]
        assert len(b["vertices"]) <= len(a["vertices"])
        assert len(b["faces"]) <= len(a["faces"])
        low[high] = coarse
        assigned.add(high)
    rows = []
    for i, name in enumerate(registry):
        words = fallback = 0
        for face in models[name]["faces"]:
            count = face.get("count", len(face["vertices"]))
            # A clipped triangle has <=8 vertices. The clipped wheel fallback
            # has <=6 outer-hull commands and <=3 for each disk: 12*19 words.
            # A clipped quad may need two <=8-vertex raster commands.
            words += 228 if count == 12 else 6 if count < 3 else 38 if count == 4 else 19
            fallback += count != 3
        if 'source_quad_budget' in models[name]:
            prior=models[name]['source_quad_budget'];words=prior['words'];fallback=prior['fallback']
        rows.append("{" + f"{low[i]},{min(words,12283)},{fallback}" + "}")
    return ["#define TRACK_LOD_METADATA 1",
            "typedef struct {u16 low,words,fallback;} TrackLodCost;",
            "static const TrackLodCost track_lod_cost[] ASSET={" + ",".join(rows) + "};"]
