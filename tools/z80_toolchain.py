"""Drive the pinned SDCC Z80 tools directly with argv and linker command files."""
import os
from pathlib import Path
import subprocess

from build_resources import command
from project_paths import ROOT
from setup_sdcc import prepare


SDCC_FLAGS = ('-mz80', '--std-c11', '--opt-code-speed', '--no-std-crt0')
# Match the preprocessor definitions emitted by the pinned SDCC 4.2.0 driver.
SDCC_DEFINES = (
    '__SDCC_STACK_AUTO', '__SDCC_CHAR_UNSIGNED', '__SDCC_OPTIMIZE_SPEED',
    '__SDCC_INT_LONG_REENT', '__SDCC_FLOAT_REENT', '__SDCCCALL=1',
    '__SDCC=4_2_0', '__SDCC_VERSION_MAJOR=4', '__SDCC_VERSION_MINOR=2',
    '__SDCC_VERSION_PATCH=0', '__SDCC_REVISION=13081', '__SDCC_z80',
    '__STDC_NO_COMPLEX__=1', '__STDC_NO_THREADS__=1', '__STDC_NO_ATOMICS__=1',
    '__STDC_NO_VLA__=1', '__STDC_ISO_10646__=201409L',
    '__STDC_UTF_16__=1', '__STDC_UTF_32__=1',
)


class Z80Toolchain:
    def __init__(self):
        self.bin = prepare().resolve()
        self.support = self.bin.parent / 'share/sdcc'
        self.version = subprocess.check_output([self.bin / 'sdcc', '--version'], text=True)
        if '4.2.0 #13081' not in self.version:
            raise ValueError(f'Expected pinned SDCC 4.2.0 #13081. Found {self.version.strip()}')

    def run(self, tool, args, *, cwd=ROOT, **kwargs):
        return subprocess.run(command([self.bin / tool, *args]), cwd=cwd, check=True, **kwargs)

    def assemble(self, source, output, flags='-plosgff'):
        self.run('sdasz80', [flags, output, source])

    def compile(self, source, output, *, includes=(), defines=()):
        source, output = source.resolve(), output.resolve()
        include = self.support / 'include'
        flags = ['-nostdinc', '-Wall', '-std=c11', *[f'-I{p.resolve()}' for p in includes],
                 '-obj-ext=.rel', *[f'-D{d}' for d in (*SDCC_DEFINES, *defines)],
                 '-isystem', include / 'z80', '-isystem', include]
        with subprocess.Popen(command([self.bin / 'sdcpp', *flags, source]), cwd=ROOT,
                              stdout=subprocess.PIPE) as preprocessor:
            assembly = output.with_suffix('.asm')
            self.run('sdcc', [*SDCC_FLAGS, '--c1mode', '-o', assembly.name],
                     cwd=output.parent, stdin=preprocessor.stdout)
            if preprocessor.wait():
                raise subprocess.CalledProcessError(preprocessor.returncode, preprocessor.args)
        self.assemble(assembly, output, flags='-plosgffw')

    def link(self, output, objects, *, data, home=None, initializer=None):
        output = output.resolve()
        commands = ['-mjwx', f'-i {output.name}', '-b _CODE = 0x0040', f'-b _DATA = {data:#06x}']
        if home is not None:
            commands.extend([f'-b_HOME={home:#x}', f'-b_INITIALIZER={initializer:#x}'])
        library = os.path.relpath(self.support / 'lib/z80', output.parent)
        commands.extend([f'-k {Path(library).as_posix()}', '-l z80'])
        commands.extend(os.path.relpath(obj.resolve(), output.parent) for obj in objects)
        commands.extend(['', '-e'])
        script = output.with_suffix('.lk')
        script.write_text('\n'.join(commands) + '\n')
        self.run('sdldz80', ['-nf', script.name], cwd=output.parent)
