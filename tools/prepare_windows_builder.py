#!/usr/bin/env python3
"""Prepare the native Windows x64 tools for cross-packaging on Linux."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
from zipfile import ZipFile

from build_resources import apply
from project_paths import ROOT


CACHE = ROOT / '.cache/windows-builder'
DOWNLOADS = CACHE / 'downloads'
MINGW = 'x86_64-w64-mingw32'
CC = MINGW + '-gcc'
SDK = Path('third_party/m68k-elf-7.1.0-Linux-x86_64')
WINDOWS_SDK = CACHE / 'm68k-win64'
WINDOWS_SDK_DEST = Path('third_party/m68k-elf-7.1.0-Windows-x86_64')
SDCC = Path('.cache/tooling/sdcc/usr')
# The approved PNG containers use Pillow 13.0.0 with zlib-ng. Its Windows
# wheel reproduces their compressed bytes, including the scanline encoding.
WHEELS = ('numpy-2.2.6-cp312-cp312-win_amd64.whl', 'pillow-13.0.0-cp312-cp312-win_amd64.whl')
SDL = 'SDL3-devel-3.4.0-mingw.tar.gz'
TCLTK = 'python-3.12.10-amd64-tcltk.msi'


def run(args, **kwargs):
    subprocess.run(list(map(str, args)), check=True, **kwargs)


def download(name):
    info = json.loads((ROOT / 'tools/windows_builder_dependencies.json').read_text())[name]
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    path = DOWNLOADS / name
    if not path.is_file():
        with tempfile.NamedTemporaryFile(dir=DOWNLOADS, delete=False) as stream:
            temporary = Path(stream.name)
        try:
            urllib.request.urlretrieve(info['url'], temporary)
            if hashlib.sha256(temporary.read_bytes()).hexdigest() != info['sha256']:
                raise ValueError(f'{name} download SHA-256 mismatch')
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    if hashlib.sha256(path.read_bytes()).hexdigest() != info['sha256']:
        raise ValueError(f'{name} cache SHA-256 mismatch')
    return path


def unpack_tar(name, destination):
    with tarfile.open(download(name)) as archive:
        archive.extractall(destination, filter='data')


def compiler():
    sort_source = ROOT / 'tools/windows_m68k_sort.c'
    sort_digest = hashlib.sha256(sort_source.read_bytes()).hexdigest()
    stamp = CACHE / 'm68k-sort.sha256'
    install = Path('libexec/gcc/m68k-elf/7.1.0')
    tools = ('bin/m68k-elf-objcopy.exe', 'bin/m68k-elf-gcc.exe', 'bin/m68k-elf-ld.exe',
             'lib/gcc/m68k-elf/7.1.0/libgcc.a', install / 'cc1.exe', install / 'lto1.exe')
    if all((WINDOWS_SDK / name).is_file() for name in tools) and (
            stamp.is_file() and stamp.read_text().strip() == sort_digest):
        return WINDOWS_SDK
    sdk = ROOT / SDK
    sources = CACHE / 'm68k-sources'
    sources.mkdir(parents=True, exist_ok=True)
    archives = {'gcc-7.1.0': '.tar.gz', 'binutils-2.28': '.tar.bz2',
                'gmp-6.1.0': '.tar.bz2', 'mpfr-3.1.4': '.tar.bz2', 'mpc-1.0.3': '.tar.gz'}
    for name, extension in archives.items():
        if not (sources / name / 'configure').is_file():
            unpack_tar(name + extension, sources)
    gcc = sources / 'gcc-7.1.0'
    # GCC 7's optional registry lookup includes windows.h after redefining abort.
    # The portable SDK resolves its prefix relative to the compiler executable.
    prefix = gcc / 'gcc/prefix.c'
    text = prefix.read_text()
    patched = '#include "config.h"\n#undef ENABLE_WIN32_REGISTRY\n'
    if patched not in text:
        text = text.replace('#include "config.h"\n', patched, 1)
        prefix.write_text(text)
    for dependency in ('gmp-6.1.0', 'mpfr-3.1.4', 'mpc-1.0.3'):
        link = gcc / dependency.split('-', 1)[0]
        if not link.exists():
            link.symlink_to(sources / dependency, target_is_directory=True)
    build = subprocess.check_output(['gcc', '-dumpmachine'], text=True).strip()
    configure = [f'--build={build}', f'--host={MINGW}', '--target=m68k-elf',
                 f'--prefix={WINDOWS_SDK}', '--disable-nls', '--disable-werror']
    c_flags = ('-O0 -fcommon -std=gnu11 -Wno-error=implicit-function-declaration '
               '-Wno-error=incompatible-pointer-types -Wno-error=int-conversion')
    env = dict(os.environ, PATH=f"{sdk / 'bin'}{os.pathsep}{os.environ['PATH']}",
               CFLAGS=c_flags, CXXFLAGS='-O0 -std=gnu++11',
               LDFLAGS='-static-libgcc -static-libstdc++', MAKEINFO='true')
    for directory, source, flags, targets in (
        ('gcc-mingw', gcc, [f"--with-build-time-tools={sdk / 'm68k-elf/bin'}",
                            '--enable-languages=c', '--disable-bootstrap', '--disable-shared',
                            '--enable-lto', '--without-headers'], ['all-gcc', 'install-gcc']),
        ('binutils-mingw', sources / 'binutils-2.28', ['--disable-gdb', '--disable-sim',
                                                      '--enable-plugins'], ['all', 'install']),
    ):
        destination = CACHE / directory
        destination.mkdir(exist_ok=True)
        if not (destination / 'Makefile').exists():
            run([source / 'configure', *configure, *flags], cwd=destination, env=env)
        for target in targets:
            run(['make', '-j1', f'CFLAGS={c_flags}', f'CFLAGS_FOR_BUILD={c_flags}', target],
                cwd=destination, env=env)
    # Reuse the exact qualified m68k target headers and libgcc.
    target_support = 'lib/gcc/m68k-elf/7.1.0'
    shutil.copytree(sdk / target_support, WINDOWS_SDK / target_support, dirs_exist_ok=True)
    # The stock Linux compiler relies on glibc's stable qsort for equal
    # optimization keys. Match that ordering in both Win32-hosted passes.
    obj = CACHE / 'm68k-host-sort.o'
    run([CC, '-O2', '-c', sort_source, '-o', obj])
    ldflags = f'{env["LDFLAGS"]} -Wl,--wrap=qsort,--wrap=__imp_qsort {shlex.quote(str(obj))}'
    gcc_build = CACHE / 'gcc-mingw/gcc'
    run(['make', '-j1', '-W', 'libbackend.a', f'LDFLAGS={ldflags}', 'cc1.exe', 'lto1.exe'],
        cwd=gcc_build, env=env)
    for name in ('cc1.exe', 'lto1.exe'):
        shutil.copy2(gcc_build / name, WINDOWS_SDK / install / name)
    stamp.write_text(sort_digest + '\n')
    return WINDOWS_SDK


def build_windows_helpers():
    sdl = CACHE / 'SDL3-3.4.0' / MINGW
    if not (sdl / 'bin/SDL3.dll').is_file():
        unpack_tar(SDL, CACHE)
    restunts = ROOT / 'third_party/restunts-bb11'
    native = CACHE / 'replay'
    run(['cmake', '-S', restunts, '-B', native, '-G', 'Ninja',
         '-DCMAKE_SYSTEM_NAME=Windows', f'-DCMAKE_C_COMPILER={CC}',
         f'-DSDL3_DIR={sdl / "lib/cmake/SDL3"}', '-DRESTUNTS_SYSTEM_SDL=ON',
         '-DRESTUNTS_BUILD_LAUNCHER=OFF', '-DRESTUNTS_BUILD_TESTS=OFF',
         '-DCMAKE_BUILD_TYPE=Debug'])
    targets = ['repldump']
    if (ROOT / 'tools/typed_replay_snapshot.c').is_file():
        targets.append('stunts_adlib_reference')
    run(['cmake', '--build', native, '--target', *targets, '-j1'])
    objects = sorted((native / 'CMakeFiles/repldump.dir').rglob('*.obj'))
    objects = [path for path in objects if path.name != 'repldump.c.obj']
    if not objects:
        raise ValueError('The Windows ReStunts build did not produce its object files')
    run([CC, '-O2', '-flto', '-DRESTUNTS_HEADLESS', '-I' + str(restunts / 'src/restunts/c'),
         '-ffunction-sections', '-fdata-sections', '-fsigned-char', '-Wno-pointer-sign',
         '-Wl,--gc-sections', ROOT / 'tools/intro_studio_trace.c', *objects,
         sdl / 'lib/libSDL3.dll.a', '-lm', '-o', native / 'intro-studio-trace.exe'])
    shutil.copy2(sdl / 'bin/SDL3.dll', native / 'SDL3.dll')

    unpack = ROOT / 'third_party/stunpack'
    run([CC, '-O2', '-I' + str(unpack / 'include'), unpack / 'src/main.c',
         *sorted((unpack / 'src/lib').glob('*.c')), '-o', CACHE / 'stunpack.exe'])

    assembler = ROOT / 'third_party/svpdev/tools/ssp16asm'
    run(['cargo', 'build', '--locked', '--jobs', '1', '--release', '--target',
         'x86_64-pc-windows-gnu', '--manifest-path', assembler / 'Cargo.toml'],
        env=dict(os.environ, CARGO_HOME=str(ROOT / '.cache/cargo'),
                 CARGO_TARGET_DIR=str(CACHE / 'cargo')))


def stage_compiler_dlls(python, project):
    assembler = subprocess.check_output([CC, '-print-prog-name=as'], text=True).strip()
    search = subprocess.check_output([CC, '-print-search-dirs'], text=True)
    libraries = next(line.split('=', 1)[1] for line in search.splitlines()
                     if line.startswith('libraries: ='))
    directories = [Path(assembler).resolve().parent, *map(Path, libraries.split(os.pathsep))]
    available = {}
    for directory in directories:
        for path in directory.glob('*.dll'):
            available.setdefault(path.name.casefold(), path)
    pending = [path for directory in (python, project) for path in directory.rglob('*')
               if path.suffix.lower() in ('.exe', '.dll', '.pyd')]
    added = set()
    while pending:
        path = pending.pop()
        headers = subprocess.check_output([MINGW + '-objdump', '-p', path], text=True)
        for name in re.findall(r'DLL Name:\s*(\S+)', headers):
            key = name.casefold()
            if key in available and key not in added:
                dependency = available[key]
                shutil.copy2(dependency, python / dependency.name)
                added.add(key)
                pending.append(dependency)


def stage_compiler(project):
    sdk = project / WINDOWS_SDK_DEST
    shutil.copytree(WINDOWS_SDK, sdk)
    driver = (sdk / 'bin/m68k-elf-gcc.exe').read_bytes()
    # GCC stores both its configured prefix and source paths. A reused
    # Windows SDK can have been built in a different checkout. Replace its
    # original checkout prefix in the staged SDK, keeping PE offsets and
    # GCC's executable-relative path calculations intact.
    roots = set(re.findall(rb'--prefix=(/[^\s\0]+?)/\.cache/windows-builder/m68k-win64(?=[\s\0])', driver))
    for path in sdk.rglob('*'):
        if not path.is_file():
            continue
        original = path.read_bytes()
        contents = original
        for root in roots:
            neutral = b'/' + b'_' * (len(root) - 1)
            contents = contents.replace(root + b'/', neutral + b'/')
        if contents != original:
            path.write_bytes(contents)


def stage_gui(runtime):
    gui = runtime / 'gui'
    gui.mkdir()
    with tempfile.TemporaryDirectory(dir=runtime.parent) as directory:
        extracted = Path(directory)
        run(['msiextract', '-C', extracted, download(TCLTK)])
        for name in ('_tkinter.pyd', 'tcl86t.dll', 'tk86t.dll', 'zlib1.dll'):
            shutil.copy2(extracted / 'DLLs' / name, gui / name)
        shutil.copytree(extracted / 'Lib/tkinter', gui / 'tkinter')
        for name in ('tcl8.6', 'tk8.6'):
            shutil.copytree(extracted / 'tcl' / name, gui / 'tcl' / name)
    for name in ('rom_builder_gui.py', 'stunts_fat12.py', 'rom_builder_regions.py', 'portrait_codec.py'):
        shutil.copy2(ROOT / 'tools' / name, gui / name)


def stage(runtime, project, linux_sdcc):
    compiler()
    python = runtime / 'windows'
    python.mkdir()
    with ZipFile(download('python-3.12.10-embed-amd64.zip')) as archive:
        archive.extractall(python)
    shutil.copy2(python / 'python.exe', python / 'python3.exe')
    (python / 'python312._pth').unlink()
    for name in WHEELS:
        with ZipFile(download(name)) as archive:
            archive.extractall(python / 'site-packages')
    shutil.copy2(download('node.exe'), python / 'node.exe')
    stage_compiler(project)

    sdcc = project / SDCC
    shutil.copytree(linux_sdcc.parent / 'share/sdcc', sdcc / 'share/sdcc')
    run(['7z', 'x', '-y', f'-o{sdcc}', download('sdcc-4.2.0-x64-setup.exe'),
         'bin/sdcc.exe', 'bin/sdasz80.exe', 'bin/sdldz80.exe', 'bin/sdcpp.exe'])
    files = {
        CACHE / 'stunpack.exe': project / 'third_party/stunpack/src/stunpack.exe',
        CACHE / 'cargo/x86_64-pc-windows-gnu/release/ssp16asm.exe':
            project / '.cache/tooling/ssp16asm/release/ssp16asm.exe',
        CACHE / 'replay/repldump.exe': project / '.cache/tooling/restunts-debug/repldump.exe',
        CACHE / 'replay/intro-studio-trace.exe':
            project / '.cache/tooling/rom-builder/intro-studio-trace.exe',
        CACHE / 'replay/SDL3.dll': python / 'SDL3.dll',
        CACHE / 'replay/nuked-opl2.dll': python / 'nuked-opl2.dll',
        CACHE / 'replay/stunts_adlib_reference.exe': python / 'stunts_adlib_reference.exe',
    }
    for source, destination in files.items():
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    stage_compiler_dlls(python, project)
    stage_gui(runtime)

    (runtime / 'runtime.json').write_text(json.dumps({
        'platform': 'win32', 'python': 'windows/python.exe',
        'music_reference': 'windows/stunts_adlib_reference.exe',
        'repldump': 'project/.cache/tooling/restunts-debug/repldump.exe',
        'm68k_prefix': (Path('project') / WINDOWS_SDK_DEST / 'bin/m68k-elf-').as_posix(),
    }))
    return {path for path in python.glob('*') if path.is_file() and path.name != 'node.exe'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    targets = parser.add_mutually_exclusive_group()
    targets.add_argument('--helpers-only', action='store_true')
    targets.add_argument('--compiler-only', action='store_true')
    args = parser.parse_args()
    apply()
    if not args.helpers_only:
        compiler()
    if not args.compiler_only:
        build_windows_helpers()


if __name__ == '__main__':
    main()
