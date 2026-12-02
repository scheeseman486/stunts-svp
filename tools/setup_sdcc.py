#!/usr/bin/env python3
"""Install the pinned Z80 compiler privately; no system package changes."""
import hashlib
import io
import os
import subprocess
import tarfile
import urllib.request
from project_paths import CACHE, TOOLING

PACKAGES = {
    'sdcc_4.2.0+dfsg-1_amd64.deb': '2fd13302557c85872d6f8517dee62f4468d53df3b75ad999e30cb158093bef17',
    'sdcc-libraries_4.2.0+dfsg-1_all.deb': '981d07abbc0a5203af88c915062790f698bca3f322193c23df9c7c68eca8accd',
}

def prepare():
    root=TOOLING/'sdcc'
    exe = '.exe' if os.name == 'nt' else ''
    required=[f'usr/bin/sdcc{exe}',f'usr/bin/sdasz80{exe}','usr/share/sdcc/lib/z80/z80.lib','usr/share/sdcc/include/stddef.h']
    if all((root/name).is_file() for name in required):return root/'usr/bin'
    if os.name == 'nt':
        raise FileNotFoundError(f'Missing bundled Windows SDCC tools in {root}')
    downloads=CACHE/'downloads';downloads.mkdir(parents=True,exist_ok=True)
    root.mkdir(parents=True,exist_ok=True)
    for name,digest in PACKAGES.items():
        path=downloads/name
        if not path.exists():urllib.request.urlretrieve('https://deb.debian.org/debian/pool/main/s/sdcc/'+name,path)
        assert hashlib.sha256(path.read_bytes()).hexdigest()==digest,name
        data=subprocess.check_output(['ar','p',path,'data.tar.xz'])
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:archive.extractall(root,filter='data')
    return root/'usr/bin'

if __name__=='__main__':print(prepare())
