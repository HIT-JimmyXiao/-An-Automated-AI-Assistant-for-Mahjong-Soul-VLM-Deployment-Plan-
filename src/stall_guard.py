"""A session-scoped, local watchdog for the dedicated table and its reader.

The shared page exists only while a process holds it. No saved autoplay flag
or scheduled task can start play after a reboot or a manual relaunch.
"""
import ctypes
from ctypes import wintypes
import mmap
import os
from pathlib import Path
import struct
import subprocess
import sys
import time
from time import time as wall_clock
import json
import zlib

import psutil
from paths import LIVE, ROOT, SRC
from play_cycle import ROOMS, MODES, OPTIONS, REST_SECONDS

TIMEOUT = 30 * 60
GRACE = 15
STOP_KEY = 77
PANEL = SRC / 'app.py'
# Random generation, monotonic deadline, released by panel, parked, English.
_RECORD = struct.Struct('<16sd???')


def take_request(folder, pid, created, progress):
    """An external check may shorten the wait only for the same stalled session."""
    path = Path(folder) / 'watch_request.json'
    try:
        if not path.is_file() or path.stat().st_size > 1024:
            return False
        request = json.loads(path.read_text(encoding='utf-8-sig'))
        if not isinstance(request, dict) or (request.get('panel_pid'), request.get('panel_created')) != (pid, created):
            return False
        path.unlink(missing_ok=True)
        now = wall_clock()
        return (request.get('verified_progress_epoch') == progress and progress > 0
                and now - progress >= 300 and 0 <= now - request['requested_at'] <= 60)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def channel():
    name = r'Local\RiichiDesk_Stall_%08x' % zlib.crc32(str(SRC).casefold().encode())
    return mmap.mmap(-1, _RECORD.size, tagname=name)


def _ready(token):
    return mmap.mmap(-1, 1, tagname='Local\\RiichiDesk_RestReady_'+token)


def launch(script, *args):
    exe = Path(sys.executable).with_name('pythonw.exe')
    def spawn():
        return subprocess.Popen([str(exe), '-B', '-s', str(script), *map(str, args)],
                                cwd=ROOT, creationflags=subprocess.CREATE_NO_WINDOW)
    if not args or args[-1]!='--rest':
        return spawn()
    # The panel can exit faster than Python starts the new timer. Keep the
    # last handle to the generation alive until the worker holds its own.
    with _ready(args[0]) as ready:
        worker=spawn()
        deadline=time.monotonic()+5
        while not ready[0]:
            if (worker.poll() is not None or time.monotonic()>=deadline or
                    ctypes.windll.user32.GetAsyncKeyState(0x77)&0x8000):
                raise OSError('Break timer did not take ownership')
            time.sleep(.015)
        return worker


