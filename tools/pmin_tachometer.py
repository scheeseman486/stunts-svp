"""Fit PMIN's original tachometer endpoints to the workshop panel."""
import base64

from cockpit_instruments import line


def needle_header(simulation, wheels, images):
    # The panel in the authored dash starts at (96,172). Its original
    # 80-pixel width occupies 64 H32 pixels and its height is unchanged.
    def screen(x, y):
        return 96 + (4*x + 2)//5, 172 + y

    center = simulation['revcenter']
    pivot = screen(center['px'], center['py'])
    count = simulation['revnumpoints']
    endpoints = simulation['revpoints'][:2*count]
    poses = []
    for side in (None, 'left', 'right'):
        mask = {int(tile): base64.b64decode(rgba) for tile, rgba in wheels.get(side, {}).items()}
        readings = []
        poses.append(readings)
        for ex, ey in zip(endpoints[::2], endpoints[1::2]):
            pixels = []
            for x, y in line(pivot, screen(ex, ey)):
                wheel = mask.get(y//8*32 + x//8)
                if wheel is None or wheel[4*(y%8*8 + x%8) + 3] == 0:
                    pixels.append((x, y))
            readings.append(pixels)
    return sprite_frames('pmin', poses, 4, images)


def sprite_frames(car, poses, ink, images, instrument='rpm'):
    """Intern tightly cropped sprite images and their per-reading SAT descriptors."""
    count = len(poses[0])
    frames = {}
    lookup = []
    for readings in poses:
        for pixels in readings:
            if not pixels:
                pixels = [(0, 0)]  # Fully masked needle uses one transparent tile.
                colour = 0
            else:
                colour = ink
            left = min(x for x, y in pixels)
            top = min(y for x, y in pixels)
            width = (max(x for x, y in pixels) - left)//8 + 1
            height = (max(y for x, y in pixels) - top)//8 + 1
            assert width <= 4 and height <= 4
            words = [0] * (width*height*16)
            for x, y in pixels:
                x -= left
                y -= top
                # VDP sprites store columns of tiles.
                i = (x//8*height + y//8)*16 + y%8*2 + x%8//4
                words[i] |= colour << (4*(3 - x%4))
            image = images.setdefault(tuple(words), f'shared_gauge_image_{len(images)}')
            frame = (image, len(words)*2, (width-1)<<10 | (height-1)<<8, left, top)
            lookup.append(frames.setdefault(frame, len(frames)))

    assert len(frames) <= 256
    header = [f'#define {car.upper()}_{instrument.upper()}_COUNT {count}\n']
    header.append(f'static const CockpitNeedle {car}_{instrument}_frames[]={{\n')
    for image, size, shape, x, y in frames:
        header.append(f'{{{image},{size},{shape},{x},{y}}},\n')
    header.extend(['};\n', f'static const u8 {car}_{instrument}_lookup[]={{' + ','.join(map(str, lookup)) + '};\n'])
    return ''.join(header), max(frame[1]//32 for frame in frames)
