#!/usr/bin/env python3
"""Tkinter front end for the standalone Stunts SVP ROM builder."""
import argparse
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from stunts_fat12 import is_floppy
from rom_builder_regions import REGIONS


def find_builder():
    script = Path(__file__).resolve()
    locations = (script.parent, script.parent.parent / 'artifacts/delivery')
    names = {
        'linux': ('stunts-rom-builder-linux-x86_64', 'stunts-rom-builder'),
        'win32': ('stunts-rom-builder.exe', 'stunts-rom-builder-win32.exe'),
        'darwin': ('stunts-rom-builder-macos', 'stunts-rom-builder'),
    }.get(sys.platform, ('stunts-rom-builder',))
    return next((folder / name for folder in locations for name in names
                 if (folder / name).is_file()), None)


def disk_set_source(source):
    if source.is_file():
        with source.open('rb') as stream:
            if is_floppy(stream.read(512)):
                return source.parent
    return source


def run_builder(builder, source, output, events, region='auto'):
    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    args = [builder, source, output]
    if region != 'auto':
        args[1:1] = ['--region', region]
    try:
        with subprocess.Popen(args, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, errors='replace',
                              creationflags=flags) as process:
            for line in process.stdout:
                events.put(('output', line))
            completed = process.wait()
        if completed == 0 and output.is_file():
            events.put(('done', f'ROM written to {output}'))
        else:
            reason = f'Builder exited with status {completed}.' if completed else 'Builder produced no ROM.'
            events.put(('output', reason + '\n'))
            events.put(('failed', 'Build failed. See console output for details.'))
    except OSError as error:
        events.put(('output', f'{error}\n'))
        events.put(('failed', 'Could not run the builder. See console output for details.'))


