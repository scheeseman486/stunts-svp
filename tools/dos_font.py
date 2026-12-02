"""Decode the eight-row Stunts fonts used by the track editor and cockpit."""
import struct

def decode(data):
    height,fixed=struct.unpack_from('<HH',data,14)
    assert height==8
    widths=[];rows=[]
    for offset in struct.unpack_from('<256H',data,22):
        width=(data[offset] if data[20] else fixed) if offset else 0
        start=offset+bool(data[20])
        stride=(width+7)//8
        glyph=[]
        for y in range(height):
            row=data[start+y*stride:start+(y+1)*stride]
            assert len(row)==stride and not any(row[1:]),'Glyph ink exceeds eight columns'
            glyph.append(row[0] if row else 0)
        widths.append(width);rows.append(glyph)
    return widths,rows
