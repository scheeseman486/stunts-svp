#!/usr/bin/env python3
"""Package an offline Linux or Windows ROM builder from prepared source tools."""
import argparse
from datetime import datetime, timezone
import importlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sysconfig
import stat
import struct
import tempfile
import zipfile

from build_resources import apply, command
from project_paths import GAME_ROM, ROOT, NATIVE_DEBUG, SSP_ASSEMBLER
from rom_builder_art import CAR, INTRO, RESULTS, TRACK, OPPONENT, DosArt, car_text_and_graphs
from rom_builder_art import make_patches as patch_art
from rom_builder_cockpits import DosCockpits, make_patches as patch_cockpits
from rom_builder_inputs import sha256
from rom_builder_linux import INTERPRETER, interpreter_field
from setup_sdcc import prepare as sdcc


STUNPACK = Path('third_party/stunpack/src/stunpack')
SDK = Path('third_party/m68k-elf-7.1.0-Linux-x86_64')
OUT = ROOT / 'artifacts/delivery/stunts-rom-builder-linux-x86_64'
WINDOWS_OUT = ROOT / 'artifacts/delivery/stunts-rom-builder.exe'
APPIMAGE_OUT = ROOT / 'artifacts/delivery/stunts-rom-builder-x86_64.AppImage'
RUNTIME_COMMANDS = ('python3', 'node')
LINUX_LOADER = Path('usr/lib/ld-linux-x86-64.so.2')
IGNORED = shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo', '.git')
RUNTIME_SOURCES = ROOT / 'tools/rom_builder_data/runtime-sources.txt'


def copy(source, destination, ignore=IGNORED):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, destination, ignore=ignore)
    else:
        shutil.copy2(source, destination)


def stage_project(project, platform):
    entries = [
        'Makefile', 'src',
        CAR / 'comparison.json', TRACK / 'comparison.json',
        INTRO / 'boot-ntsc-u.project.json', INTRO / 'boot-pal-j.project.json',
        OPPONENT / 'manifest.json', RESULTS / 'manifest.json',
        RESULTS / 'catalog.json', 'release-inputs/qualification.json', 'patches',
        'third_party/restunts-bb11/tools/scripts/extract-game-music.py',
        'third_party/restunts-bb11/src/restunts/c',
        'third_party/restunts-bb11/CMakeLists.txt',
        'third_party/restunts/src/restunts/asm/seg003.asm',
        'generated/simulation/schema.json',
    ]
    if platform == 'linux':
        entries.extend((STUNPACK, SSP_ASSEMBLER.relative_to(ROOT),
                        sdcc().parents[1].relative_to(ROOT),
                        '.cache/tooling/rom-builder/intro-studio-trace'))
        entries.extend((NATIVE_DEBUG / name).relative_to(ROOT)
                       for name in ('repldump', 'stunts_adlib_reference', 'libnuked-opl2.so'))
    entries.extend(p.relative_to(ROOT) for p in (ROOT / RESULTS).glob('*/clip-4.ids'))
    # The release checkout also contains packaging and development tools.
    entries.extend(RUNTIME_SOURCES.read_text().splitlines())
    for name in entries:
        copy(ROOT / name, project / name)
    if platform == 'linux':
        copy(ROOT / SDK, project / SDK, ignore=shutil.ignore_patterns('*-gdb', '*-gdb-add-index'))
    for name in ('docs/implementation', 'docs/research'):
        (project / name).mkdir(parents=True, exist_ok=True)


def write_patches(directory, supplied):
    reference = (ROOT / GAME_ROM).read_bytes()
    stamp, = re.findall(rb'Version 1\.1-1 \(([A-Z][a-z]{2} +\d{1,2} \d{4})\)', reference)
    date = datetime.strptime(stamp.decode('ascii'), '%b %d %Y').replace(tzinfo=timezone.utc)
    dos = DosCockpits(ROOT / STUNPACK, supplied)
    patch_cockpits(ROOT, directory / 'cockpits', dos)
    patch_art(ROOT, directory / 'art', DosArt(dos))
    for name, expected in car_text_and_graphs(ROOT, supplied).items():
        if (ROOT / CAR / name).read_bytes() != expected:
            raise ValueError(f'DOS description/graph preparation differs for {name}')
    (directory / 'production.json').write_text(json.dumps(
        {'source_date_epoch': int(date.timestamp()), 'rom_sha256': sha256(reference)}) + '\n')


def dependencies(path):
    result = subprocess.run(['ldd', path], text=True, capture_output=True)
    for line in result.stdout.splitlines():
        if 'not found' in line:
            raise RuntimeError(f'Missing shared library for {path}: {line.strip()}')
        match = re.search(r'(?:=> )?(/\S+) \(', line)
        if match is not None:
            yield Path(match[1])


def libraries(runtime, executables):
    lib = runtime / 'usr/lib'
    for path in executables:
        if path.is_file() and interpreter_field(path) is not None:
            for library in dependencies(path):
                dest = lib / library.name
                if not dest.exists():
                    copy(library, dest)