class BuilderWindow:
    def __init__(self, root, builder):
        self.root = root
        self.builder = builder
        self.events = queue.Queue()
        self.running = False
        self.source = tk.StringVar()
        self.output = tk.StringVar(value=str(Path.cwd() / 'stunts-svp.bin'))
        self.region = tk.StringVar(value=REGIONS[0].upper())
        self.status = tk.StringVar(value='Choose your Stunts files to begin.')

        root.title('Stunts SVP ROM Builder')
        root.minsize(540, 0)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        root.protocol('WM_DELETE_WINDOW', self.close)

        panel = ttk.Frame(root, padding=16)
        panel.grid(sticky='nsew')
        panel.columnconfigure(1, weight=1)
        panel.rowconfigure(6, weight=1)

        ttk.Label(panel, text='Stunts files').grid(row=0, column=0, sticky='w', padx=(0, 10))
        source_entry = ttk.Entry(panel, textvariable=self.source)
        source_entry.grid(row=0, column=1, sticky='ew')
        source_entry.focus_set()
        browse = ttk.Menubutton(panel, text='Browse…')
        menu = tk.Menu(browse, tearoff=False)
        menu.add_command(label='Choose folder…', command=self.choose_folder)
        menu.add_command(label='Choose ZIP or disk image…', command=self.choose_file)
        browse.configure(menu=menu)
        browse.grid(row=0, column=2, padx=(8, 0), sticky='ew')

        ttk.Label(panel, text='Save ROM as').grid(row=1, column=0, sticky='w', pady=(8, 0))
        output_entry = ttk.Entry(panel, textvariable=self.output)
        output_entry.grid(row=1, column=1, sticky='ew', pady=(8, 0))
        save = ttk.Button(panel, text='Browse…', command=self.choose_output)
        save.grid(row=1, column=2, padx=(8, 0), pady=(8, 0), sticky='ew')

        ttk.Label(panel, text='ROM region').grid(row=2, column=0, sticky='w', pady=(8, 0))
        region = ttk.Combobox(panel, state='readonly', textvariable=self.region,
                              values=tuple(value.upper() for value in REGIONS))
        region.grid(row=2, column=1, sticky='w', pady=(8, 0))

        build = ttk.Button(panel, text='Build ROM', command=self.start_build)
        build.grid(row=3, column=2, sticky='ew', pady=(14, 0))
        self.controls = (source_entry, browse, output_entry, save, region, build)
        self.progress = ttk.Progressbar(panel, maximum=100)
        self.progress.grid(row=3, column=0, columnspan=2, sticky='ew', padx=(0, 8), pady=(14, 0))
        status = ttk.Label(panel, textvariable=self.status, wraplength=500)
        status.grid(row=4, column=0, columnspan=3, sticky='w', pady=(8, 0))
        panel.bind('<Configure>', lambda event: status.configure(wraplength=max(1, event.width - 32)))

        self.toggle = ttk.Button(panel, text='▸ Console output', command=self.toggle_console)
        self.toggle.grid(row=5, column=0, columnspan=3, sticky='w', pady=(8, 0))
        self.console = ttk.Frame(panel)
        self.console.grid(row=6, column=0, columnspan=3, sticky='nsew', pady=(8, 0))
        self.console.rowconfigure(0, weight=1)
        self.console.columnconfigure(0, weight=1)
        self.log = tk.Text(self.console, height=11, width=1, wrap='word',
                           state='disabled', font='TkFixedFont')
        self.log.grid(row=0, column=0, sticky='nsew')
        scrollbar = ttk.Scrollbar(self.console, orient='vertical', command=self.log.yview)
        scrollbar.grid(row=0, column=1, sticky='ns')
        self.log.configure(yscrollcommand=scrollbar.set)
        self.console.grid_remove()

    def choose_folder(self):
        folder = filedialog.askdirectory(parent=self.root, mustexist=True)
        if folder:
            self.source.set(folder)
            self.status.set('Ready to build.')

    def choose_file(self):
        source = filedialog.askopenfilename(
            parent=self.root, filetypes=[('Archives and disk images', ('*.zip', '*.ima', '*.img')),
                                         ('All files', '*')])
        if source:
            try:
                self.select_source(Path(source))
            except OSError as error:
                messagebox.showerror('Stunts files', str(error), parent=self.root)

    def select_source(self, source):
        resolved = disk_set_source(source)
        self.source.set(str(resolved))
        if resolved != source:
            self.status.set('Using this folder to find the rest of the disk set.')
        else:
            self.status.set('Ready to build.')
        return resolved

    def choose_output(self):
        current = Path(self.output.get())
        output = filedialog.asksaveasfilename(
            parent=self.root, initialdir=current.parent, initialfile=current.name,
            defaultextension='.bin', filetypes=[('ROM image', '*.bin'), ('All files', '*')])
        if output:
            self.output.set(output)

    def toggle_console(self):
        if self.console.winfo_manager():
            self.console.grid_remove()
            self.toggle.configure(text='▸ Console output')
        else:
            self.console.grid()
            self.toggle.configure(text='▾ Console output')

    def start_build(self):
        if self.running:
            return
        source = Path(self.source.get()).expanduser().absolute()
        output = Path(self.output.get()).expanduser().absolute()
        if not self.source.get() or not (source.is_file() or source.is_dir()):
            messagebox.showerror('Stunts files', 'Choose an existing folder, ZIP, or disk image.',
                                 parent=self.root)
            return
        if (not self.output.get() or output.exists() or output.is_symlink()
                or not output.parent.is_dir()):
            messagebox.showerror('Save ROM as', 'Choose an unused filename in an existing folder.',
                                 parent=self.root)
            return
        if self.builder is None or not self.builder.is_file():
            selected = filedialog.askopenfilename(parent=self.root, title='Choose the ROM builder executable')
            if not selected:
                return
            self.builder = Path(selected).absolute()

        try:
            source = self.select_source(source)
        except OSError as error:
            messagebox.showerror('Stunts files', str(error), parent=self.root)
            return

        self.running = True
        for control in self.controls:
            control.state(['disabled'])
        self.log.configure(state='normal')
        self.log.delete('1.0', 'end')
        self.log.configure(state='disabled')
        self.status.set('Building ROM…')
        self.progress.configure(mode='indeterminate', value=0)
        self.progress.start(12)
        threading.Thread(target=run_builder,
                         args=(self.builder, source, output, self.events, self.region.get().lower()),
                         daemon=True).start()
        self.root.after(40, self.poll_build)

    def poll_build(self):
        lines = []
        for _ in range(250):
            try:
                kind, text = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == 'output':
                lines.append(text)
            else:
                self.running = False
                self.status.set(text)
                self.progress.stop()
                self.progress.configure(mode='determinate', value=100 if kind == 'done' else 0)
                for control in self.controls:
                    control.state(['!disabled'])
        if lines:
            follow = self.log.yview()[1] >= 0.999
            self.log.configure(state='normal')
            self.log.insert('end', ''.join(lines))
            self.log.configure(state='disabled')
            if follow:
                self.log.see('end')
        if self.running:
            self.root.after(40, self.poll_build)

    def close(self):
        if self.running:
            messagebox.showinfo('Build in progress', 'Wait for the build to finish before closing.',
                                parent=self.root)
        else:
            self.root.destroy()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--builder', type=Path, help='Path to the platform-native builder executable')
    args = parser.parse_args(argv)
    root = tk.Tk()
    BuilderWindow(root, args.builder.expanduser().absolute() if args.builder else find_builder())
    root.mainloop()


if __name__ == '__main__':
    main()
