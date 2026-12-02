"""Directory contract: build is disposable; reusable inputs and tools live outside it."""
from pathlib import Path
import hashlib
import os
import stat

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / 'build'
GAME_ROM = Path('build/menu/game/h40/stunts-svp-h40-menus.bin')
RELEASE_INPUTS = Path('release-inputs')
RELEASE_REFERENCE = RELEASE_INPUTS / 'patches/production.json'
COCKPIT_RUNTIME_FILES = (
    'tools/cockpit_build_data.py', 'tools/cockpit_instruments.py',
    'tools/cockpit-runtime/load.cjs', 'tools/cockpit-runtime/model.js',
    'tools/cockpit-runtime/wheel.js',
)
GENERATED = ROOT / 'generated'
CACHE = ROOT / '.cache'
TOOLING = CACHE / 'tooling'
ARTIFACTS = ROOT / 'artifacts'
SIMULATION = GENERATED / 'simulation'
PRESETS = GENERATED / 'simulation-presets'
CATALOG = GENERATED / 'menu/catalog'
TRACK = GENERATED / 'track'
BACKGROUND = GENERATED / 'background-assets'
VALIDATION = GENERATED / 'validation'
SSP_ASSEMBLER = TOOLING / 'ssp16asm/release' / ('ssp16asm.exe' if os.name == 'nt' else 'ssp16asm')
ARES = TOOLING / 'ares'
NATIVE_DEBUG = TOOLING / 'restunts-debug'
ACTIVE_OUTPUTS = ('menu/game', 'track', 'menu/observers')
# Bound loose output, including experiments. Retain large completed runs outside
# build/ instead of raising these limits to accommodate accumulated history.
MAX_BUILD_BYTES = 8 * 1024 ** 3
MAX_BUILD_FILES = 100_000
PERSISTENT_COMPONENTS = frozenset({
    'node_modules', '.git', '.venv', '.cache', 'cargo-home', 'ccache', 'downloads',
    'saves', 'statistics', 'evidence', 'delivery', 'build-history',
})
PERSISTENT_SUFFIXES = frozenset({'.sav', '.srm', '.xcf', '.psd', '.blend'})

# These names describe forbidden *persistent prerequisites*, not ordinary
# per-target objects, generated translation units or compiled renderer ROMs.
PERSISTENT_NAMES = (
    'ssp16asm', 'ares', 'restunts-debug', 'restunts-native', 'cargo-home',
    'ccache', 'downloads', 'aligned-source', 'aligned-toolchain',
    'native-toolchain', 'relaxed-toolchain', 'simulation-presets',
    'menu/catalog', 'background-assets', 'delivery', 'evidence', 'play',
    'banked-opt/baseline', 'scenery-lod/baseline',
)
PERSISTENT_FILES = (
    *('simulation/' + n for n in ('schema.json', 'initial.h', 'initial.json', 'initialization.json')),
    *('track/' + n for n in ('models.h', 'models.json', 'track.h', 'track.json', 'wheel_rig.h', 'wheel_rig.json')),
    *('live/' + n for n in ('state-layout.bin', 'expected-palette.bin')),
)

def assert_disposable_build(root=ROOT):
    """Reject stale prerequisites/compatibility symlinks in the output tree."""
    root = Path(root)
    bad = [str(root / 'build' / name) for name in (*PERSISTENT_NAMES, *PERSISTENT_FILES)
           if (root / 'build' / name).exists() or (root / 'build' / name).is_symlink()]
    if bad:
        raise RuntimeError('Persistent prerequisites are forbidden in build/:\n' + '\n'.join(bad))
    return assert_build_storage(root)


def assert_build_storage(root=ROOT, *, max_bytes=MAX_BUILD_BYTES, max_files=MAX_BUILD_FILES):
    """Bound all loose output and reject persistent data/links at any depth.

    Stop at the limit so an accidentally huge tree does not make every build
    gate traverse millions of stale files. Audit/archival tools remain usable
    when this gate fails.
    """
    build = Path(root) / 'build'
    total = files = 0
    def visit(directory):
        nonlocal total, files
        with os.scandir(directory) as children:
            for child in children:
                path = Path(child.path)
                info = child.stat(follow_symlinks=False)
                if stat.S_ISLNK(info.st_mode):
                    raise RuntimeError(f'Symlinks are forbidden in build/: {path}')
                if child.name in PERSISTENT_COMPONENTS or path.suffix.lower() in PERSISTENT_SUFFIXES:
                    raise RuntimeError(f'Persistent data is forbidden in build/: {path}')
                if stat.S_ISDIR(info.st_mode):
                    visit(path)
                elif stat.S_ISREG(info.st_mode):
                    total += info.st_size
                    files += 1
                    if total > max_bytes or files > max_files:
                        raise RuntimeError(
                            f'Build storage limit exceeded at {path}: {files:,} files, {total:,} bytes; '
                            f'limits {max_files:,} files / {max_bytes:,} bytes. '
                            'Run make build-audit; retain completed runs with '
                            'python3 tools/build_storage.py archive PATH --remove. '
                            'Do not delete statistics or historical builds without retaining them.')
                else:
                    raise RuntimeError(f'Special files are forbidden in build/: {path}')
    if build.is_symlink():
        raise RuntimeError('build/ cannot be a symlink')
    if build.exists():
        visit(build)
    return dict(files=files, bytes=total)

def source_tree_sha256(root=ROOT):
    """Bind clean-build qualification to all executable project sources/policy."""
    root = Path(root)
    files = [root / 'Makefile']
    policy = root / 'AGENTS.md'
    if policy.is_file():
        files.append(policy)
    files += [p for folder in ('src', 'tools', '.github/workflows', RELEASE_INPUTS) for p in (root / folder).rglob('*')
              if p.is_file() and '__pycache__' not in p.parts and p.suffix not in ('.pyc', '.pyo')]
    digest = hashlib.sha256()
    for p in sorted(files):
        digest.update(str(p.relative_to(root)).encode() + b'\0' + hashlib.sha256(p.read_bytes()).digest())
    return digest.hexdigest()
