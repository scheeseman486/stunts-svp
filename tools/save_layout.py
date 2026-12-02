"""SRAM offsets shared by the production save test fixtures."""
import re

from project_paths import ROOT

_header = (ROOT/'src/save_store.h').read_text()


def _number(name):
    return int(re.search(rf'^#define {name} (\d+)u?$', _header, re.M)[1])


TRACK_HEADER = _number('SAVE_TRACK_HEADER')
TRACK_BYTES = _number('SAVE_TRACK_BYTES')
TRACK_RECORD_BYTES = TRACK_HEADER + TRACK_BYTES
TRACK_RECORD_COUNT = _number('SAVE_RECORDS')
LEGACY_TRACK_RECORD_BYTES = _number('SAVE_LEGACY_RECORD_BYTES')
REPLAY_START = TRACK_RECORD_COUNT * TRACK_RECORD_BYTES
REPLAY_INPUT_START = REPLAY_START + _number('SAVE_REPLAY_HEADER')
REPLAY_TICKS = _number('SAVE_REPLAY_TICKS')
SCORES_START = REPLAY_INPUT_START + REPLAY_TICKS
REPLAY_STATE_HEADER_END = _number('SAVE_REPLAY_STATE_HEADER_END')
LAYOUT_TAG_OFFSET = _number('SAVE_LAYOUT_TAG_OFFSET')
LAYOUT_TAG = re.search(r'^#define SAVE_LAYOUT_TAG "([^"]+)"$', _header, re.M)[1].encode('ascii')


def mark_compact(backing):
    start = 2 * LAYOUT_TAG_OFFSET + 1
    backing[start:start + 2 * len(LAYOUT_TAG):2] = LAYOUT_TAG
