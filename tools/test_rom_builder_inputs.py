#!/usr/bin/env python3
"""Exercise content identification and FAT12 validation without private DOS data."""
from pathlib import Path
import struct
import tempfile
import unittest
import zipfile

from rom_builder_inputs import identify, sha256


def floppy(content):
    data = bytearray(360 * 1024)
    data[0] = 0xeb
    data[510:512] = b'\x55\xaa'
    struct.pack_into('<HBHBHHBH', data, 11, 512, 2, 1, 2, 112, 720, 0xfd, 2)
    data[512:517] = b'\xfd\xff\xff\xff\x0f'
    root = 5 * 512
    data[root:root + 11] = b'UNRELATEDXX'
    struct.pack_into('<HI', data, root + 26, 2, len(content))
    start = 12 * 512
    data[start:start + len(content)] = content
    return bytes(data)


class InputsTest(unittest.TestCase):
    def test_input_forms_match_the_same_role_by_hash(self):
        content = b'verified by content'
        manifest = {'roles': {'ORIGINAL.PVS': sha256(content)}, 'alternates': {}}
        with tempfile.TemporaryDirectory() as workspace:
            root = Path(workspace)
            (root / 'unrelated').write_bytes(content)
            image = root / 'floppy-without-extension'
            image.write_bytes(floppy(content))
            archive = root / 'not-named-a-zip'
            with zipfile.ZipFile(archive, 'w') as z:
                z.writestr('../../renamed.image', image.read_bytes())
            for path in (root, image, archive, root / 'unrelated'):
                with self.subTest(path=path):
                    self.assertEqual(identify([path], manifest), {'ORIGINAL.PVS': content})

    def test_same_filename_does_not_identify_a_resource(self):
        manifest = {'roles': {'ORIGINAL.PVS': sha256(b'original')}, 'alternates': {}}
        with tempfile.TemporaryDirectory() as workspace:
            root = Path(workspace)
            (root / 'ORIGINAL.PVS').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'Missing supported Stunts resources by SHA-256'):
                identify([root], manifest)

    def test_selected_disk_finds_sibling_disks_by_content(self):
        resources = {'FIRST': b'first disk resource', 'LAST': b'last disk resource'}
        manifest = {'roles': {role: sha256(data) for role, data in resources.items()},
                    'alternates': {}}
        with tempfile.TemporaryDirectory() as workspace:
            root = Path(workspace)
            selected = root / 'pick-this'
            selected.write_bytes(floppy(resources['LAST']))
            (root / 'another-disk').write_bytes(floppy(resources['FIRST']))
            (root / 'unrelated.ima').write_bytes(b'different data')
            self.assertEqual(identify([selected], manifest), resources)

    def test_hash_verified_alternate_is_normalized(self):
        variant = b'floppy-edition'
        target = b'packaged-edition'
        manifest = {'roles': {'GAME.RES': sha256(target)}, 'alternates': {
            sha256(variant): {'target': sha256(target), 'delta': [b'packaged'.hex(), [6, len(variant)]]}
        }}
        with tempfile.TemporaryDirectory() as workspace:
            path = Path(workspace) / 'other'
            path.write_bytes(variant)
            self.assertEqual(identify([path], manifest), {'GAME.RES': target})
            manifest['alternates'][sha256(variant)]['delta'][0] = b'wrong'.hex()
            with self.assertRaisesRegex(ValueError, 'normalization failed'):
                identify([path], manifest)

    def test_rejects_a_bad_cluster_chain(self):
        data = bytearray(floppy(b'entry'))
        data[515:517] = b'\x02\x00'
        with tempfile.TemporaryDirectory() as workspace:
            path = Path(workspace) / 'floppy.img'
            path.write_bytes(data)
            with self.assertRaisesRegex(ValueError, 'FAT12'):
                identify([path], {'roles': {'RESOURCE': sha256(b'entry')}, 'alternates': {}})


if __name__ == '__main__':
    unittest.main()
