"""Loopback transport for the DOSBox-X debugger.

The emulator connects to a loopback listener owned by this process. No default
ports, global config, desktop input, or other emulator instances are used.
"""
from ipaddress import IPv4Address
from pathlib import Path
import fcntl, json, os, pty, select, shutil, signal, socket, struct, subprocess, threading, time


_debugger_command = os.environ.get("DOSBOX_X_DEBUG") or "dosbox-x-debug"
_debugger_on_path = shutil.which(_debugger_command)
DEFAULT_DEBUGGER = Path(_debugger_on_path).resolve() if _debugger_on_path else Path(_debugger_command)

class DebuggerError(RuntimeError):
    pass

class DebugSession:
    def __init__(self, binary: Path, run_dir: Path, drive: Path, *, program='REPLDUMO.EXE DEFAULT.RPL 1', cycles=10000, max_seconds=120):
        executable = shutil.which(binary)
        if executable is None:
            raise FileNotFoundError(
                f"DOSBox-X debugger {binary} could not be found. "
                "Set DOSBOX_X_DEBUG to its executable path."
            )
        self.binary = Path(executable).resolve()
        self.run_dir = run_dir.resolve()
        self.sequence = 0
        self.events = []
        self.process = None
        self.peer = None
        self.stream = None
        self.master = None
        self.closed = False
        self.forced_shutdown = False
        self.transcript = open(self.run_dir / 'commands.jsonl', 'w')
        listener = socket.socket()
        listener.bind((str(IPv4Address(socket.INADDR_LOOPBACK)), 0))
        listener.listen(1)
        listener.settimeout(30)
        port = listener.getsockname()[1]
        config = f'''[sdl]
output=surface
[dosbox]
machine=svga_s3
memsize=16
quit warning=false
mcp_server={port}
captures={self.run_dir / 'captures'}
[cpu]
core=normal
cputype=386
cycles=fixed {cycles}
[mixer]
nosound=true
[sblaster]
sbtype=none
[midi]
mpu401=none
mididevice=none
[autoexec]
mount c "{drive.resolve()}"
c:
debugbox {program}
'''
        (self.run_dir / 'dosbox.conf').write_text(config)
        self.master, slave = pty.openpty()
        fcntl.ioctl(slave, __import__('termios').TIOCSWINSZ, struct.pack('HHHH', 50, 160, 0, 0))
        env = dict(os.environ, SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy', TERM='xterm',
                   XDG_CONFIG_HOME=str(self.run_dir/'config'), XDG_DATA_HOME=str(self.run_dir/'data'))
        # Native message-box helpers can ignore SDL's dummy video driver.
        env.pop('DISPLAY', None)
        env.pop('WAYLAND_DISPLAY', None)
        self.process = subprocess.Popen([str(self.binary), '-defaultconf', '-conf', str(self.run_dir/'dosbox.conf'),
            '-defaultdir', str(self.run_dir), '-fastlaunch', '-nomenu', '-nopromptfolder', '-time-limit', str(max_seconds)],
            cwd=self.run_dir, env=env, stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
        os.close(slave)
        self.reader = threading.Thread(target=self._drain_terminal, daemon=True)
        self.reader.start()
        try:
            self.peer, _ = listener.accept()
            self.peer.settimeout(20)
            # Small debugger requests should not wait for delayed TCP ACKs.
            # This changes transport latency, not guest code or measured inputs.
            self.peer.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.stream = self.peer.makefile('r', encoding='utf-8')
        except BaseException:
            self.close()
            raise
        finally:
            listener.close()

    def _drain_terminal(self):
        with open(self.run_dir/'terminal.log', 'wb') as log:
            while not self.closed:
                try:
                    if select.select([self.master], [], [], .1)[0]:
                        b = os.read(self.master, 65536)
                        if not b: break
                        log.write(b); log.flush()
                except OSError:
                    break

    def command(self, text: str, *, control=False):
        """Send one request and collect its full response, preserving async events."""
        if '\n' in text or '\r' in text: raise ValueError('One command per request')
        self.sequence += 1
        identifier = str(self.sequence)
        request = f'REQ {identifier} {text if control else "EXEC " + text}'
        if hasattr(socket, 'TCP_QUICKACK'):
            self.peer.setsockopt(socket.IPPROTO_TCP, socket.TCP_QUICKACK, 1)
        self.peer.sendall((request+'\n').encode())
        while True:
            start = self.stream.readline().strip()
            if not start: raise DebuggerError('Debugger control channel closed')
            prefix, response_id, status = start.split(' ', 2)
            if prefix != 'BEGIN': raise DebuggerError(start)
            lines = []
            while True:
                line = self.stream.readline()
                if not line: raise DebuggerError('Truncated response')
                line = line.rstrip('\r\n')
                if line == 'END '+response_id: break
                lines.append(line)
            record = {'request': request, 'id': response_id, 'status': status, 'output': lines}
            self.transcript.write(json.dumps(record)+'\n'); self.transcript.flush()
            if response_id == 'event':
                self.events.append(record); continue
            if response_id != identifier: raise DebuggerError(f'Unexpected response {response_id}')
            if status != 'OK': raise DebuggerError('\n'.join(lines))
            return '\n'.join(lines)

    def registers(self):
        names = 'CS EIP AX BX CX DX DS ES SS SP SI DI FLAGS'.split()
        output = self.command('EV '+' '.join(names))
        line = output.splitlines()[-1].strip()
        try: values = [int(v, 16) for v in line.split()]
        except ValueError as error: raise DebuggerError(output) from error
        if len(values) != len(names): raise DebuggerError(output)
        return dict(zip(names, values))

    def wait_stopped(self, timeout=20):
        deadline = time.monotonic()+timeout
        while time.monotonic() < deadline:
            try:
                self.command('MEMREAD 0000:0000 1')
                return
            except DebuggerError as error:
                if 'stopped' not in str(error): raise
                time.sleep(.02)
        raise TimeoutError('Guest did not reach the expected stop')

    def close(self):
        self.closed = True
        if self.stream is not None: self.stream.close()
        if self.peer is not None: self.peer.close()
        if self.process is not None:
            if self.process.poll() is None:
                os.killpg(self.process.pid, signal.SIGTERM)
                try: self.process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    self.forced_shutdown = True
                    os.killpg(self.process.pid, signal.SIGKILL); self.process.wait()
        if self.master is not None: os.close(self.master)
        if hasattr(self, 'reader'): self.reader.join(timeout=1)
        self.transcript.close()

    def __enter__(self): return self
    def __exit__(self, *_): self.close()
