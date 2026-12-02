"""Bound the background change to a shorter, byte-exact name-table patch."""
import hashlib
import re
from project_paths import ROOT, ARTIFACTS

HEADER = 'src/engine/background.h'
BASELINE = ARTIFACTS / 'baselines/background-row-trim'
MANIFEST_SHA256 = '02787c1ca0ae440d971e7a60bf7c6eaced27eb15e6259968607a973d65f4615a'


def reference_header(text):
    pattern = (r'/\* BACKGROUND_ROWS_BEGIN \*/\n.*?\n'
               r'#else /\* BACKGROUND_ROWS_REFERENCE \*/\n(.*?)\n'
               r'#endif /\* BACKGROUND_ROWS_REFERENCE \*/\n/\* BACKGROUND_ROWS_END \*/\n')
    return re.sub(pattern, lambda m: m[1] + '\n', text, flags=re.S)


def source_proof():
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    assert sha(BASELINE / 'manifest.json') == MANIFEST_SHA256
    current = (ROOT / HEADER).read_text()
    assert reference_header(current) == (BASELINE / HEADER).read_text()
    block = current.split('/* BACKGROUND_ROWS_BEGIN */\n', 1)[1].split('#else', 1)[0]
    assert re.findall(r'^#define (BACKGROUND_PATCH_\w+) (\d+)$', block, re.M) == [
        ('BACKGROUND_PATCH_FIRST_ROW', '40'), ('BACKGROUND_PATCH_WORDS', '320')]
    # Only comments and these two constants may be added to the active branch.
    body = re.sub(r'/\*.*?\*/', '', block, flags=re.S)
    body = re.sub(r'^#(?:ifndef BACKGROUND_PATCH_REFERENCE|define BACKGROUND_PATCH_\w+ \d+)\n', '', body, flags=re.M)
    assert not body.strip(), 'Unexpected runtime logic in the row-trim block'
    return dict(passed=True, reference_header_sha256=sha(BASELINE / HEADER),
                current_header_sha256=sha(ROOT / HEADER), first_row=40, words=320)


def compact_patch_identity(original, compact):
    """Every compact patch equals its original tail; omitted rows never change."""
    assert len(original) == 52 * 1792 and len(compact) == 52 * 640
    prefix = original[:1152]
    for index in range(52):
        full = original[index * 1792:(index + 1) * 1792]
        tail = compact[index * 640:(index + 1) * 640]
        assert full == prefix + tail, ('Background patch values changed', index)
    return True


def validate_linked_patches(elf_path, *, reference=False, menu=False):
    """Reject stale catalogs before a cartridge with mismatched strides is written."""
    from scene_asset_identity import elf
    _, _, _, symbols = elf(elf_path)
    patches = [s for s in symbols if s['type'] == 1 and s['size'] and
               (s['name'].startswith('menu_patches_') if menu else s['name'] == 'background_patches')]
    expected = 52 * (1792 if reference else 640)
    assert len(patches) == (5 if menu else 1), 'Missing background patch tables'
    for s in patches:
        assert s['size'] == expected, (
            'Background patch format mismatch: regenerate the catalog or select --background-row-reference',
            s['name'], s['size'], expected)
    return dict(tables=len(patches), bytes_per_table=expected)


def proof():
    import json
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    path = ROOT / 'docs/implementation/background-row-assets-validation.json'
    report = json.loads(path.read_text())
    assert report['passed'] and report['transitions'] == 13520 and report['bytes_saved'] == 299520
    assert report['source_proof'] == source_proof()
    assert report['reference_rom_sha256'] == '9ba98734a54b1f04fdbf49b9b1c0e699de93cbb9d3917056b15a9742cb3a5303'
    assert [c['theme'] for c in report['cases']] == ['DESERT','TROPICAL','ALPINE','CITY','COUNTRY']
    for c in report['cases']:
        assert c['transitions'] == 2704 and c['source_pixels'] == 131072
        assert c['pattern_pixels'] == 2293760 and c['window_names'] == 16640
        assert c['dma']['compact']['payload_bytes'] == 33280
        assert c['dma']['compact']['split_patches'] == 0
    assert len(report['negative_controls_rejected']) == 2
    for name, digest in report['source_sha256'].items():
        assert sha(ROOT/name) == digest, name
    return dict(asset_report_sha256=sha(path), **source_proof())