def stage_runtime(runtime):
    tools = []
    for name in RUNTIME_COMMANDS:
        source = shutil.which(name)
        if source is None:
            raise RuntimeError(f'Missing packaging host command {name}')
        dest = runtime / 'usr/bin' / name
        copy(Path(source).resolve(), dest)
        tools.append(dest)

    root = Path(sysconfig.get_path('stdlib'))
    python = runtime / 'usr/lib' / root.name
    copy(root, python, ignore=shutil.ignore_patterns(
        'site-packages', '__pycache__', 'test', 'tests', 'config-*', 'ensurepip'))
    bootstrap = [runtime / 'rom_builder_bootstrap.py', tools[0]]
    copy(ROOT / 'tools/rom_builder_bootstrap.py', bootstrap[0])
    copy(ROOT / 'tools/rom_builder_linux.py', runtime / 'rom_builder_linux.py')
    stdlib = [path for path in python.rglob('*') if path.is_file()]
    bootstrap += stdlib
    extension_modules = list(python.rglob('*.so'))
    bootstrap_libs = {library for path in [tools[0], *extension_modules]
                      for library in dependencies(path)}
    bootstrap_libs.add(Path('/lib64/ld-linux-x86-64.so.2'))
    for library in sorted(bootstrap_libs):
        dest = runtime / 'usr/lib' / library.name
        if not dest.exists():
            copy(library, dest)
        bootstrap.append(dest)

    packages = python / 'site-packages'
    for name, wheel in (('numpy', 'numpy'), ('PIL', 'pillow')):
        source = Path(importlib.import_module(name).__file__).parent
        copy(source, packages / name)
        sibling = source.parent / (wheel + '.libs')
        if sibling.is_dir():
            copy(sibling, packages / sibling.name)
    for path in sorted(packages.rglob('*.so')):
        for library in dependencies(path):
            dest = runtime / 'usr/lib' / library.name
            if not dest.exists():
                copy(library, dest)

    project = runtime / 'project'
    repldump = project / NATIVE_DEBUG.relative_to(ROOT) / 'repldump'
    music = repldump.with_name('stunts_adlib_reference')
    executables = [*tools, *project.joinpath(SDK).rglob('*'),
                   *project.joinpath('.cache/tooling').rglob('*'), project / STUNPACK]
    libraries(runtime, executables)
    relocations = {}
    for path in executables:
        if not path.is_file() or interpreter_field(path) is None:
            continue
        subprocess.run(['patchelf', '--set-interpreter', INTERPRETER, path], check=True)
        field = interpreter_field(path)
        if field is None:
            raise RuntimeError(f'No interpreter field after relocating {path}')
        relocations[path.relative_to(runtime).as_posix()] = field

    (runtime / 'runtime.json').write_text(json.dumps({
        'platform': 'linux', 'python': 'usr/bin/python3',
        'interpreter': LINUX_LOADER.as_posix(),
        'python_packages': packages.relative_to(runtime).as_posix(),
        'repldump': repldump.relative_to(runtime).as_posix(),
        'music_reference': music.relative_to(runtime).as_posix(), 'relocations': relocations,
    }))
    return set(bootstrap)


def write_executable(stream, launcher, runtime, bootstrap):
    with launcher.open('rb') as binary:
        shutil.copyfileobj(binary, stream)
    offset = stream.tell()
    for path in sorted(bootstrap):
        name = path.relative_to(runtime).as_posix().encode()
        stream.write(struct.pack('<IIQ', len(name), stat.S_IMODE(path.stat().st_mode), path.stat().st_size))
        stream.write(name)
        with path.open('rb') as data:
            shutil.copyfileobj(data, stream)
    stream.write(bytes(16))

    with zipfile.ZipFile(stream, mode='w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(runtime.rglob('*')):
            if path not in bootstrap:
                archive.write(path, path.relative_to(runtime).as_posix())
    stream.write(struct.pack('<8sQ', b'STUNTS01', offset))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--platform', choices=('linux', 'windows', 'appimage'), default='linux')
    args = parser.parse_args()
    apply()
    if args.platform == 'appimage':
        import package_linux_appimage
        package_linux_appimage.check_host()
    defaults = {'linux': OUT, 'windows': WINDOWS_OUT, 'appimage': APPIMAGE_OUT}
    output = (args.output or defaults[args.platform]).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='stunts-builder-package-') as workspace:
        stage = Path(workspace)
        runtime = stage / 'runtime'
        project = runtime / 'project'
        stage_project(project, 'windows' if args.platform == 'windows' else 'linux')
        if args.platform == 'windows':
            import prepare_windows_builder
            bootstrap = prepare_windows_builder.stage(runtime, project, sdcc())
            bootstrap_script = runtime / 'rom_builder_bootstrap.py'
            copy(ROOT / 'tools/rom_builder_bootstrap.py', bootstrap_script)
            bootstrap.add(bootstrap_script)
            launcher = stage / 'launcher.exe'
            compile_args = [prepare_windows_builder.CC, '-municode', '-mwindows',
                            ROOT / 'tools/rom_builder_native_win32.c', '-lbcrypt', '-luser32']
        else:
            bootstrap = stage_runtime(runtime)
            launcher = stage / 'launcher'
            compile_args = ['cc', ROOT / 'tools/rom_builder_native_linux.c']
        payload = output
        if args.platform == 'appimage':
            package_linux_appimage.stage_gui(runtime)
            compile_args.append('-DSTUNTS_APPIMAGE')
            payload = stage / 'StuntsSVP.AppDir/AppRun'
            payload.parent.mkdir()
        subprocess.run(command([*compile_args, '-static', '-std=c11', '-Os', '-Wall', '-Wextra',
                                '-Werror', '-o', launcher]), check=True)
        with tempfile.NamedTemporaryFile(dir=payload.parent, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                write_executable(stream, launcher, runtime, bootstrap)
                stream.flush()
                temporary.chmod(0o755)
                temporary.replace(payload)
            finally:
                temporary.unlink(missing_ok=True)
        if args.platform == 'appimage':
            package_linux_appimage.write_appimage(payload.parent, output)
    print(f'{output} ({output.stat().st_size:,} bytes)')


if __name__ == '__main__':
    main()
