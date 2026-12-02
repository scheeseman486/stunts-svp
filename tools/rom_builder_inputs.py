"""Identify and stage DOS resources by SHA-256, independently of input paths."""
import hashlib
import json
from pathlib import PurePosixPath
import shutil
import stat
import zipfile

import stunts_fat12


MAX_RESOURCE_SIZE = 4 * 1024 * 1024


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def payloads(data):
    if stunts_fat12.is_floppy(data):
        yield from stunts_fat12.files(data)
    else:
        yield data


def archive_members(source):
    with zipfile.ZipFile(source) as archive:
        for entry in archive.infolist():
            if not entry.is_dir() and entry.file_size <= MAX_RESOURCE_SIZE:
                yield from payloads(archive.read(entry))


def sibling_disk_members(source):
    for path in sorted(source.parent.iterdir()):
        if path == source:
            continue
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_RESOURCE_SIZE:
            continue
        with path.open('rb') as stream:
            header = stream.read(512)
            if not stunts_fat12.is_floppy(header):
                continue
            try:
                contents = list(stunts_fat12.files(header + stream.read()))
            except ValueError:
                # The boot-sector signature is also present in non-floppy disk images.
                continue
        yield from contents


def members(source):
    """Yield candidate contents without extracting user-controlled paths."""
    if source.is_dir():
        for path in sorted(source.rglob('*')):
            info = path.lstat()
            if stat.S_ISREG(info.st_mode):
                if zipfile.is_zipfile(path):
                    yield from archive_members(path)
                elif info.st_size <= MAX_RESOURCE_SIZE:
                    yield from payloads(path.read_bytes())
    elif zipfile.is_zipfile(source):
        yield from archive_members(source)
    elif source.stat().st_size <= MAX_RESOURCE_SIZE:
        data = source.read_bytes()
        yield from payloads(data)
        if stunts_fat12.is_floppy(data):
            yield from sibling_disk_members(source)


def apply_delta(base, changes):
    output = bytearray()
    for change in changes:
        if isinstance(change, str):
            output.extend(bytes.fromhex(change))
        else:
            start, end = change
            output.extend(base[start:end])
    return bytes(output)


def identify(sources, manifest):
    """Return verified content, keyed by the production pipeline's logical roles."""
    roles, alternates = manifest['roles'], manifest['alternates']
    targets = set(roles.values())
    found = {}
    for source in sources:
        for data in members(source):
            digest = sha256(data)
            if digest in alternates:
                alternate = alternates[digest]
                data = apply_delta(data, alternate['delta'])
                digest = sha256(data)
                if digest != alternate['target']:
                    raise ValueError('Stunts source normalization failed its SHA-256 check')
            if digest in targets:
                found[digest] = data
                targets.remove(digest)
                if not targets:
                    return {role: found[digest] for role, digest in roles.items()}
    missing = [f'{role} ({digest})' for role, digest in roles.items() if digest in targets]
    raise ValueError('Missing supported Stunts resources by SHA-256:\n  ' + '\n  '.join(missing))


def stage_dos(root, resources):
    """Adapt verified resources to the legacy tools' private archive and drive paths."""
    directory = root / 'DOS/STUNTS11'
    directory.mkdir(parents=True)
    with zipfile.ZipFile(directory.with_suffix('.zip'), 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(resources.items()):
            (directory / name).write_bytes(data)
            archive.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    # Recovered native tools expect a drive directory containing the verified files.
    drive = root / 'work/game-presets/drive'
    drive.mkdir(parents=True)
    for name in resources:
        shutil.copyfile(directory / name, drive / name)


def read_manifest(path):
    manifest = json.loads(path.read_text())
    roles = manifest['roles']
    if not roles or any(not name or PurePosixPath(name).name != name or
                        name in ('.', '..') or len(digest) != 64
                        for name, digest in roles.items()):
        raise ValueError('Invalid Stunts resource identity manifest')
    return manifest
