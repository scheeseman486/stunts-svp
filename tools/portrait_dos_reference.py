#!/usr/bin/env python3
"""Capture original DOS menu routines directly from the emulator framebuffer.

Private drives only. No desktop/OS capture. The original executable is not
patched. A debugger redirects the initialized menu entry to an existing menu
routine; evaluation receives synthetic player-win/player-loss result fixtures.
These are original UI-renderer comparisons, not completed-race evidence.
"""
import json
import shutil
from PIL import Image

from capture_policy import run_capture
from dos_session import DebugSession
from oracle_interactive import DEBUGGER, MAP, source_drive, symbol, sha
from project_paths import ROOT, ARTIFACTS

OUT = ARTIFACTS / 'evidence/portrait-codec'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    evidence = []
    for name, routine in [('selection', 'run_opponent_menu'), ('player-loses', 'end_hiscore'),
                          ('player-wins', 'end_hiscore')]:
        directory = ROOT / 'work/portrait-dos-reference' / name
        directory.mkdir(parents=True, exist_ok=True)
        (directory / 'captures').mkdir(exist_ok=True)
        drive = source_drive(directory)
        with DebugSession(DEBUGGER, directory, drive, program='GAME.EXE /ns',
                          cycles=200000, max_seconds=180) as d:
            d.command('RUN')
            d.wait_stopped()
            load = d.registers()['ES'] + 16
            seg, off = symbol('run_menu')
            d.command(f'BP {load + seg:04X}:{off:04X}')
            d.command('GPUU RUNMS 5000')
            d.wait_stopped(timeout=60)
            d.command('GPUU KEY ENTER DOWN')
            for _ in range(10):
                d.command('RUN')
                d.wait_stopped(timeout=60)
                regs = d.registers()
                if (regs['CS'], regs['EIP']) == (load + seg, off):
                    break
            else:
                raise RuntimeError('Original menu entry not reached')
            d.command('GPUU KEY ENTER UP')
            d.command('BPDEL *')
            # MZ DGROUP has a different base from the map's load-relative code
            # segments. Preserve the live DS established by original startup.
            ds = regs['DS']
            changes = []

            def write(ident, data, offset=0):
                at = symbol(ident)[1] + offset
                d.command(f'SM {ds:04X}:{at:04X} ' + ' '.join(f'{b:02X}' for b in data))
                changes.append(dict(symbol=ident, offset=offset, value_hex=data.hex()))

            write('gameconfig', b'\x01', 6)
            if name != 'selection':
                for ident, value in [('gState_total_finish_time', 1449 if name == 'player-wins' else 0),
                                     ('gState_144', 1600 if name == 'player-wins' else 1404),
                                     ('gState_pEndFrame', 1449), ('gState_oEndFrame', 1404),
                                     ('gState_topSpeed', 126 * 256), ('gState_jumpCount', 2)]:
                    write(ident, value.to_bytes(2, 'little'))
            seg, off = symbol(routine)
            d.command(f'SR CS {load + seg:04X} EIP {off:04X} DS {ds:04X}')
            d.command('GPUU RUNMS 1000')
            d.wait_stopped(timeout=60)
            before = set((directory / 'captures').glob('*.png'))
            run_capture(lambda: d.command('GPUU SHOT'), source='emulator-framebuffer')
            d.command('GPUU RUNMS 100')
            d.wait_stopped(timeout=60)
            files = set((directory / 'captures').glob('*.png')) - before
            assert len(files) == 1, files
            source = files.pop()
            destination = OUT / f'dos-original-{name}.png'
            shutil.copyfile(source, destination)
            image = Image.open(source).convert('RGB')
            assert image.size in [(640, 400), (320, 200)]
            if image.size == (640, 400):
                image = image.resize((320, 200), Image.Resampling.NEAREST)
            # Fail on intro/driving output before labeling a comparison frame.
            if name == 'selection':
                assert sum(image.getpixel((40, 80))) > 600
            else:
                assert sum(image.getpixel((10, 150))) > 180
            image.save(OUT / f'dos-original-{name}-native.png')
            evidence.append(dict(name=name, routine=routine, fixture=changes,
                executable_sha256=sha((drive / 'GAME.EXE').read_bytes()),
                framebuffer_png_sha256=sha(destination.read_bytes()),
                commands_sha256=sha((directory / 'commands.jsonl').read_bytes()),
                desktop_capture=False, source='emulator-framebuffer'))
    report = dict(passed=True, method=__doc__, debugger_sha256=sha(DEBUGGER.read_bytes()),
                  map_sha256=sha(MAP.read_bytes()), cases=evidence)
    (OUT / 'dos-reference.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
