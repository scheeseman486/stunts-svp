#!/usr/bin/env python3
"""Compare the original interactive game's rendered driving with offline oracles.

Keyboard input and the initial RNG seed are recorded inputs. No simulated
position, velocity, wheel, collision or future state is injected into any run.
The offline DOS/native pair receives only the recorded six-byte initial seed.
"""
from pathlib import Path
import argparse, hashlib, json, os, re, shutil, struct, subprocess, time, zipfile
from dos_session import DEFAULT_DEBUGGER as DEBUGGER, DebugSession
from oracle import CARS, first_difference

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work/interactive-oracle"
MAP = ROOT / "third_party/restunts-bb11/src/restunts/repldump/repldumo.map"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def symbol(name):
    match = re.search(
        r"^([0-9a-f]+):([0-9a-f]+)\s+" + name + r"$", MAP.read_text(), re.M | re.I
    )
    assert match, name
    return int(match[1], 16), int(match[2], 16)


def read(debugger, segment, offset, size):
    if size >= 512:
        path = debugger.run_dir / "MEMORY.BIN"
        path.unlink(missing_ok=True)
        debugger.command(f"MEMDUMPBIN {segment:04X}:{offset:04X} {size:X} MEMORY.BIN")
        data = path.read_bytes()
        assert len(data) == size
        return data
    data = bytearray()
    for index in range(0, size, 128):
        count = min(128, size - index)
        reply = debugger.command(
            f"MEMREAD {segment:04X}:{offset + index:04X} {count:X}"
        )
        block = bytes.fromhex(re.search(r"HEX=([0-9A-F]+)", reply)[1])
        assert len(block) == count
        data += block
    return bytes(data)


def seed_write(debugger, segment, offset, seed):
    debugger.command(
        f"SM {segment:04X}:{offset:04X} " + " ".join(f"{b:02X}" for b in seed)
    )
    assert read(debugger, segment, offset, 6) == seed


def source_drive(directory):
    drive = directory / "drive"
    drive.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ROOT / "DOS/STUNTS11.zip") as archive:
        for name in archive.namelist():
            if not name.endswith("/"):
                (drive / Path(name).name.upper()).write_bytes(archive.read(name))
    shutil.copyfile(ROOT / "third_party/restunts/stunts/game.exe", drive / "GAME.EXE")
    shutil.copyfile(
        ROOT / "work/oracle/run-1/drive/REPLDUMO.EXE", drive / "REPLDUMO.EXE"
    )
    return drive


