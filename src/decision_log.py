"""Local action audit. Write only on an actual send and its screen receipt."""
from collections import deque
from datetime import datetime
import json
from math import isfinite
from numbers import Integral, Real
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from uuid import uuid4

from engine import INDEX, title, same_river_faces
from paths import LIVE


_BOARD = ('hand', 'rivers', 'melds', 'indicators', 'riichi', 'taken', 'history',
          'seat', 'round', 'kyoku', 'scores', 'left', 'ankans', 'incoming',
          'prompts', 'banned', 'missing', 'honba', 'sticks')
_OPTION = ('label', 'action', 'discard', 'shanten', 'ukeire', 'ron', 'furiten',
           'projected_win', 'win2', 'ready2', 'ev', 'long_ev', 'ura_ev', 'utility',
           'attack', 'win_preference', 'draw_bonus', 'deal_loss', 'risk_weight', 'deposit',
           'shape_adjustment', 'wind_adjustment', 'wind_reason',
           'tempo_bonus', 'win_bonus', 'tenpai_bonus', 'riichi_bonus', 'call_bonus',
           'feed_penalty', 'tempo_limit', 'call_pace', 'call_exposure')
_SEARCH = ('device', 'trials', 'samples', 'depth', 'branches', 'policies',
           'flush_policies', 'free_mib', 'reserve_mib', 'mib', 'ms')
_TIMING = ('capture_ms', 'read_ms', 'analysis_ms', 'source_analysis_ms',
           'cache_hit', 'frame_ms', 'stable_ms')
_TILES = {title(t): t for t in INDEX}
_FILE_LOCK = Lock()


def _now():
    return datetime.now().astimezone().isoformat(timespec='milliseconds')


def _scalar(value):
    if isinstance(value, (str, bool)) or value is None:
        return value
    if isinstance(value, Integral):
        return int(value)
    if isinstance(value, Real) and isfinite(value):
        return round(float(value), 4)
    return None


def _fields(data, keys):
    return {k: _scalar(data[k]) for k in keys if k in data}


def _snapshot(board):
    if board is None or board.check() or board.warnings:
        return None
    public = board.public()
    # Only typed game state, never view attributes, arbitrary text notes,
    # account details, image buffers, error traces, or the entire report.
    return {k: public[k] for k in _BOARD if k in public}


def _target(label, options):
    # A call labelled 碰… → 切… only clicks the call. The post-call discard
    # gets a separate decision, so that proposed tile is not a sent target.
    for prefix in ('切', '立直切'):
        if label.startswith(prefix):
            tile = label[len(prefix):]
            return tile if tile in INDEX else _TILES.get(tile)
    if label.startswith('立直'):
        return next((c['discard'] for c in options if c.get('label') == label
                     and c.get('discard') in INDEX), None)
    return None


def _baseline(board, snapshot):
    if not snapshot or not snapshot['kyoku'] or snapshot['missing']:
        return None
    if any('待校对' in note or '自家牌河' in note or '自家第' in note for note in board.notes):
        return None
    # Freeze just the comparison fields. Board instances can change in place.
    return (snapshot['round'], snapshot['kyoku'], snapshot['seat'], snapshot['honba'],
            snapshot['left'], tuple(snapshot['rivers'][0]), tuple(snapshot['taken'][0]),
            tuple(snapshot['indicators']))


def _observed_tile(before, current):
    after = _baseline(current, _snapshot(current))
    if before is None or after is None or before[:4] != after[:4]:
        return None
    left, old, taken, indicators = before[4:]
    now, river, removed, visible = after[4:]
    if left >= 0 and now > left:
        return None
    if removed != taken or visible[:len(indicators)] != indicators:
        return None
    if len(river) != len(old) + 1 or not same_river_faces(old, river[:-1]):
        return None
    return river[-1] if river[-1] in INDEX else None


