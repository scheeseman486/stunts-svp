#!/usr/bin/env python3
"""Run builds at low priority on one inherited logical CPU.

Also serves as Make's recipe shell. Direct tools can use command() for compiler
children or apply() before launching a build tree. No compiler flags change.
"""
import os
from pathlib import Path
import subprocess
import sys

COMPILE_WORKERS = 1
BUILD_NICE = 10


def apply():
    # Preserve stricter inherited constraints; nested builds never add CPUs or
    # increase priority. All independent project builds choose the same first
    # allowed CPU, so concurrent compiler processes share that CPU too.
    if hasattr(os, 'sched_getaffinity'):
        allowed = os.sched_getaffinity(0)
        os.sched_setaffinity(0, {min(allowed)})
    if hasattr(os, 'getpriority'):
        priority = os.getpriority(os.PRIO_PROCESS, 0)
        if priority < BUILD_NICE:
            os.setpriority(os.PRIO_PROCESS, 0, BUILD_NICE)


def command(args):
    return [sys.executable, str(Path(__file__).resolve()), '--', *map(str, args)]


def main():
    args = sys.argv[1:]
    # Make invokes SHELL with -c; the explicit -- form executes argv directly.
    args = args[1:] if args[:1] == ['--'] else ['/bin/sh', *args]
    if not args:
        raise SystemExit('usage: build_resources.py -- command [arguments...]')
    apply()
    if os.name == 'nt':
        return subprocess.run(args).returncode
    os.execvp(args[0], args)


if __name__ == '__main__':
    raise SystemExit(main())