def capture(directory, ticks, preset="baseline", view_key=None, car=None):
    capture_source = Path(__file__).read_bytes()
    if directory.exists():
        assert directory.parent == WORK and directory.name.startswith("run-")
        shutil.rmtree(directory)
    directory.mkdir()
    drive = source_drive(directory)
    if preset == "pmin-vancouver":
        (drive / "DEFAULT.TRK").write_bytes(
            (drive / "DEFAULT.RPL").read_bytes()[26:1828]
        )
    function_segment, function_offset = symbol("update_gamestate")
    state_offset = symbol("state")[1]
    input_offset = symbol("td16_rpl_buffer")[1]
    config_offset = symbol("gameconfig")[1]
    with DebugSession(
        DEBUGGER,
        directory,
        drive,
        program="GAME.EXE /ns",
        cycles=200000,
        max_seconds=1800,
    ) as debugger:
        debugger.command("RUN")
        debugger.wait_stopped(timeout=60)
        load = debugger.registers()["ES"] + 16
        entry = (load + function_segment, function_offset)
        breakpoint = f"BP {entry[0]:04X}:{entry[1]:04X}"
        race_segment, race_offset = symbol("run_game")
        race_entry = (load + race_segment, race_offset)
        debugger.command(
            breakpoint
            if preset == "baseline"
            else f"BP {race_entry[0]:04X}:{race_entry[1]:04X}"
        )
        for milliseconds, key in [(5000, None), (2000, "DOWN")]:
            if key:
                debugger.command("GPUU KEY ENTER " + key)
            debugger.command(f"GPUU RUNMS {milliseconds}")
            debugger.wait_stopped(timeout=60)
        debugger.command("GPUU KEY ENTER UP")

        def resume_to_entry(target=entry):
            for _ in range(8):
                debugger.command("RUN")
                debugger.wait_stopped(timeout=60)
                registers = debugger.registers()
                if (registers["CS"], registers["EIP"]) == target:
                    return
                # A pending bounded intro RUNMS may expire before the next
                # function breakpoint. Resume the same guest execution.
            raise RuntimeError("Did not reach the simulation entry")

        if preset != "baseline":
            resume_to_entry(race_entry)
            ds = debugger.registers()["DS"]
            config = bytearray(read(debugger, ds, config_offset, 26))
            if preset in ["pmin-vancouver", "car"]:
                config[:4] = (car or "PMIN").encode("ascii")
                config[5] = config[6] = 0
            else:
                config[6] = 1
                config[7:11] = config[:4]
                config[11] = 1
                config[12] = 0
            debugger.command(
                f"SM {ds:04X}:{config_offset:04X} "
                + " ".join(f"{b:02X}" for b in config)
            )
            assert read(debugger, ds, config_offset, 26) == config
            debugger.command("BPDEL *")
            debugger.command("STEPIN")
            debugger.command(breakpoint)
        resume_to_entry()

        def advance():
            # Remove the software breakpoint before stepping its first byte.
            debugger.command("BPDEL *")
            debugger.command("STEPIN")
            debugger.command(breakpoint)
            resume_to_entry()

        def sample():
            registers = debugger.registers()
            assert (registers["CS"], registers["EIP"]) == entry, registers
            ds = registers["DS"]
            state = read(debugger, ds, state_offset, 1120)
            frame = struct.unpack_from("<H", state, 320)[0]
            pointer = read(debugger, ds, input_offset, 4)
            offset, segment = struct.unpack("<HH", pointer)
            control = read(debugger, segment, offset + frame, 1)[0]
            return state, frame, control, ds

        debugger.command("GPUU KEY UP DOWN")
        for _ in range(12):
            state, frame, control, ds = sample()
            if frame == 0 and control == 1:
                break
            advance()
        else:
            raise RuntimeError("Could not reach a live initial acceleration sample")
        initial = state
        seed = read(debugger, ds, symbol("g_kevinrandom_seed")[1], 6)
        assert initial[1006:1012] == seed
        config = read(debugger, ds, config_offset, 26)
        expected_car = car or ("PMIN" if preset == "pmin-vancouver" else "COUN")
        assert config[:4] == expected_car.encode("ascii")
        assert config[6] == (1 if preset == "opponent" else 0)
        camera_samples = []

        def sample_camera(frame):
            camera_samples.append(
                {
                    "frame": frame,
                    "mode": read(debugger, ds, symbol("cameramode")[1], 1)[0],
                    "dashboard": read(debugger, ds, symbol("dashb_toggle")[1], 1)[0],
                }
            )

        sample_camera(0)
        states, controls = [initial], []
        (directory / "state-0000.bin").write_bytes(initial)
        held = {"UP"}
        debugger.command("GPUU SHOT")
        for tick in range(ticks):
            if view_key and tick < 2:
                debugger.command(
                    f"GPUU KEY {view_key} " + ("DOWN" if tick == 0 else "UP")
                )
            desired = (
                {"UP"}
                if tick < 80
                else (
                    {"DOWN"}
                    if tick < 160
                    else {"UP", "LEFT"} if tick < 240 else {"UP", "RIGHT"}
                )
            )
            for key in sorted(held - desired):
                debugger.command(f"GPUU KEY {key} UP")
            for key in sorted(desired - held):
                debugger.command(f"GPUU KEY {key} DOWN")
            held = desired
            assert frame == tick, (frame, tick)
            controls.append(control)
            advance()
            state, frame, control, ds = sample()
            assert frame == tick + 1, (frame, tick)
            states.append(state)
            if frame in [1, 2] or frame % 40 == 0:
                sample_camera(frame)
            (directory / f"state-{frame:04d}.bin").write_bytes(state)
            if frame % 40 == 0:
                print(
                    "Interactive original:", directory.name, frame, "ticks", flush=True
                )
        for key in sorted(held):
            debugger.command(f"GPUU KEY {key} UP")
        debugger.command("GPUU SHOT")
        debugger.command("VRT")
        debugger.wait_stopped(timeout=60)
    replay = bytearray(config)
    struct.pack_into("<H", replay, 24, ticks)
    replay += (drive / "DEFAULT.TRK").read_bytes()
    replay += bytes(controls)
    assert len(replay) == 1828 + ticks
    (drive / "FULLRUN.RPL").write_bytes(replay)
    (directory / "interactive-states.bin").write_bytes(b"".join(states))
    (directory / "capture-source.py").write_bytes(capture_source)
    (directory / "capture.json").write_text(
        json.dumps(
            {
                "source_sha256": sha(capture_source),
                "preset": preset,
                "car": car,
                "view_key": view_key,
                "camera_samples": camera_samples,
                "ticks": ticks,
                "states_sha256": sha(b"".join(states)),
                "replay_sha256": sha(replay),
                "transcript_sha256": sha((directory / "commands.jsonl").read_bytes()),
            },
            indent=2,
        )
        + "\n"
    )
    return drive, seed, bytes(replay), states


