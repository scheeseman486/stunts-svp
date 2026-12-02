"""Support files and Type 2 packaging for the Linux AppImage."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request

from build_resources import command
from project_paths import CACHE, ROOT


ASSETS = CACHE / 'linux-appimage'
MANIFEST = ROOT / 'tools/linux_appimage_dependencies.json'


def check_host():
    name, version = subprocess.check_output(['getconf', 'GNU_LIBC_VERSION'], text=True).split()
    if name != 'glibc' or tuple(map(int, version.split('.'))) > (2, 39):
        raise ValueError('Package the AppImage on Ubuntu 24.04 or an older glibc baseline. '
                         'Use tools/appimage-build.Dockerfile for the tested environment.')


def dependency(name):
    pin = json.loads(MANIFEST.read_text())[name]
    ASSETS.mkdir(parents=True, exist_ok=True)
    path = ASSETS / name
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=ASSETS, delete=False) as stream:
            staging = Path(stream.name)
            try:
                with urllib.request.urlopen(pin['url']) as response:
                    shutil.copyfileobj(response, stream)
                stream.flush()
                if hashlib.sha256(staging.read_bytes()).hexdigest() != pin['sha256']:
                    raise ValueError(f'SHA-256 mismatch for {name}')
                staging.replace(path)
            finally:
                staging.unlink(missing_ok=True)
    if hashlib.sha256(path.read_bytes()).hexdigest() != pin['sha256']:
        raise ValueError(f'Cached AppImage dependency has the wrong SHA-256: {path}')
    return path


def stage_gui(runtime):
    import tkinter

    gui = runtime / 'gui'
    gui.mkdir()
    (gui / 'fonts.conf').write_text(
        '<?xml version="1.0"?>\n<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n'
        '<fontconfig>\n'
        '  <dir>/usr/share/fonts</dir>\n'
        '  <dir>/usr/local/share/fonts</dir>\n'
        '  <dir prefix="xdg">fonts</dir>\n'
        '  <cachedir prefix="xdg">fontconfig</cachedir>\n'
        '</fontconfig>\n'
    )
    tcl = Path(tkinter.Tcl().eval('info library'))
    tk = tcl.with_name(f'tk{tkinter.TkVersion}')
    for name, source in (('tcl', tcl), ('tk', tk)):
        shutil.copytree(source, gui / 'tcl' / name)
    for name in ('rom_builder_gui.py', 'stunts_fat12.py', 'rom_builder_regions.py', 'portrait_codec.py'):
        shutil.copy2(ROOT / 'tools' / name, gui / name)


def write_appimage(appdir, output):
    from PIL import Image, ImageDraw, ImageFont

    launcher = appdir / 'stunts-svp-rom-builder.desktop'
    launcher.write_text(
        '[Desktop Entry]\nType=Application\nName=Stunts SVP ROM Builder\n'
        'Exec=stunts-svp-rom-builder\nIcon=stunts-svp-rom-builder\n'
        'Categories=Utility;\nTerminal=false\n'
    )
    icon = Image.new('RGBA', (128, 128))
    draw = ImageDraw.Draw(icon)
    draw.rounded_rectangle((6, 6, 121, 121), 24, fill='#121a30')
    draw.rectangle((23, 29, 104, 35), fill='#f65d30')
    draw.text((64, 69), 'SVP', font=ImageFont.load_default(size=31), fill='white', anchor='mm')
    icon.save(appdir / 'stunts-svp-rom-builder.png')

    appimagetool = dependency('appimagetool-x86_64.AppImage')
    runtime = dependency('runtime-x86_64')
    appimagetool.chmod(0o755)
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        image = Path(directory) / output.name
        subprocess.run(command([
            appimagetool, '--runtime-file', runtime, '--no-appstream', '--comp', 'zstd',
            '--mksquashfs-opt=-processors', '--mksquashfs-opt=1', appdir, image,
        ]), env=dict(os.environ, ARCH='x86_64', APPIMAGE_EXTRACT_AND_RUN='1'), check=True)
        image.chmod(0o755)
        image.replace(output)
