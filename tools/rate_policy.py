"""Current Genesis builds and replay controls use one simulation cadence."""
import hashlib
import json
from project_paths import ROOT, ARTIFACTS

PHYSICS_HZ = 20
OPPONENT_HZ = 10
BASELINE = ARTIFACTS / 'baselines/twenty-hz'
BASELINE_SHA256 = '3acfd8928d4daacb69bae70c3f41a679813790f4292708a6259f8557bce2444c'

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def require_current(metadata):
    if metadata.get('simulation_rate') != PHYSICS_HZ:
        raise ValueError('Only the current 20 Hz Genesis build is supported')

def baseline_manifest():
    path = BASELINE/'manifest.json'
    assert sha(path) == BASELINE_SHA256, 'The qualified baseline changed'
    manifest = json.loads(path.read_text())
    for name, digest in manifest.items():
        assert sha(BASELINE/name) == digest, name
    return manifest
