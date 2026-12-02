#!/usr/bin/env python3
"""Install pinned tools locally; never change sibling projects or system packages."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import urllib.request
from project_paths import CACHE, TOOLING, assert_disposable_build

from check_build_layout import check as check_layout
from build_resources import apply as limit_build

ROOT = Path(__file__).resolve().parents[1]

def run(args, **kwargs):
    subprocess.run([str(x) for x in args], check=True, cwd=ROOT, **kwargs)

def main():
    limit_build()
    check_layout()
    assert_disposable_build()
    parser = argparse.ArgumentParser()
    parser.add_argument('--ares', action='store_true', help='also build the ares desktop accuracy reference')
    parser.add_argument('--builder-only', action='store_true', help='install only ROM builder dependencies')
    args = parser.parse_args()
    dependencies = json.loads((ROOT / 'tools/dependencies.json').read_text())
    third = ROOT / 'third_party'
    third.mkdir(exist_ok=True)
    for name, dependency in dependencies['repositories'].items():
        if args.builder_only and name not in {'restunts', 'restunts-bb11', 'svpdev', 'stunpack'}:
            continue
        destination = third / name
        if destination.exists():
            actual = subprocess.check_output(['git', '-C', str(destination), 'rev-parse', 'HEAD'], text=True).strip()
            if actual != dependency['commit']:
                raise SystemExit(f'{name}: HEAD differs from pinned commit; checkout left unchanged')
        else:
            run(['git', 'init', destination])
            run(['git', '-C', destination, 'remote', 'add', 'origin', dependency['url']])
            run(['git', '-C', destination, 'fetch', '--depth', '1', 'origin', dependency['commit']])
            run(['git', '-C', destination, 'checkout', '--detach', 'FETCH_HEAD'])
    CACHE.mkdir(exist_ok=True)
    TOOLING.mkdir(exist_ok=True)
    for name, dependency in dependencies.get('downloads', {}).items():
        if args.builder_only:
            continue
        destination = third / 'hardware-docs' / name
        destination.parent.mkdir(exist_ok=True)
        if not destination.exists():
            urllib.request.urlretrieve(dependency['url'], destination)
        if hashlib.sha256(destination.read_bytes()).hexdigest() != dependency['sha256']:
            raise SystemExit(f'{name}: reference download SHA-256 mismatch')
    dependency = dependencies['toolchain']
    if not (third / dependency['directory']).exists():
        downloads = CACHE / 'downloads'
        downloads.mkdir(exist_ok=True)
        archive = downloads / 'm68k-toolchain.tar.xz'
        if not archive.exists():
            urllib.request.urlretrieve(dependency['url'], archive)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != dependency['sha256']:
            raise SystemExit('68000 toolchain archive SHA-256 mismatch')
        with tarfile.open(archive) as tar:
            tar.extractall(third, filter='data')
    assembler = third / 'svpdev/tools/ssp16asm'
    shutil.copyfile(ROOT / 'tools/ssp16asm.Cargo.lock', assembler / 'Cargo.lock')
    env = dict(os.environ, CARGO_HOME=str(CACHE / 'cargo'), CARGO_TARGET_DIR=str(TOOLING / 'ssp16asm'))
    run(['cargo', 'build', '--jobs', '1', '--locked', '--release', '--manifest-path', assembler / 'Cargo.toml'], env=env)
    if not args.builder_only:
        run(['make', '-C', third / 'genesis-plus-gx', '-f', 'Makefile.libretro', '-j1', 'HAVE_CHD=0'])
    run(['make', '-C', third / 'stunpack', '-j1'])
    if args.ares:
        run(['cmake', '-S', third / 'ares', '-B', TOOLING / 'ares', '-G', 'Ninja',
             '-DARES_CORES=md', '-DARES_PROFILE_ACCURACY=ON',
             '-DARES_ENABLE_LIBRASHADER=OFF', '-DARES_ENABLE_CHD=OFF', '-DCMAKE_BUILD_TYPE=Release'])
        run(['cmake', '--build', TOOLING / 'ares', '-j1'],
            env=dict(os.environ, CCACHE_DIR=str(CACHE / 'ccache')))
    run([third / dependency['directory'] / 'bin/m68k-elf-gcc', '--version'])
    print('Project-local Genesis/SVP tools ready. Run make check.')

if __name__ == '__main__':
    main()