def offline(directory, drive, seed, ticks):
    function_segment, function_offset = symbol("update_gamestate")
    path = drive / "FULLRUN.BIN"
    path.unlink(missing_ok=True)
    with DebugSession(
        DEBUGGER,
        directory,
        drive,
        program="REPLDUMO.EXE FULLRUN.RPL 1",
        cycles=1000000,
        max_seconds=180,
    ) as debugger:
        debugger.command("RUN")
        debugger.wait_stopped(timeout=60)
        load = debugger.registers()["ES"] + 16
        debugger.command(f"BP {load + function_segment:04X}:{function_offset:04X}")
        debugger.command("RUN")
        debugger.wait_stopped(timeout=60)
        ds = debugger.registers()["DS"]
        seed_write(debugger, ds, symbol("g_kevinrandom_seed")[1], seed)
        seed_write(debugger, ds, symbol("state")[1] + 1006, seed)
        debugger.command("BPDEL *")
        debugger.command("RUN")
        deadline = time.monotonic() + 120
        while not path.exists() or path.stat().st_size != 2 + ticks * 1120:
            if time.monotonic() > deadline:
                raise TimeoutError("Original seed-controlled dumper did not finish")
            time.sleep(0.02)
    commands = [
        "set startup-with-shell off",
        "set debuginfod enabled off",
        "break update_gamestate",
        "run",
    ]
    commands += [
        f"set variable g_kevinrandom_seed[{i}] = {value}"
        for i, value in enumerate(seed)
    ]
    commands += [
        f"set variable state.kevinseed[{i}] = {value if value < 128 else value - 256}"
        for i, value in enumerate(seed)
    ]
    commands += [
        f"dump binary memory {directory}/native-initial.bin (char*)&state (char*)&state+1120",
        "delete breakpoints",
        "continue",
    ]
    script = directory / "native-seed.gdb"
    script.write_text("\n".join(commands) + "\n")
    env = dict(
        os.environ,
        SDL_VIDEODRIVER="restunts-invalid-driver",
        SDL_AUDIODRIVER="restunts-invalid-driver",
    )
    with (directory / "native.log").open("w") as log:
        subprocess.run(
            [
                "gdb",
                "-nx",
                "--batch",
                "-x",
                str(script),
                "--args",
                str(ROOT / ".cache/tooling/restunts-debug/repldump"),
                "--data-dir",
                str(drive),
                str(drive / "FULLRUN.RPL"),
                "1",
            ],
            cwd=ROOT,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
            timeout=60,
        )
    original, native = path.read_bytes(), (drive / "FULLRUN.BNI").read_bytes()
    assert original == native, "Seed-controlled original/native offline divergence"
    return original, (directory / "native-initial.bin").read_bytes()


