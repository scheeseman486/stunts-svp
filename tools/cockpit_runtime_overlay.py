"""Apply exact-context runtime overlays to the playable catalog.

Historical renderer/control sources remain byte-identical. Reject changed
base sources rather than applying an old cockpit hook at a new site.
"""
import hashlib,json,re
from project_paths import ROOT

DIRECTORY=ROOT/'tools/cockpit-runtime'
def source(name):
    meta=json.loads((DIRECTORY/'sources.json').read_text())[name]
    original=(ROOT/name).read_text()
    assert hashlib.sha256(original.encode()).hexdigest()==meta['base_sha256'],('Refresh cockpit overlay against changed source',name)
    lines=original.splitlines(True);out=[];cursor=0
    patch=(DIRECTORY/meta['patch']).read_text().splitlines(True)[2:]
    for line in patch:
        if line.startswith('@@'):
            row=int(re.match(r'@@ -(\d+)',line)[1])-1
            assert row>=cursor
            out.extend(lines[cursor:row]);cursor=row
        elif line.startswith(' '):
            assert lines[cursor]==line[1:];out.append(lines[cursor]);cursor+=1
        elif line.startswith('-'):
            assert lines[cursor]==line[1:];cursor+=1
        elif line.startswith('+'):out.append(line[1:])
        else:raise AssertionError(('Unexpected cockpit patch line',line))
    return ''.join(out+lines[cursor:])

def background(directory):
    text=source('src/engine/background.h').replace('"types.h"','"engine/types.h"').replace('"../cockpit.h"','"cockpit.h"')
    text=text.replace('"../../generated/background-assets/assets.h"','"'+str(ROOT/'generated/background-assets/assets.h')+'"')
    (directory/'cockpit_background.h').write_text('#ifndef __ASSEMBLER__\n'+text+'\n#endif\n')
    text=source('src/engine/geometry.c').replace('#include "geometry.h"','#include "engine/geometry.h"')
    (directory/'cockpit_geometry.c').write_text(text)