class DecisionLog:
    """Trim the local history when it exceeds the configured size by 10%.

    The caller has a single outstanding receipt. A retry supersedes its old
    pending ID. A change of screen alone never proves a specific discard.
    Both methods are best-effort and do not propagate logging failures.
    """
    def __init__(self, folder=None, *, keep=200):
        root = Path(folder) if folder is not None else LIVE
        self.path = root / '自动决策.jsonl'
        self._size = None
        self._lines = 0
        self._pending = None
        self._keep = max(20,int(keep))
        self._blocks = {}
        self.last_verified = ''

    def blocked(self, code):
        """Count retry vetoes without saving frame contents or exception text."""
        if self._pending and code in ('hand','panel','turn','slot','river','stale','animation','prompt'):
            self._blocks[code] = self._blocks.get(code,0)+1

    def _append(self, row):
        data = (json.dumps(row, ensure_ascii=False, separators=(',', ':'),
                           allow_nan=False, default=_scalar) + '\n').encode('utf-8')
        with _FILE_LOCK:
            self.path.parent.mkdir(exist_ok=True, parents=True)
            with self.path.open('a+b') as stream:
                if stream.tell() != self._size:
                    stream.seek(0)
                    self._lines = sum(1 for _ in stream)
                    if self._lines:
                        stream.seek(-1, os.SEEK_END)
                    if self._lines and stream.read(1) != b'\n':
                        stream.write(b'\n')
                stream.write(data)
                self._size = stream.tell()
                self._lines += 1
            if self._lines >= self._keep+self._keep//10:
                try:
                    self._compact()
                except OSError:
                    # The append already succeeded. Retry on the next event.
                    pass

    def _compact(self):
        with self.path.open('rb') as src:
            tail = deque(src, maxlen=self._keep)
        # Closing both handles before the replace also works on Windows.
        tmp = NamedTemporaryFile(mode='wb', dir=self.path.parent, prefix='.decision-', delete=False)
        try:
            with tmp:
                tmp.writelines(tail)
                size = tmp.tell()
            os.replace(tmp.name, self.path)
            self._size, self._lines = size, len(tail)
        except Exception:
            # Only the one temporary file created by this call can be removed.
            Path(tmp.name).unlink(missing_ok=True)
            raise

    def menu(self,label,room,attempt):
        """Record a menu dispatch separately from tile and prompt receipts."""
        try:
            self._append(dict(event='menu',time=_now(),label=label,room=room,attempt=int(attempt)))
        except (OSError,ValueError,TypeError):
            pass

    def sent(self, b, report, label, point, attempt, *, slot=None):
        """Record a successful send. attempt is the retry count (first send 0)."""
        prior, self._pending = self._pending, None
        blocks, self._blocks = self._blocks, {}
        try:
            report = report or {}
            state = _snapshot(b)
            options = [_fields(c, _OPTION) for c in (report.get('options') or [])[:14]]
            best = report.get('best') or {}
            target = _target(label, options)
            ident = uuid4().hex
            row = dict(event='sent', id=ident, time=_now(), board=state, label=label,
                       point=[int(point[0]), int(point[1])], attempt=int(attempt),
                       target=target, best=best.get('label') or ('自摸' if report.get('win') else None),
                       options=options, search=_fields(report.get('search') or {}, _SEARCH),
                       timing=_fields(report.get('timing') or {}, _TIMING))
            if (label.startswith(('切','立直切')) and state and isinstance(slot,Integral)
                    and 0<=slot<len(state['hand']) and state['hand'][slot]==target):
                row['slot']=int(slot)
            if prior and blocks:
                row['prior_id'],row['prior_blocks']=prior[0],blocks
            self._append(row)
            self._pending = (ident, label, target, _baseline(b, state))
            return ident
        except Exception:
            return None

    def observed(self, label, current):
        """Append the one visible river extension, if independently confirmed."""
        pending = self._pending
        if pending is None or label != pending[1]:
            return None
        self._pending = None
        blocks, self._blocks = self._blocks, {}
        try:
            ident, _, target, before = pending
            discard = _observed_tile(before, current)
            match = (discard == target) if discard and target else None
            status = '未核对' if match is None else '一致' if match else '不一致'
            timestamp=_now()
            if match is True:self.last_verified=timestamp
            row = dict(event='observed', id=ident, time=timestamp, label=label,
                       target=target, discard=discard, matches=match, status=status)
            if blocks:row['blocks']=blocks
            if label.startswith('立直'):
                # A matching tile alone cannot prove the declaration took.
                row['riichi_visible'] = bool(current.riichi[0]) if discard else None
            self._append(row)
            return ident
        except Exception:
            return None