class Guard:
    """Owned by the GUI. Only verified play advances the long timer."""
    def __init__(self, page):
        self.page = page
        self.cancel()

    def cancel(self):
        self.page[:] = bytes(_RECORD.size)
        self.token = None
        self.worker = None
        self.deadline = 0
        self.last_verified = ''
        self.progress_epoch = 0.
        self.riichi_left = {}
        self.retry_at = 0

    def arm(self, target, room, mode, cpu, background, english, *, rest=False):
        if (room, mode) not in OPTIONS:
            raise ValueError('unsupported ranked room or mode')
        self.cancel()
        self.rest = rest
        self.deadline = time.monotonic() + TIMEOUT
        self.progress_epoch = wall_clock()
        self.background, self.english = background, english
        self.args = (os.getpid(), psutil.Process().create_time(), *(target or (0, 0, 0)),
                     ROOMS[room], MODES[mode], int(cpu))
        self._spawn()

    def start_break(self, target, room, mode, cpu, background, english):
        """Transfer this confirmed match boundary to a single local timer."""
        if not target:
            return False
        self.arm(target, room, mode, cpu, background, english, rest=True)
        if self.worker is None or self.worker.poll() is not None:
            self.cancel()
            return False
        self.deadline = time.monotonic()
        self.release()
        return True

    def _publish(self, released=False):
        self.page[:] = _RECORD.pack(self.token, self.deadline, released,
                                    self.background, self.english)

    def _spawn(self):
        self.token = os.urandom(16)
        self._publish()
        try:
            extra = ('--rest',) if self.rest else ()
            self.worker = launch(Path(__file__).resolve(), self.token.hex(), *self.args, *extra)
        except OSError:
            self.worker = None
        self.retry_at = time.monotonic() + 10

    def riichi(self, board):
        # Client-side tsumogiri has no sent/observed pair. Ignore repeated
        # frames and OCR oscillation between already seen wall counts.
        key = (board.round, board.kyoku, board.honba, board.seat)
        if self.token and board.riichi[0] and 0 <= board.left <= 70:
            low = self.riichi_left.get(key)
            if low is None or board.left < low:
                self.riichi_left[key] = board.left
                if low is not None:
                    self.deadline = time.monotonic() + TIMEOUT
                    self.progress_epoch = wall_clock()
                    self._publish()

    def poll(self, verified, background, english):
        if not self.token:
            return False
        now = time.monotonic()
        if verified and verified != self.last_verified:
            self.last_verified = verified
            self.deadline = now + TIMEOUT
            self.progress_epoch = wall_clock()
        self.background, self.english = background, english
        self._publish()
        if not self.worker or self.worker.poll() is not None:
            if now >= self.retry_at:
                self._spawn()
            return False
        return now >= self.deadline

    def release(self):
        self._publish(released=True)


def matches(proc, created, script):
    try:
        args = proc.cmdline()[1:]
        while args and args[0] in ('-s', '-B', '-u', '-E', '-I'):
            args.pop(0)
        return (proc.create_time() == created and proc.is_running()
                and proc.name().lower() in ('pythonw.exe', 'python.exe')
                and bool(args) and Path(args[0]).resolve() == script)
    except (psutil.Error, OSError):
        return False


def stop_bound(pid, created, script, allowed, hwnd=0):
    """Wait for clean Qt shutdown. Limit the hung-process fallback to this instance."""
    try:
        proc = psutil.Process(pid)
        if not matches(proc, created, script):
            return not proc.is_running()
        if not allowed():return False
        if hwnd:
            import table_link
            # A closed HWND can already belong to another application.
            current = table_link.table_id()
            if current is not None:
                if current != (hwnd, pid, created):return False
                ctypes.windll.user32.PostMessageW(wintypes.HWND(hwnd), 0x10, 0, 0)
        until = time.monotonic() + GRACE
        while proc.is_running():
            if not allowed():
                return False
            if time.monotonic() >= until:
                if not matches(proc, created, script) or not allowed():
                    return False
                proc.terminate()
                proc.wait(timeout=8)
                break
            time.sleep(.15)
        return True
    except psutil.NoSuchProcess:
        return True
    except psutil.Error:
        return False


def resume_args(room, mode, cpu, background, english, token):
    args = ['--auto-' + mode, '--room', room, '--lang', 'en' if english else 'zh',
            '--resume', token.hex()]
    if cpu:
        args.append('--cpu')
    if background:
        args.append('--background')
    return args


def _rest_status(page, token, panel, until):
    """Publish a passive status for the periodic checker, never a startup flag."""
    path = LIVE / '自动状态.json'
    try:
        status = json.loads(path.read_text(encoding='utf-8-sig'))
        if (not isinstance(status, dict) or not status.get('resting')
                or (status.get('panel_pid'), status.get('panel_created')) != panel
                or status.get('enabled') or _RECORD.unpack(page[:])[0] != token):
            return
        status.update(time=time.strftime('%Y-%m-%d %H:%M:%S'), resting=bool(until),
                      break_until=until, resume_allowed=False, restarting=False,
                      status='休息中 · 按 F8 取消恢复' if until else '休息后自动恢复已取消')
        tmp = path.with_suffix('.%d.tmp' % os.getpid())
        tmp.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding='utf-8')
        if _RECORD.unpack(page[:])[0] == token:
            os.replace(tmp, path)
    except (OSError, ValueError, TypeError):
        pass


