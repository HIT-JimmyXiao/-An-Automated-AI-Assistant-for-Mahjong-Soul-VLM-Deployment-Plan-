"""One scheduled inspection. Recovery requires --recover and a live autoplay intent."""
import argparse
import ctypes
from ctypes import wintypes
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time

import psutil

from paths import LIVE, SRC
import stall_guard as sg
import table_link

STALL = 300
STALE = 90
from play_cycle import ROOMS as ROOM, MODES as MODE, OPTIONS


def logon_id():
    """Opaque login identity shared by processes in this Windows desktop session."""
    try:
        kernel, adv = ctypes.windll.kernel32, ctypes.windll.advapi32
        session, token = wintypes.DWORD(), wintypes.HANDLE()
        if not kernel.ProcessIdToSessionId(os.getpid(), ctypes.byref(session)) or not session.value:
            return ''
        if not adv.OpenProcessToken(wintypes.HANDLE(-1), 8, ctypes.byref(token)):
            return ''
        try:
            # TOKEN_STATISTICS starts with the token LUID and the logon LUID.
            info, used = ctypes.create_string_buffer(128), wintypes.DWORD()
            if not adv.GetTokenInformation(token, 10, info, len(info), ctypes.byref(used)) or used.value < 16:
                return ''
            return hashlib.sha256(info.raw[8:16] + bytes(session)).hexdigest()
        finally:
            kernel.CloseHandle(token)
    except (OSError, AttributeError, TypeError, ValueError):
        return ''


def snapshot():
    try:
        state = json.loads((LIVE / '自动状态.json').read_text(encoding='utf-8-sig'))
        if isinstance(state, dict):
            return state
    except (OSError, ValueError):
        pass
    return {}


def positive(x):
    return type(x) in (int, float) and math.isfinite(x) and x > 0


def gate(s, now):
    if s.get('resting') or s.get('break_pending'):
        return 'resting'
    if s.get('restarting'):
        return 'handoff'
    if (s.get('resume_allowed') is not True or s.get('finish_after') is not False
            or not (s.get('enabled') is True or s.get('watchdog_waiting') is True)):
        return 'inactive'
    if not s.get('logon_id') or s['logon_id'] != logon_id():
        return 'different_login'
    if ((s.get('room'), s.get('mode')) not in OPTIONS
            or s.get('language') not in ('zh','en')
            or any(type(s.get(k)) is not bool for k in ('background','cpu'))
            or type(s.get('panel_pid')) is not int or s['panel_pid'] <= 0
            or type(s.get('watchdog_pid')) is not int or s['watchdog_pid'] < 0
            or not all(positive(s.get(k)) for k in
                       ('panel_created','heartbeat_epoch','verified_progress_epoch'))):
        return 'invalid_state'
    target = s.get('target')
    if target is None:
        if not s.get('watchdog_waiting'):
            return 'invalid_state'
    elif not (isinstance(target, list) and len(target)==3 and positive(target[2])
              and all(type(v) is int and v > 0 for v in target[:2])):
        return 'invalid_state'
    if (s['panel_created'] < psutil.boot_time() - 2 or s['heartbeat_epoch'] > now+2
            or s['verified_progress_epoch'] > now+2):
        return 'invalid_time'
    if now - s['panel_created'] < STALL:
        return 'starting'
    if now - s['verified_progress_epoch'] < STALL:
        return 'recent_progress'
    if ctypes.windll.user32.GetAsyncKeyState(0x77) & 0x8000:
        return 'stop_key'
    return ''


def present(pid, created, script):
    """A reused or inaccessible PID is ambiguous. Never stop it or assume it died."""
    if not pid:
        return False
    try:
        p = psutil.Process(pid)
        if not sg.matches(p, created if created else p.create_time(), script):
            raise RuntimeError('identity_changed')
        return True
    except psutil.NoSuchProcess:
        return False


