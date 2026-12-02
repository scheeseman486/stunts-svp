"""Linux ELF relocation metadata and the interpreter fixup for an unpacked bundle."""
import os
import struct


INTERPRETER = '/' + '_' * 1023
ELF64_HEADER = struct.Struct('<16sHHIQQQIHHHHHH')
ELF64_PROGRAM = struct.Struct('<IIQQQQQQ')


def interpreter_field(path):
    with path.open('rb') as binary:
        header = binary.read(ELF64_HEADER.size)
        if not header.startswith(b'\x7fELF\x02\x01'):
            return None
        _, _, _, _, _, table, _, _, _, stride, count, *_ = ELF64_HEADER.unpack(header)
        for index in range(count):
            binary.seek(table + index * stride)
            kind, _, offset, _, _, size, *_ = ELF64_PROGRAM.unpack(binary.read(ELF64_PROGRAM.size))
            if kind == 3:  # PT_INTERP
                return offset, size
    return None


def relocate(workspace, settings):
    loader = os.fsencode(workspace / settings['interpreter']) + b'\0'
    for name, (offset, size) in settings['relocations'].items():
        if len(loader) > size:
            raise ValueError('Build workspace path is too long for the bundled tools')
        with (workspace / name).open('r+b') as binary:
            binary.seek(offset)
            if binary.read(size).rstrip(b'\0') != INTERPRETER.encode():
                raise ValueError(f'Invalid interpreter field in {name}')
            binary.seek(offset)
            binary.write(loader.ljust(size, b'\0'))
