"""Original-format synthetic primitives exercising insertion and suppression."""

from itertools import product
import struct


def points(depths, flags, hidden=()):
    return [
        (f, [(1000 if i in hidden else 0, 0, z)])
        for i, (z, f) in enumerate(zip(depths, flags))
    ]


def cases():
    return [
        ("child-own-depth-cursor", points([300, 100, 400, 200], [1, 3, 3, 1])),
        (
            "hidden-parent",
            points([300, 250, 100, 400, 200, 150], [1, 1, 3, 3, 1, 3], {1}),
        ),
        ("hidden-child-keeps-sibling", points([300, 100, 400, 200], [1, 3, 3, 1], {1})),
        (
            "backface-parent",
            [
                (0, [(-32, -32, 200), (32, -32, 200), (0, 32, 200)]),
                (3, [(0, 0, 300)]),
                (1, [(0, 0, 400)]),
            ],
        ),
        ("behind-camera-parent", points([-100, 300, 200], [1, 3, 1])),
        (
            "visible-empty-parent",
            [(1, [(0, 0, 300)] * 3), (3, [(0, 0, 100)]), (1, [(0, 0, 200)])],
        ),
        (
            "tessellation-boundary",
            [
                (1, [(-40, -30, 300), (-40, 30, 300), (40, 30, 300), (40, -30, 300)]),
                (3, [(0, 0, 100)]),
                (1, [(0, 0, 200)]),
            ],
        ),
        ("two-shape-boundary", points([200, 100, 400, 300], [1, 3, 3, 1])),
        ("leading-child", points([300, 100, 200], [3, 3, 1])),
        ("equal-depth", points([200] * 6, [1, 3, 1, 3, 3, 1])),
        (
            "negative-own-depth",
            [
                (
                    1,
                    [
                        (-40, -30, -1024),
                        (-40, 30, 256),
                        (40, 30, 256),
                        (40, -30, -1024),
                    ],
                ),
                (3, [(0, 0, 100)]),
                (1, [(0, 0, 200)]),
            ],
        ),
        (
            "near-and-line-fallback",
            [
                (1, [(-32, -32, 20), (-32, 32, 200), (32, 32, 200)]),
                (3, [(-12, 0, 400), (12, 0, 400)]),
                (1, [(0, 0, 300)]),
            ],
        ),
    ]


def source_shape(primitives, object_index=0):
    verts = [p for _, points in primitives for p in points]
    lo = [min(p[a] for p in verts) for a in range(3)]
    hi = [max(p[a] for p in verts) for a in range(3)]
    vertices = [
        tuple(hi[a] if mask & (1 << [0, 2, 1][a]) else lo[a] for a in range(3))
        for mask in range(8)
    ]
    records = []
    for i, (flags, points) in enumerate(primitives):
        first = len(vertices)
        vertices.extend(points)
        records.append(
            bytes([len(points), flags, i + object_index * 64])
            + bytes(range(first, len(vertices)))
        )
    assert len(vertices) < 256 and len(records) < 64
    raw = bytes([len(vertices), len(records), 1, 0]) + b"".join(
        struct.pack("<hhh", *p) for p in vertices
    )
    raw += struct.pack("<" + "I" * len(records), *([0xFFFFFFFF] * len(records)))
    raw += bytes(4 * len(records))  # force geometric backface test when bit 0 is clear
    raw += b"".join(records)
    return raw
