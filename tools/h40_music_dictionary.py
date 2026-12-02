"""Share overlapping pairs of 16-bit words among the accepted music streams."""
from collections import Counter, defaultdict
from struct import iter_unpack, pack

def music_word_dictionary(songs):
    pairs = [list(iter_unpack('>HH', data.ljust((len(data)+3)&~3, b'\0'))) for data in songs]
    # Each pair is an edge. Walking its successor lets two four-byte
    # patterns share the word where their edges meet.
    edges = set(edge for song in pairs for edge in song)
    outgoing = defaultdict(list)
    incoming = Counter(second for _, second in edges)
    for first, second in sorted(edges, reverse=True):
        outgoing[first].append(second)
    pool, indices = [], {}
    starts = sorted(outgoing, key=lambda value: (incoming[value]-len(outgoing[value]), value))
    for first in starts:
        while outgoing[first]:
            pool.append(first)
            begin = first
            while outgoing[begin]:
                end = outgoing[begin].pop()
                indices[begin, end] = (len(pool)-1)*2
                pool.append(end)
                begin = end
    binary = pack('>'+'H'*len(pool), *pool)
    streams = [[indices[pair] for pair in song] for song in pairs]
    assert len(binary) < 32768
    for i, stream in enumerate(streams):
        assert b''.join(binary[pos:pos+4] for pos in stream)[:len(songs[i])] == songs[i]
    return binary, streams
