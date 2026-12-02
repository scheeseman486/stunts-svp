"""Offline word-oriented SVP portrait codec prototype; no target timing claim.

Big-endian 16-bit tokens: top two bits select literal (0), repeated word (1),
or overlapping previous-output copy (2). Low 14 bits store length minus one.
Repeat/copy tokens have one following value/distance word. Type 3 is invalid.
The caller supplies an exact decoded word count and compressed byte length.
"""
import struct


def words(data):
    if len(data) & 1:
        raise ValueError('Odd word stream')
    return list(struct.unpack('>' + str(len(data) // 2) + 'H', data))


def pack(values):
    return struct.pack('>' + str(len(values)) + 'H', *values)


def encode(data, *, prefix=b''):
    if len(prefix) & 1:
        raise ValueError('Odd word history')
    source = words(prefix + data)
    out, literal, positions = [], [], {}

    def flush():
        if literal:
            out.append(len(literal) - 1)
            out.extend(literal)
            literal.clear()

    def remember(index):
        if index + 3 <= len(source):
            chain = positions.setdefault(tuple(source[index:index + 3]), [])
            chain.append(index)
            del chain[:-32]

    at = len(prefix) // 2
    distance_limit = 32767 if at else 65535
    for index in range(at):
        remember(index)
    while at < len(source):
        run = 1
        while at + run < len(source) and run < 16384 and source[at + run] == source[at]:
            run += 1
        length, distance = 0, 0
        key = tuple(source[at:at + 3])
        for previous in reversed(positions.get(key, [])):
            if at - previous > distance_limit:
                break
            size = 3
            while size < min(16384, len(source) - at) and source[previous + size] == source[at + size]:
                size += 1
            if size > length:
                length, distance = size, at - previous
        if run >= 3 and run >= length:
            flush()
            out.extend([0x4000 | (run - 1), source[at]])
            count = run
        elif length >= 3:
            flush()
            out.extend([0x8000 | (length - 1), distance])
            count = length
        else:
            literal.append(source[at])
            count = 1
            if len(literal) == 16384:
                flush()
        for index in range(at, at + count):
            remember(index)
        at += count
    flush()
    return pack(out)


def decode(data, count, *, prefix=b''):
    if count < 0:
        raise ValueError('Negative output size')
    source = words(data)
    out, at = words(prefix), 0
    first = len(out)
    limit = first + count
    while len(out) < limit:
        if at == len(source):
            raise ValueError('Missing control word')
        tag = source[at]
        at += 1
        kind, length = tag >> 14, (tag & 16383) + 1
        if kind == 3 or len(out) + length > limit:
            raise ValueError('Invalid token or output overflow')
        if kind == 0:
            if at + length > len(source):
                raise ValueError('Truncated literal')
            out.extend(source[at:at + length])
            at += length
        else:
            if at == len(source):
                raise ValueError('Missing repeat/copy operand')
            value = source[at]
            at += 1
            if kind == 1:
                out.extend([value] * length)
            else:
                if not value or value > len(out):
                    raise ValueError('Invalid back-reference')
                for _ in range(length):
                    out.append(out[-value])
    if at != len(source):
        raise ValueError('Trailing input')
    return pack(out[first:])