def wait_break(page, token, panel, background, english):
    """Start the hour only after both windows and the profile lock are gone."""
    import table_link
    wake = time.monotonic() + REST_SECONDS
    if _RECORD.unpack(page[:])[0] != token:
        return False
    page[:] = _RECORD.pack(token, wake, True, background, english)
    _rest_status(page, token, panel, wall_clock() + REST_SECONDS)
    next_probe = 0.
    while _RECORD.unpack(page[:])[0] == token:
        now = time.monotonic()
        stop = bool(ctypes.windll.user32.GetAsyncKeyState(0x77) & 0x8000)
        if now >= next_probe or now >= wake:
            stop = stop or bool(table_link.table_id()) or table_link._host_exists()
            next_probe = now + 1.
        if stop:
            _rest_status(page, token, panel, None)
            return False
        if now >= wake:
            return True
        time.sleep(min(.1, wake-now))
    return False


def supervise(page, token, panel, target, room, mode, cpu, *, rest=False):
    import table_link

    def read():
        return _RECORD.unpack(page[:])

    def valid():
        generation, deadline, _, _, _ = read()
        return (generation == token and 0 < deadline <= time.monotonic()
                and not ctypes.windll.user32.GetAsyncKeyState(0x77) & 0x8000)

    while True:
        generation, deadline, released, _, _ = read()
        if generation != token or deadline <= 0:
            return
        if ctypes.windll.user32.GetAsyncKeyState(0x77) & 0x8000:
            return STOP_KEY
        # A healthy GUI initiates the handoff after polling stop and progress.
        # An unresponsive GUI or crashed reader cannot disable this timer.
        if rest and not released and time.monotonic() >= deadline:
            return
        if time.monotonic() >= deadline + (0 if released else GRACE):
            break
        time.sleep(.1)
    if not valid() or table_link.table_id() not in (None, target):
        return
    if not stop_bound(*panel, PANEL, valid) or not valid():
        return
    current = table_link.table_id()
    if current:
        if current != target or not stop_bound(target[1], target[2], table_link.HOST,
                lambda: valid() and table_link.table_id() in (None, target), target[0]):
            return
    # The HWND can vanish before WebEngine releases the profile mutex.
    until = time.monotonic() + GRACE
    while table_link._host_exists():
        if not valid() or table_link.table_id() or time.monotonic() >= until:
            return
        time.sleep(.15)
    if not valid() or table_link.table_id():
        return
    _, _, _, background, english = read()
    if rest:
        if not wait_break(page, token, panel, background, english):
            return
        if not valid() or table_link.table_id() or table_link._host_exists():
            return
    new = launch(PANEL, *resume_args(room, mode, cpu, background, english, token))
    # Hold the page until the replacement consumes this exact generation.
    end = time.monotonic() + 45
    while new.poll() is None and read()[0] == token and time.monotonic() < end:
        time.sleep(.2)


def authorized(page, value):
    generation, deadline, _, _, _ = _RECORD.unpack(page[:])
    return (generation.hex() == value and 0 < deadline <= time.monotonic()
            and not ctypes.windll.user32.GetAsyncKeyState(0x77) & 0x8000)


if __name__ == '__main__':
    token, pid, created, hwnd, host, born, room, mode, cpu, *flags = sys.argv[1:]
    if flags not in ([], ['--rest']):
        raise SystemExit(2)
    target = (int(hwnd), int(host), float(born)) if int(hwnd) else None
    with channel() as page:
        if flags:
            if _RECORD.unpack(page[:])[0].hex()!=token:sys.exit(2)
            with _ready(token) as ready:ready[0]=1
        sys.exit(supervise(page, bytes.fromhex(token), (int(pid), float(created)), target,
                           room, mode, bool(int(cpu)), rest=bool(flags)))
