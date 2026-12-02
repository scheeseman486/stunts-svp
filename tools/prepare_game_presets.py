#!/usr/bin/env python3
"""Qualify a 20 Hz DEFAULT-track preset using fresh DOS-original execution."""
from pathlib import Path
import argparse
import hashlib, json, os, shutil, struct, subprocess, zipfile
from oracle import generated, run_dos, replay_info

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work/game-presets"
BUILD = ROOT / "generated/simulation-presets/D20"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-sha256", help="verify against a previously qualified DOS trace hash")
    args = parser.parse_args()
    drive = WORK / "drive"
    drive.mkdir(parents=True, exist_ok=True)
    BUILD.mkdir(parents=True, exist_ok=True)
    for path in (ROOT / "work/oracle/run-1/drive").iterdir():
        if path.is_file() and path.suffix.upper() not in (
            ".BIN",
            ".BNI",
            ".LOG",
            ".OWO",
            ".TIM",
            ".RPL",
            ".BAT",
        ):
            shutil.copy2(path, drive / path.name)
    with zipfile.ZipFile(ROOT / "DOS/STUNTS11.zip") as archive:
        base = archive.read("DEFAULT.RPL")
    controls = [value for value in base[1828:] for _ in range(2)]
    replay = generated(base, controls)
    assert replay_info(replay)["rate"] == 20 and len(controls) == 1916
    (drive / "D20.RPL").write_bytes(replay)
    if args.original_sha256 is None:
        (drive / "RUN.BAT").write_bytes(
            b"@echo off\r\nREPLDUMO D20.RPL 1 > D20.LOG\r\nif errorlevel 1 goto failed\r\necho PASS > STATUS.TXT\r\ngoto done\r\n:failed\r\necho FAIL > STATUS.TXT\r\n:done\r\nexit\r\n"
        )
        run_dos(drive, WORK / "dosbox.conf", "original")
    snapshot = BUILD / "initial.json"
    snapshot.unlink(missing_ok=True)
    env = dict(
        os.environ,
        STUNTS_ROOT=str(ROOT),
        STUNTS_SNAPSHOT=str(snapshot),
        SDL_VIDEODRIVER="restunts-invalid-driver",
        SDL_AUDIODRIVER="restunts-invalid-driver",
    )
    with (BUILD / "snapshot.log").open("w") as log:
        subprocess.run(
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
                str(ROOT / ".cache/tooling/restunts-debug/repldump"),
                "--data-dir",
                str(drive),
                str(drive / "D20.RPL"),
                "1",
            ],
            cwd=ROOT,
            env=env,
            check=True,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=30,
        )
    assert snapshot.is_file()
    with (BUILD / "native.log").open("w") as log:
        subprocess.run(
            [
                str(ROOT / ".cache/tooling/restunts-debug/repldump"),
                "--data-dir",
                str(drive),
                str(drive / "D20.RPL"),
                "1",
            ],
            cwd=ROOT,
            env=env,
            check=True,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=30,
        )
    native = (drive / "D20.BNI").read_bytes()
    original_sha256 = args.original_sha256
    if original_sha256 is None:
        original_sha256 = hashlib.sha256((drive / "D20.BIN").read_bytes()).hexdigest()
    if len(native) != 2 + 1916 * 1120 or hashlib.sha256(native).hexdigest() != original_sha256:
        raise ValueError("20Hz original/native divergence")
    subprocess.run(
        [
            "python3",
            "tools/prepare_simulation.py",
            "--snapshot",
            str(snapshot),
            "--output",
            str(BUILD),
        ],
        cwd=ROOT,
        check=True,
    )
    report = {
        "passed": True,
        "name": "D20",
        "rate": 20,
        "ticks": 1916,
        "source_replay_sha256": hashlib.sha256(base).hexdigest(),
        "replay_sha256": hashlib.sha256(replay).hexdigest(),
        "original_sha256": original_sha256,
        "native_sha256": hashlib.sha256(native).hexdigest(),
        "control_resampling": "Each supplied 10 Hz control byte repeated twice; original DOS engine independently evaluates the resulting 20 Hz trajectory",
        "scope": "Derived diagnostic driving sequence, not an assertion that 10 and 20 Hz trajectories are identical",
    }
    (ROOT / "docs/implementation/game-preset-validation.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
