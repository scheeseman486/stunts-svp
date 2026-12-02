"""Lossless random-access 8x8 tile records, with a two-word row predictor."""


def encode(tiles):
    offsets, data = [], []
    for words in tiles:
        assert len(words) == 16
        offsets.append(len(data))
        mask, literals = 0, []
        for i, word in enumerate(words):
            assert 0 <= word <= 65535
            if word != (words[i - 2] if i >= 2 else 0):
                mask |= 0x8000 >> i
                literals.append(word)
        data.extend([mask, *literals])
    assert len(data) <= 65535, 'Tile directory requires 16-bit word offsets'
    return offsets, data


def decode(offsets, data):
    result = []
    for tile, offset in enumerate(offsets):
        mask, cursor, words = data[offset], offset + 1, []
        for i in range(16):
            if mask & (0x8000 >> i):
                word = data[cursor]
                cursor += 1
            else:
                word = words[i - 2] if i >= 2 else 0
            words.append(word)
        assert cursor == (offsets[tile + 1] if tile + 1 < len(offsets) else len(data))
        result.append(words)
    return result
