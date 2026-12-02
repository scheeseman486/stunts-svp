#!/usr/bin/env python3
"""Build the typed initialization bridge and a reproducible DEFAULT 68000 ROM."""
from pathlib import Path
import hashlib, json, os, shutil, subprocess
from project_paths import SIMULATION, NATIVE_DEBUG, assert_disposable_build
from build_resources import apply as limit_build

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build/simulation"


def run(args, **kwargs):
    subprocess.run(list(map(str, args)), cwd=ROOT, check=True, **kwargs)


def build_native(*targets):
    source = (ROOT / "third_party/restunts-bb11").resolve()
    run(
        [
            "cmake",
            "-S",
            source,
            "-B",
            NATIVE_DEBUG.resolve(),
            "-G",
            "Ninja",
            "-DRESTUNTS_SYSTEM_SDL=ON",
            "-DRESTUNTS_BUILD_LAUNCHER=OFF",
            "-DRESTUNTS_BUILD_TESTS=OFF",
            "-DCMAKE_BUILD_TYPE=Debug",
        ]
    )
    run(
        [
            "cmake",
            "--build",
            NATIVE_DEBUG.resolve(),
            "--target",
            *targets,
            "-j1",
        ]
    )


def main():
    limit_build()
    assert_disposable_build()
    BUILD.mkdir(parents=True, exist_ok=True)
    SIMULATION.mkdir(parents=True, exist_ok=True)
    if not (ROOT / "work/oracle/run-1/drive/DEFAULT.BIN").is_file():
        run(["python3", "tools/build_oracle.py"])
        run(["python3", "tools/oracle.py"])
        run(["python3", "tools/oracle_initial.py"])
    build_native("repldump")
    run(
        [
            "python3",
            "tools/build_simulation.py",
            "--bootstrap",
            "--int16",
            "--opt",
            "2",
            "--fast-divide",
            "--fast-math",
        ]
    )
    env = dict(
        os.environ,
        STUNTS_ROOT=str(ROOT),
        SDL_VIDEODRIVER="restunts-invalid-driver",
        SDL_AUDIODRIVER="restunts-invalid-driver",
    )
    run(
        [
            "gdb",
            "-nx",
            "--batch",
            "-ex",
            "set debuginfod enabled off",
            "-ex",
            "source tools/simulation_schema_gdb.py",
            BUILD / "simulation.elf",
        ],
        env=env,
    )
    drive = ROOT / "work/simulation/drive"
    drive.mkdir(parents=True, exist_ok=True)
    for path in (ROOT / "work/oracle/run-1/drive").iterdir():
        if path.is_file() and path.suffix.upper() not in (
            ".BIN",
            ".BNI",
            ".LOG",
            ".OWO",
            ".TIM",
        ):
            shutil.copy2(path, drive / path.name)
    env["STUNTS_SNAPSHOT"] = str(SIMULATION / "initial.json")
    (SIMULATION / "initial.json").unlink(missing_ok=True)
    run(
        [
            "gdb",
            "-nx",
            "--batch",
            "-ex",
            "set startup-with-shell off",
            "-ex",
            "set debuginfod enabled off",
            "-ex",
            "break update_gamestate",
            "-ex",
            "run",
            "-ex",
            "source tools/simulation_snapshot_gdb.py",
            "--args",
            ROOT / ".cache/tooling/restunts-debug/repldump",
            "--data-dir",
            drive,
            drive / "DEFAULT.RPL",
            "1",
        ],
        env=env,
    )
    assert (SIMULATION / "initial.json").is_file()
    run(["python3", "tools/prepare_simulation.py"])
    run(
        [
            "python3",
            "tools/build_simulation.py",
            "--int16",
            "--opt",
            "2",
            "--fast-divide",
            "--fast-math",
        ]
    )
    print(
        "DEFAULT 68000 simulation initialized. Run tools/simulation_test.py to compare the corpus."
    )


if __name__ == "__main__":
    main()