def context(s):
    target = tuple(s['target']) if s.get('target') else None
    current = table_link.table_id()
    if current is not None and current != target:
        raise RuntimeError('table_changed')
    panel = present(s['panel_pid'], s['panel_created'], sg.PANEL)
    guard = present(s['watchdog_pid'], None, SRC/'stall_guard.py')
    return panel, guard


def unchanged(s):
    fresh = snapshot()
    keys = ('panel_pid','panel_created','verified_progress_epoch','watchdog_pid','target',
            'room','mode','language','background','cpu')
    return not gate(fresh, time.time()) and all(s.get(k)==fresh.get(k) for k in keys)


def request(s):
    msg = {k:s[k] for k in ('panel_pid','panel_created','verified_progress_epoch')}
    msg['requested_at'] = time.time()
    path = LIVE / 'watch_request.json'
    tmp = path.with_suffix('.%d.tmp' % os.getpid())
    tmp.write_text(json.dumps(msg), encoding='utf-8')
    os.replace(tmp, path)


def relaunch(s):
    """Only when the panel and guard both exited. Reuse the normal guarded handoff."""
    target = tuple(s['target']) if s.get('target') else None
    with sg.channel() as page:
        # Another owner can exist before it publishes the first status file.
        if any(page[:]) or not unchanged(s) or any(context(s)):
            return 'state_changed'
        if not table_link.table_id() and table_link._host_exists():
            return 'table_transition'
        prefix = Path(sys.prefix)
        plugins = prefix / 'Library' / 'plugins'
        if plugins.is_dir():
            os.environ['PATH'] = os.pathsep.join(map(str, (
                prefix, prefix/'Library'/'bin', prefix/'DLLs', os.environ.get('PATH',''))))
            os.environ['QT_PLUGIN_PATH'] = str(plugins)
            os.environ['QT_QPA_PLATFORM_PLUGIN_PATH'] = str(plugins/'platforms')
        os.environ['PYTHONUTF8'] = '1'
        token = os.urandom(16)
        page[:] = sg._RECORD.pack(token, time.monotonic(), True,
                                  s['background'], s['language']=='en')
        sg.supervise(page, token, (s['panel_pid'], s['panel_created']), target,
                     ROOM[s['room']], MODE[s['mode']], s['cpu'])
    for _ in range(30):
        fresh = snapshot()
        if (fresh.get('panel_created',0)>s['panel_created'] and fresh.get('resume_allowed')
                and fresh.get('logon_id') == s['logon_id']):
            return 'restart_started'
        time.sleep(.2)
    return 'restart_unconfirmed'


def check(recover=False):
    s = snapshot()
    now = time.time()
    reason = gate(s, now)
    if reason:
        return {'status': reason}
    info = {'idle_s': int(now-s['verified_progress_epoch'])}
    panel, guard = context(s)
    if not recover:
        return dict(info, status='no_progress', panel=panel, guard=guard)
    if not unchanged(s) or context(s)!=(panel, guard):
        return dict(info, status='state_changed')
    if panel:
        request(s)
        if now-s['heartbeat_epoch'] < STALE:
            return dict(info, status='restart_requested')
    if guard:
        return dict(info, status='existing_guard', wait_s=max(0, sg.TIMEOUT+sg.GRACE-info['idle_s']))
    if panel:
        return dict(info, status='request_pending')
    return dict(info, status=relaunch(s))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--recover', action='store_true')
    recover = parser.parse_args().recover
    try:
        out = check(recover)
    except (OSError, RuntimeError, psutil.Error, ValueError, TypeError, OverflowError) as exc:
        out = {'status': 'check_failed', 'error': type(exc).__name__}
    line = json.dumps(dict(at=time.strftime('%Y-%m-%d %H:%M:%S'), **out), separators=(',',':'))
    print(line)
    if recover:
        LIVE.mkdir(exist_ok=True)
        with (LIVE / 'watch_check.jsonl').open('a', encoding='utf-8') as log:
            log.write(line+'\n')
    return int(out['status'] in ('check_failed','restart_unconfirmed'))


if __name__ == '__main__':
    sys.exit(main())
