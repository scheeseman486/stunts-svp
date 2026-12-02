#!/usr/bin/env python3
"""Require denied capture sources to fail before any pixel access occurs."""
import subprocess
import sys
import unittest
from pathlib import Path
from capture_policy import ALLOWED_SOURCES, run_capture, forbidden_capture_code


class CapturePolicyTests(unittest.TestCase):
    def test_only_game_sources_are_allowed(self):
        self.assertEqual(ALLOWED_SOURCES, {'emulator-framebuffer', 'project-renderer'})
        for source in ALLOWED_SOURCES:
            self.assertEqual(run_capture(lambda: 'game pixels', source=source), 'game pixels')

    def test_denial_precedes_capture(self):
        accessed = []
        for source in [None, '', 'desktop', 'screen', 'monitor', 'root-window',
                       'os-window', 'emulator-window', 'desktop-then-crop',
                       'unknown', 'EMULATOR-FRAMEBUFFER']:
            with self.subTest(source=source), self.assertRaises(PermissionError):
                run_capture(lambda: accessed.append(source), source=source)
        self.assertEqual(accessed, [])

    def test_omitted_source_is_denied(self):
        with self.assertRaises(PermissionError):
            run_capture(lambda: self.fail('Capture callback was invoked'))

    def test_cli_defaults_and_desktop_are_denied(self):
        tool = Path(__file__).with_name('capture_policy.py')
        for args in [[], ['--source', 'desktop'], ['--source', 'os-window']]:
            result = subprocess.run([sys.executable, str(tool), *args], capture_output=True, text=True)
            self.assertEqual(result.returncode, 3)
            self.assertIn('blocked', result.stderr)

    def test_project_tools_cannot_add_direct_capture_apis(self):
        for path in Path(__file__).parent.rglob('*.py'):
            self.assertEqual(forbidden_capture_code(path.read_text()), [], str(path))

    def test_direct_capture_negative_controls(self):
        for code in [
            'from PIL import ImageGrab\nImageGrab.grab()',
            'import PIL.ImageGrab',
            'import pyautogui',
            'image = Image.core.grabscreen_x11(":0")',
            'run(["grim", "capture.png"])',
            'run(["import", "-window", "root", "capture.png"])',
        ]:
            self.assertTrue(forbidden_capture_code(code), code)
        self.assertEqual(forbidden_capture_code('from PIL import Image\nImage.open("game-frame.png")'), [])


if __name__ == '__main__':
    unittest.main()
