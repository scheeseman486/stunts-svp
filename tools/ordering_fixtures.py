"""Synthetic presentation controls beside the original windmill road.

These are not simulated trajectories. A grass-contact car beyond the windmill
sorts before it; reversing the car/camera heading puts the car in front.
"""

import struct


def windmill_states(base):
    result = {}
    for name, yaw in [("windmill-behind", 768), ("windmill-front", 256)]:
        state = bytearray(base)
        struct.pack_into(
            "<iii",
            state,
            338,
            (10 * 1024 + 512 + 80) * 64,
            8 * 64,
            (12 * 1024 + 512) * 64,
        )
        struct.pack_into("<hhh", state, 338 + 24, yaw, 0, 0)
        state[338 + 194 : 338 + 198] = bytes([4]) * 4
        state[338 + 201] = 0
        result[name] = bytes(state)
    return result
