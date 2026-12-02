#!/usr/bin/env python3
"""Materialize a typed, ROM-backed initial state from the checked host engine.

The target compiler lays out every field. Host pointer values are resolved to
named arrays and never copied as addresses into the ROM.
"""
from pathlib import Path
import json, re, hashlib, argparse

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "generated/simulation"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, default=BUILD / "initial.json")
    parser.add_argument("--output", type=Path, default=BUILD)
    args = parser.parse_args()
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    data = json.loads(args.snapshot.read_text())
    schema = json.loads((BUILD / "schema.json").read_text())
    resources = data["resources"]
    unmapped = set()

    def pointer(address):
        if not address:
            return "0"
        for name, r in resources.items():
            # GDB exports the host element width separately from target width.
            size = r["host_item_bytes"]
            offset = address - r["address"]
            if 0 <= offset < len(r["values"]) * size and offset % size == 0:
                return f"&resource_{name}[{offset//size}]"
        unmapped.add(address)
        return "0"

    def literal(value, s):
        kind = s["kind"]
        if kind == "integer":
            return str(value)
        if kind == "pointer":
            return pointer(value)
        if kind == "array":
            return "{" + ",".join(literal(v, s["item"]) for v in value) + "}"
        return (
            "{"
            + ",".join(
                "." + name + "=" + literal(value[name], field)
                for name, field in s["fields"].items()
            )
            + "}"
        )

    lines = [
        "/* Generated from native initialization, not recorded future states. */",
        '#include "externs.h"',
        '#include "track/track_collision.h"',
        '#include "physics/physics_internal.h"',
        '#include "wheel_transform.h"',
        '#include "residue.h"',
        "extern void *_memcpy(void *,const void *,legacy_u16);",
    ]
    for name, r in resources.items():
        lines.append(
            f'static const {r["type"]} resource_{name}[]='
            + literal(r["values"], {"kind": "array", "item": r["item"]})
            + ";"
        )
    copies = []
    for name, info in schema.items():
        typ = info["type"]
        value = data["values"][name]
        # These two platform-only pointers have no reachable dereference in the
        # silent step. They are deliberately absent from the portable resource map.
        if name in ("gameresptr", "cvxptr"):
            value = 0
        match = re.match(r"([^\[]+)(.*)", typ)
        lines.append("extern " + match[1].strip() + " " + name + match[2] + ";")
        lines.append(
            "static const __typeof__("
            + name
            + ") initial_"
            + name
            + "="
            + literal(value, info["schema"])
            + ";"
        )
        copies.append(f"_memcpy(&{name},&initial_{name},sizeof({name}));")
    if unmapped:
        raise ValueError(f"Unmapped initialization pointers: {sorted(unmapped)}")
    lines.append("void simulation_initialize(void) {" + "".join(copies) + "}")
    (output / "initial.h").write_text("\n".join(lines) + "\n")
    report = {
        "snapshot_sha256": hashlib.sha256(args.snapshot.read_bytes()).hexdigest(),
        "schema_sha256": hashlib.sha256(
            (BUILD / "schema.json").read_bytes()
        ).hexdigest(),
        "globals": len(schema),
        "resources": len(resources),
        "future_state_bytes_in_rom": 0,
        "method": "Host GDB reads typed initialization; target compiler constructs big-endian data and relocates named resources",
    }
    (output / "initialization.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
