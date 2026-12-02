"""Unpack the shared ZIP payload and publish a verified build."""
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile
import zipfile


ROM = Path('build/menu/game/h40/stunts-svp-h40-menus.bin')


def unpack(payload, workspace, component=None):
    with zipfile.ZipFile(payload) as archive:
        for entry in archive.infolist():
            path = PurePosixPath(entry.filename)
            if (path.is_absolute() or '..' in path.parts or
                    '\\' in entry.filename or ':' in entry.filename or not path.parts):
                raise ValueError(f'Invalid payload path {entry.filename!r}')
            if component is not None and path.parts[0] != component:
                continue
            target = workspace.joinpath(*path.parts)
            if entry.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('xb') as output, archive.open(entry) as source:
                shutil.copyfileobj(source, output)
            if os.name != 'nt':
                target.chmod(entry.external_attr >> 16 & 0o777)


def publish(rom, output):
    # Copy to the destination volume, then atomically install without replacing a file.
    with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            with rom.open('rb') as source:
                shutil.copyfileobj(source, stream)
            stream.close()
            if os.name == 'nt':
                temporary.rename(output)
            else:
                temporary.chmod(0o644)
                os.link(temporary, output)
        finally:
            temporary.unlink(missing_ok=True)


def main(workspace, payload, source, output, region):
    source = source.resolve(strict=True)
    output = output.absolute()
    if output.exists() or output.is_symlink():
        raise ValueError(f'Output path already exists: {output}')
    if not output.parent.is_dir():
        raise ValueError(f'Output directory does not exist: {output.parent}')
    unpack(payload, workspace)
    settings = json.loads((workspace / 'runtime.json').read_text())
    if settings['platform'] == 'linux':
        from rom_builder_linux import relocate
        relocate(workspace, settings)
    project = workspace / 'project'
    env = os.environ.copy()
    if 'python_packages' in settings:
        env['PYTHONPATH'] = str(workspace / settings['python_packages'])
    env['STUNTS_TYPED_REPLDUMP'] = str(workspace / settings['repldump'])
    env['STUNTS_MUSIC_REFERENCE'] = str(workspace / settings['music_reference'])
    if 'm68k_prefix' in settings:
        env['M68K_PREFIX'] = str(workspace / settings['m68k_prefix'])
    subprocess.run([workspace / settings['python'], project / 'tools/rom_builder.py',
                    source, '--repldump', workspace / settings['repldump'], '--region', region],
                   cwd=project, env=env, check=True)
    publish(project / ROM, output)
    print(f'ROM written to {output}')


def launch_gui(workspace, payload):
    from contextlib import nullcontext

    try:
        unpack(payload, workspace, component='gui')
        gui = workspace / 'gui'
        windows = os.name == 'nt'
        if not windows:
            os.environ['FONTCONFIG_FILE'] = str(gui / 'fonts.conf')
            os.environ['XDG_CACHE_HOME'] = str(workspace / 'cache')
        os.environ['TCL_LIBRARY'] = str(gui / ('tcl/tcl8.6' if windows else 'tcl/tcl'))
        os.environ['TK_LIBRARY'] = str(gui / ('tcl/tk8.6' if windows else 'tcl/tk'))
        sys.path.insert(0, str(gui))
        with os.add_dll_directory(gui) if windows else nullcontext():
            from rom_builder_gui import main as gui_main
            gui_main(['--builder', str(payload)])
    except Exception as error:
        if os.name == 'nt':
            from ctypes import windll
            windll.user32.MessageBoxW(None, str(error), 'Stunts SVP ROM Builder', 0x10)
        else:
            print(f'Could not open the Stunts SVP ROM Builder: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[3] == '--gui':
        raise SystemExit(launch_gui(*map(Path, sys.argv[1:3])))
    try:
        main(*map(Path, sys.argv[1:5]), sys.argv[5])
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error)) from None
