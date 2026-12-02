"""Preserve DOS zero-mask polygon materials without changing queue geometry."""
import re

from project_paths import ROOT


def invisible_polygon_materials():
    text = (ROOT / 'third_party/restunts-bb11/src/restunts/c/data/full_data.c').read_text()

    def table(name):
        body = text.split('legacy_s16 ' + name + '[SHAPE3D_MATERIAL_COUNT] = {', 1)[1].split('};', 1)[0]
        values = [int(x) for x in re.findall(r'-?\d+', body)]
        assert len(values) == 129, name
        return values

    patterns = table('material_pattern_list')
    masks = table('material_pattern2_list')
    # shape3d_render_polygons skips preRender_patterned when a MASKED
    # polygon has a zero mask. Other primitive types still use its color.
    return frozenset(i for i, (kind, mask) in enumerate(zip(patterns, masks))
                     if kind == 1 and mask == 0)


def apply(models):
    invisible = invisible_polygon_materials()
    changed = []
    for name, model in models.items():
        sources = model.get('source_primitives', [])
        faces = []
        for i, face in enumerate(model['faces']):
            source = face.get('source_primitive')
            if (source is not None and source < len(sources)
                    and 3 <= sources[source]['kind'] <= 10
                    and face['material'] in invisible):
                # Zero nibbles leave existing pixels intact in the SVP's
                # masked framebuffer writes. Keep the parent/child queue,
                # visibility, depth anchor, winding and all geometry intact.
                face['color'] = 0
                face['flags'] &= ~4
                faces.append(i)
        if faces:
            changed.append(dict(model=name, resource=model.get('resource'),
                                paint=model.get('paint'), faces=faces))
    return dict(invisible_polygon_materials=sorted(invisible), models=changed,
                converted_faces=sum(len(c['faces']) for c in changed))