def main():
    global WORK
    parser = argparse.ArgumentParser()
    parser.add_argument("--ticks", type=int, default=320)
    parser.add_argument("--fresh-runs", type=int, default=2)
    parser.add_argument(
        "--preset",
        choices=["baseline", "pmin-vancouver", "opponent", "car"],
        default="baseline",
    )
    parser.add_argument("--view-key", choices=["F1", "F2", "F3", "F4"])
    parser.add_argument("--car", choices=CARS)
    parser.add_argument("--work-directory", type=Path)
    parser.add_argument("--report-name", default="interactive-oracle-validation.json")
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Reuse complete, hashed original captures while repeating the offline comparison",
    )
    args = parser.parse_args()
    if (args.preset == "car") != bool(args.car):
        parser.error(
            "The car preset requires --car; other presets choose their own car"
        )
    if args.work_directory:
        WORK = args.work_directory.resolve()
    supplied = (ROOT / "work/oracle/provenance/PACKED.EXE").read_bytes()
    historical = (ROOT / "third_party/restunts/stunts/game.exe").read_bytes()
    assert len(supplied) == len(historical)
    assert [i for i, (a, b) in enumerate(zip(supplied, historical)) if a != b] == [
        0x2B3C
    ]
    assert supplied[0x2B3C] == 0 and historical[0x2B3C] == 1
    WORK.mkdir(parents=True, exist_ok=True)
    cases = []
    for number in range(args.fresh_runs):
        directory = WORK / f"run-{number + 1}"
        directory.mkdir(exist_ok=True)
        if args.resume and (directory / "capture.json").exists():
            metadata = json.loads((directory / "capture.json").read_text())
            raw = (directory / "interactive-states.bin").read_bytes()
            drive = directory / "drive"
            replay = (drive / "FULLRUN.RPL").read_bytes()
            assert metadata["ticks"] == args.ticks
            assert metadata.get("preset", "baseline") == args.preset
            assert metadata.get("view_key") == args.view_key
            assert metadata.get("car") == args.car
            assert metadata["states_sha256"] == sha(raw) and metadata[
                "replay_sha256"
            ] == sha(replay)
            assert metadata["transcript_sha256"] == sha(
                (directory / "commands.jsonl").read_bytes()
            )
            assert len(raw) == (args.ticks + 1) * 1120
            states = [raw[i : i + 1120] for i in range(0, len(raw), 1120)]
            assert [
                struct.unpack_from("<H", state, 320)[0] for state in states
            ] == list(range(args.ticks + 1))
            seed = states[0][1006:1012]
        else:
            drive, seed, replay, states = capture(
                directory, args.ticks, args.preset, args.view_key, args.car
            )
        offline_dir = directory / "offline"
        offline_dir.mkdir(exist_ok=True)
        original, initial = offline(offline_dir, drive, seed, args.ticks)
        actual = struct.pack("<H", args.ticks) + b"".join(states[1:])
        difference = first_difference(original, actual)
        case = {
            "run": number + 1,
            "ticks": args.ticks,
            "rate": struct.unpack_from("<H", replay, 22)[0],
            "car": replay[:4].decode("ascii"),
            "opponent": replay[6],
            "initial_rng_seed": seed.hex(),
            "initial_exact": states[0] == initial,
            "offline_original_native_exact": True,
            "interactive_exact": difference is None,
            "first_difference": difference,
            "replay_sha256": sha(replay),
            "capture_source_sha256": json.loads(
                (directory / "capture.json").read_text()
            )["source_sha256"],
            "camera_samples": json.loads((directory / "capture.json").read_text()).get(
                "camera_samples"
            ),
            "interactive_state_sha256": sha(actual),
            "offline_state_sha256": sha(original),
            "screenshots": [
                str(p.relative_to(ROOT))
                for p in sorted((directory / "captures").glob("*.png"))
            ],
        }
        cases.append(case)
        print(json.dumps(case, indent=2), flush=True)
    report = {
        "passed": all(c["initial_exact"] and c["interactive_exact"] for c in cases),
        "cases": cases,
        "scope": "Full original interactive game, software renderer and timer IRQs active, sound disabled; actual recorded keyboard input and initial RNG seed replayed in independent original-DOS and native dumpers",
        "preset": args.preset,
        "view_key": args.view_key,
        "initial_configuration": "Baseline menu selection, or preset configuration fields supplied at run_game entry before resource loading; no initialized simulation state changed",
        "seed_alignment": "Only the six-byte initial RNG state and its checkpoint copy are supplied to offline runs; no position, velocity, wheel, collision or future state is injected",
        "historical_security_flag": {
            "file_offset": 0x2B3C,
            "supplied": 0,
            "historical": 1,
            "other_executable_bytes_identical": True,
        },
        "original_interactive_executable_sha256": sha(historical),
        "debugger_sha256": sha(DEBUGGER.read_bytes()),
        "source_sha256": sha(Path(__file__).read_bytes()),
    }
    (ROOT / "docs/implementation" / args.report_name).write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print(json.dumps(report, indent=2))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
