#!/usr/bin/env python3
"""Give 68000-native records two-byte alignment in a generated source overlay.

The pinned files remain read-only. Five push-pack pragmas change from 1 to 2;
field offsets and record sizes must be qualified before using the overlay.
Collision construction has one conditional, independently qualified fast call.
Unlike relaxed instruction alignment, this gives every stack/local record its
real alignment requirement while retaining strict 68000 memory accesses.
"""
from pathlib import Path
from build_lock import exclusive_lock
import hashlib, json, sys
import build_simulation as baseline
from opponent_timestep import FILES as TIMESTEP_FILES, overlay as timestep_overlay
from rom_track_tables import FILES as ROM_TRACK_FILES, overlay as rom_track_overlay

ROOT = Path(__file__).resolve().parents[1]
HEADERS = [
    "math/math.h",
    "gamestate.h",
    "externs.h",
    "track/track_types.h",
    "replay/replay.h",
]


def main():
    original = baseline.CORE
    mirror = ROOT / "generated/aligned-source"
    core = mirror / "src/restunts/c"
    core.mkdir(parents=True, exist_ok=True)
    selected_core = core
    with exclusive_lock(mirror / "prepare.lock"):
        for source in original.rglob("*"):
            if not source.is_file() or source.suffix not in (".c", ".h", ".inc"):
                continue
            relative = source.relative_to(original)
            path = core / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            data = source.read_bytes()
            if relative.as_posix() in HEADERS:
                assert data.count(b"#pragma pack(push, 1)") == 1, relative
                data = data.replace(b"#pragma pack(push, 1)", b"#pragma pack(push, 2)")
            if relative.as_posix() in TIMESTEP_FILES:
                data = timestep_overlay(relative.as_posix(), data.decode().replace('\r\n', '\n')).encode()
            if relative.as_posix() == 'physics/physics_collision.c':
                from collision_corner_overlay import overlay
                data = overlay(data.decode().replace('\r\n', '\n')).encode()
            if relative.as_posix() == 'statecrs.c' and "--half-rate-particles" in sys.argv:
                from particle_motion_overlay import overlay
                data = overlay(data.decode().replace('\r\n', '\n')).encode()
            if relative.as_posix() in ROM_TRACK_FILES and "--rom-track-tables" in sys.argv:
                data = rom_track_overlay(relative.as_posix(), data.decode().replace('\r\n', '\n')).encode()
            from shared_physics_overlay import FILES as SHARED_FILES, overlay as shared_overlay
            if relative.as_posix() in SHARED_FILES:
                data = shared_overlay(relative.as_posix(), data.decode().replace('\r\n', '\n')).encode()
            from completion_service_overlay import FILES as COMPLETION_FILES, overlay as completion_overlay
            if relative.as_posix() in COMPLETION_FILES:
                data = completion_overlay(relative.as_posix(), data.decode().replace('\r\n', '\n')).encode()
            if not path.exists() or path.read_bytes() != data:
                path.write_bytes(data)
        from shared_physics_overlay import prepare as prepare_shared
        prepare_shared(core)
        cmake = mirror / "CMakeLists.txt"
        data = (original.parents[2] / "CMakeLists.txt").read_bytes()
        if not cmake.exists() or cmake.read_bytes() != data:
            cmake.write_bytes(data)
        if "--cpu-work" in sys.argv:
            # Keep the canonical recovered overlay available to historical
            # source/ROM guards. Selected CPU changes have their own complete,
            # regenerable source tree and remain inspectable after compilation.
            from cpu_work import PHYSICS_FILES, physics
            vector_settings = {}
            query_settings = {}
            physics_fallback_settings = {}
            if "--physics-fallback-settings" in sys.argv:
                from physics_fallback import physics as physics_fallback
                physics_fallback_settings=json.loads(Path(sys.argv[sys.argv.index("--physics-fallback-settings")+1]).read_text())
                assert physics_fallback_settings['format']=='stunts-physics-fallback-v1'
            if "--query-scene-settings" in sys.argv:
                from query_scene import physics as query_physics
                query_settings=json.loads(Path(sys.argv[sys.argv.index("--query-scene-settings")+1]).read_text())
                assert query_settings['format']=='stunts-query-scene-v1'
            if "--vector-contact-settings" in sys.argv:
                from vector_contact import PHYSICS_FILES as VECTOR_FILES, physics as vector_physics
                vector_settings=json.loads(Path(sys.argv[sys.argv.index("--vector-contact-settings")+1]).read_text())
                assert vector_settings['format']=='stunts-vector-contact-v1'
            cpu_mirror = ROOT / "generated/cpu-work-source"
            selected_core = cpu_mirror / "src/restunts/c"
            for source in core.rglob("*"):
                if not source.is_file() or source.suffix not in (".c", ".h", ".inc"):
                    continue
                relative = source.relative_to(core)
                data = source.read_bytes()
                if relative.as_posix() in PHYSICS_FILES:
                    data = physics(relative.as_posix(), data.decode().replace("\r\n", "\n")).encode()
                if vector_settings and relative.as_posix() in VECTOR_FILES:
                    data = vector_physics(relative.as_posix(),data.decode().replace("\r\n","\n"),vector_settings).encode()
                if query_settings and relative.as_posix()=='track/trackobj.c':
                    data=query_physics(relative.as_posix(),data.decode(),query_settings).encode()
                if physics_fallback_settings and relative.as_posix()=='math/math.c':
                    data=physics_fallback(relative.as_posix(),data.decode(),physics_fallback_settings).encode()
                target = selected_core / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.exists() or target.read_bytes() != data:
                    target.write_bytes(data)
            (cpu_mirror / "CMakeLists.txt").write_bytes(cmake.read_bytes())
    baseline.CORE = selected_core
    baseline.STRICT_ALIGNMENT = True
    baseline.main()
    output = (
        Path(sys.argv[sys.argv.index("--output") + 1])
        if "--output" in sys.argv
        else baseline.BUILD
    )
    report = json.loads((output / "build.json").read_text())
    report["native_record_alignment"] = 2
    report["strict_alignment_flag"] = True
    report["modified_headers"] = {
        name: hashlib.sha256((core / name).read_bytes()).hexdigest() for name in HEADERS
    }
    (output / "build.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
