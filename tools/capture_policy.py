#!/usr/bin/env python3
"""Default-deny visual capture gate. No OS-screen capture source is supported.

This module never imports or calls a desktop screenshot API. Callers must
declare a source before invoking a capture callback. AGENTS.md also prohibits
bypassing this gate in ad hoc tool calls.
"""
import argparse
import ast
import sys

ALLOWED_SOURCES = frozenset({'emulator-framebuffer', 'project-renderer'})


def forbidden_capture_code(source):
    """Reject direct OS-capture APIs in checked-in project Python tools."""
    errors = []
    banned_modules = {'PIL.ImageGrab', 'ImageGrab', 'pyautogui', 'pyscreenshot', 'mss'}
    banned_attributes = {'ImageGrab', 'grabscreen_x11', 'grabscreen_win32',
                         'grabscreen_osx', 'get_default_root_window',
                         'get_root_window', 'pixbuf_get_from_window'}
    banned_commands = {'grim', 'spectacle', 'gnome-screenshot', 'scrot',
                       'screencapture', 'xwd'}
    for node in ast.walk(ast.parse(source)):
        names = []
        if isinstance(node, ast.Import):
            names = [n.name for n in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or '']
            names += [(node.module + '.' if node.module else '') + n.name for n in node.names]
        if any(n in banned_modules or n.split('.')[0] in banned_modules for n in names):
            errors.append((node.lineno, 'Direct OS capture import'))
        if isinstance(node, ast.Attribute) and node.attr in banned_attributes:
            errors.append((node.lineno, 'Direct OS capture API'))
        if isinstance(node, (ast.List, ast.Tuple)):
            tokens = [v.value for v in node.elts if isinstance(v, ast.Constant) and isinstance(v.value, str)]
            if tokens and (tokens[0].rsplit('/', 1)[-1] in banned_commands or
                           (tokens[0].rsplit('/', 1)[-1] == 'import' and '-window' in tokens)):
                errors.append((node.lineno, 'Direct OS capture command'))
    return errors


def require_source(source=None):
    if source not in ALLOWED_SOURCES:
        raise PermissionError(
            'Visual capture blocked: desktop, monitor, OS-window, omitted and '
            'unknown sources are prohibited. Only direct emulator-framebuffer '
            'or project-renderer output is allowed.'
        )


def run_capture(capture, *, source=None):
    """Check the source before invoking any capture code; no fallback exists."""
    require_source(source)
    return capture()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', default=None)
    args = parser.parse_args()
    try:
        require_source(args.source)
    except PermissionError as error:
        print(str(error), file=sys.stderr)
        return 3
    print('Allowed game-only capture source: ' + args.source)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
