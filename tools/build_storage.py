#!/usr/bin/env python3
"""Inventory build output, or retain a verified archive before removing it.

Archive paths are explicit, relative to build/. No age-based deletion or full
purge is performed. Stop writers before archiving; concurrent changes abort
removal. Archives preserve original build-relative paths for later inspection.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tarfile
import tempfile
from datetime import datetime, timezone

from project_paths import ROOT, ACTIVE_OUTPUTS
from build_resources import apply


def statistic_files(build):
    """Measurement summaries, as distinct from compiler/build metadata."""
    markers = ('report', 'results', 'validation', 'summary', 'stats', 'statistics', 'metrics', 'performance')
    if not build.exists():
        return
    for path, info in entries(build):
        if not stat.S_ISREG(info.st_mode):
            continue
        words = path.stem.lower().replace('_', '-').split('-')
        if path.suffix.lower() in ('.csv', '.tsv') or (path.suffix.lower() == '.json' and any(m in words for m in markers)):
            yield path


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def statistic_copy(root, source):
    digest = sha256_file(source)
    relative = source.relative_to(root / 'build')
    return root / 'artifacts' / 'statistics' / relative.parent / relative.name / (digest + source.suffix), digest


def retain_statistics(root=ROOT, *, check=False):
    """Keep every distinct summary version outside build/, without overwrites."""
    root = Path(root).resolve()
    count = 0
    for source in statistic_files(root / 'build'):
        destination, digest = statistic_copy(root, source)
        if destination.exists():
            if sha256_file(destination) != digest:
                raise RuntimeError(f'Retained statistics are damaged: {destination}')
        elif check:
            raise RuntimeError(f'Unretained measurements: {source}; run make retain-build-statistics '
                               'before further builds or cleanup. Final reports belong in docs/ or artifacts/.')
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as output:
                staging = Path(output.name)
                try:
                    with source.open('rb') as stream:
                        shutil.copyfileobj(stream, output)
                    output.flush()
                    os.fsync(output.fileno())
                    if sha256_file(staging) != digest:
                        raise RuntimeError(f'Statistics changed while retaining: {source}')
                    staging.rename(destination)
                finally:
                    staging.unlink(missing_ok=True)
        count += 1
    return dict(statistics=count, retained=True)


def entries(path):
    """Sorted traversal without following symlinks; reject special files."""
    info = path.lstat()
    if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
        raise RuntimeError(f'Unsupported build entry (including symlinks): {path}')
    yield path, info
    if stat.S_ISDIR(info.st_mode):
        for child in sorted(path.iterdir()):
            yield from entries(child)


def inventory(path):
    digest = hashlib.sha256()
    result = dict(files=0, directories=0, bytes=0, allocated_bytes=0)
    for item, info in entries(path):
        relative = item.relative_to(path.parent).as_posix()
        digest.update(json.dumps([relative, info.st_mode, info.st_size,
                                 info.st_mtime_ns, info.st_ctime_ns, info.st_ino]).encode())
        if stat.S_ISREG(info.st_mode):
            result['files'] += 1
            result['bytes'] += info.st_size
            result['allocated_bytes'] += info.st_blocks * 512
        else:
            result['directories'] += 1
    return dict(result, tree_stat_sha256=digest.hexdigest())


def audit(root=ROOT):
    root = Path(root).resolve()
    build = Path(root) / 'build'
    trees = [dict(path=p.relative_to(root).as_posix(), **inventory(p))
             for p in sorted(build.iterdir())] if build.exists() else []
    return dict(trees=trees, **{k: sum(t[k] for t in trees)
                               for k in ('files', 'bytes', 'allocated_bytes')})


def selection(root, relative):
    relative = Path(relative)
    if relative.is_absolute() or not relative.parts or any(p in ('.', '..') for p in relative.parts):
        raise ValueError('Select an explicit path relative to build/, without ..')
    build = Path(root) / 'build'
    if build.is_symlink():
        raise ValueError('build/ cannot be a symlink')
    path = build
    for part in relative.parts:
        path = path / part
        if path.is_symlink():
            raise ValueError(f'Symlink selection is forbidden: {path}')
    return path


def record(digest, member, content_sha):
    digest.update(json.dumps([member.name, member.isdir(), member.size,
                              stat.S_IMODE(member.mode), content_sha], separators=(',', ':')).encode() + b'\n')


class HashReader:
    def __init__(self, stream):
        self.stream = stream
        self.digest = hashlib.sha256()

    def read(self, size=-1):
        data = self.stream.read(size)
        self.digest.update(data)
        return data


def verify_archive(path):
    digest = hashlib.sha256()
    count = 0
    with subprocess.Popen(['zstd', '-q', '-dc', str(path)], stdout=subprocess.PIPE) as process:
        with tarfile.open(fileobj=process.stdout, mode='r|') as archive:
            for member in archive:
                if not (member.isdir() or member.isfile()):
                    raise RuntimeError(f'Unsupported archive entry: {member.name}')
                content_sha = None
                if member.isfile():
                    content = hashlib.sha256()
                    with archive.extractfile(member) as stream:
                        for block in iter(lambda: stream.read(1024 * 1024), b''):
                            content.update(block)
                    content_sha = content.hexdigest()
                record(digest, member, content_sha)
                count += 1
                # TarFile retains every TarInfo even in streaming mode. Large
                # capture runs contain millions of files; never cache them.
                archive.members.clear()
        # Drain the zstd checksum/end of stream even when tar stops at its EOF.
        for _ in iter(lambda: process.stdout.read(1024 * 1024), b''):
            pass
        if process.wait():
            raise RuntimeError('Archive decompression/checksum failed')
    return dict(content_sha256=digest.hexdigest(), entries=count)


def archive_tree(root, relative, *, remove=False):
    root = Path(root).resolve()
    source = selection(root, relative)
    before = inventory(source)
    retained = root / 'artifacts' / 'build-history'
    retained.mkdir(parents=True, exist_ok=True)
    # Unique directories prevent overwriting a previous evidence archive.
    folder = Path(tempfile.mkdtemp(prefix=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-'), dir=retained))
    target = folder / 'output.tar.zst'
    digest = hashlib.sha256()
    count = 0
    with target.with_suffix('.partial').open('xb') as output:
        with subprocess.Popen(['zstd', '-q', '-T1', '-3', '-c'], stdin=subprocess.PIPE, stdout=output) as process:
            with tarfile.open(fileobj=process.stdin, mode='w|') as archive:
                archive.dereference = True
                for path, _ in entries(source):
                    member = archive.gettarinfo(str(path), arcname=path.relative_to(root).as_posix())
                    content_sha = None
                    if member.isfile():
                        with path.open('rb') as stream:
                            reader = HashReader(stream)
                            archive.addfile(member, reader)
                            content_sha = reader.digest.hexdigest()
                    else:
                        archive.addfile(member)
                    record(digest, member, content_sha)
                    count += 1
                    archive.members.clear()
                    archive.inodes.clear()
            process.stdin.close()
            if process.wait():
                raise RuntimeError('Archive compression failed; source preserved')
        output.flush()
        os.fsync(output.fileno())
    target.with_suffix('.partial').rename(target)
    expected = dict(content_sha256=digest.hexdigest(), entries=count)
    if verify_archive(target) != expected:
        raise RuntimeError('Archive verification failed; source preserved')
    if inventory(source) != before:
        raise RuntimeError('Build output changed while archiving; source preserved')
    report = dict(source=source.relative_to(root).as_posix(), **before, **expected,
                  archive=target.relative_to(root).as_posix(), archive_bytes=target.stat().st_size,
                  archive_sha256=sha256_file(target), verified=True, removed=False)
    report_path = folder / 'manifest.json'
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    # Persist the verified record before touching the source tree.
    with report_path.open('rb') as stream:
        os.fsync(stream.fileno())
    if remove:
        if source.is_dir():
            shutil.rmtree(source)
        else:
            source.unlink()
        report['removed'] = True
        report_path.write_text(json.dumps(report, indent=2) + '\n')
    return report


def main():
    apply()
    # Cleanup performs many reads even though it compiles nothing. Yield both
    # CPU and disk bandwidth to interactive work rather than filling the queue.
    os.setpriority(os.PRIO_PROCESS, 0, 19)
    if shutil.which('ionice'):
        subprocess.run(['ionice', '-c', '3', '-p', str(os.getpid())], check=True)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    commands = parser.add_subparsers(dest='operation', required=True)
    commands.add_parser('audit')
    commands.add_parser('retain-statistics', help='retain immutable versions of measurement summaries')
    archive = commands.add_parser('archive')
    archive.add_argument('paths', nargs='+', help='explicit paths relative to build/')
    archive.add_argument('--remove', action='store_true', help='remove each source only after full content verification')
    commands.add_parser('clean', help='retain and remove only active production outputs')
    args = parser.parse_args()
    if args.operation == 'audit':
        print(json.dumps(audit(args.root), indent=2))
    elif args.operation == 'retain-statistics':
        print(json.dumps(retain_statistics(args.root)))
    else:
        paths = ACTIVE_OUTPUTS if args.operation == 'clean' else args.paths
        for relative in paths:
            if args.operation == 'clean' and not selection(args.root, relative).exists():
                continue
            print(json.dumps(archive_tree(args.root, relative,
                                         remove=args.operation == 'clean' or args.remove)), flush=True)


if __name__ == '__main__':
    main()
