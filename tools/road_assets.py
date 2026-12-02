"""Private, explicitly experimental 50% stipple assets; never alter shared data.

Stunts paints 22/23/24/34 are masked, destination-preserving paints. The DOS
0x77dd/0xdd77 masks have 75% coverage. Our existing VR-style checker supports
50% coverage without a new shader or any extra draw command. This experiment
measures that approximation on authored road surfaces only, not all asphalt.
"""

from pathlib import Path
import copy
import json
from convert_models import model_declarations

ROOT = Path(__file__).resolve().parents[1]


def prepare(directory):
    text = (ROOT / "generated/track/models.h").read_text()
    models = json.loads((ROOT / "generated/track/models.json").read_text())["models"]
    report = []
    for name, model in models.items():
        # Elevated road undersides: ordinary road paint 19 stays opaque.
        if model.get("resource") not in {"elrd", "zelr", "elsp", "zesp"}:
            continue
        changed = copy.deepcopy(model)
        faces = []
        for i, face in enumerate(changed["faces"]):
            if face["material"] not in {22, 23, 24, 34}:
                continue
            assert 0 < face["color"] < 16, "Experiment requires a solid source paint"
            face["color"] <<= 4  # Zero nibble preserves the painter's destination.
            face["flags"] |= 4
            faces.append(i)
        if faces:
            old = "\n".join(model_declarations(name, model))
            new = "\n".join(model_declarations(name, changed))
            assert text.count(old) == 1
            text = text.replace(old, new, 1)
            report.append(dict(model=name, resource=model["resource"], faces=faces))
    assert len(report) == 4
    directory.mkdir(parents=True, exist_ok=True)
    header = directory / "road-models.h"
    header.write_text(text)
    (directory / "road-stipple.json").write_text(
        json.dumps(
            dict(
                coverage=0.5,
                original_coverage=0.75,
                models=report,
                scope=__doc__,
                extra_primitives=0,
                extra_shader_instructions=0,
            ),
            indent=2,
        )
        + "\n"
    )
    return header.resolve()
