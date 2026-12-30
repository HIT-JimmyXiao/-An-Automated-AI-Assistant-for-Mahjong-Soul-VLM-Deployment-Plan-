"""Offline discard reconciliation. Indices and hand slots are zero-based.

A match compares the first target with the tile that appeared. It cannot
identify who played it. The elapsed time ends at a receipt or the next
corroborating snapshot, not at server acceptance.
"""
import argparse
from collections import Counter
import csv
from datetime import datetime
import json
from pathlib import Path
import sys


def load(path):
    """Keep unreadable lines as barriers, including an interrupted last write."""
    with Path(path).open(encoding='utf-8-sig', errors='replace') as stream:
        for line in stream:
            try:
                event = json.loads(line)
            except ValueError:
                event = None
            yield event if isinstance(event, dict) else {}


def _round(b):
    return tuple(b.get(k) for k in ('round', 'kyoku', 'honba', 'seat'))


def _cut(e):
    return (e.get('label') or '').startswith(('切', '立直切'))


def _slot(e):
    hand = (e.get('board') or {}).get('hand') or []
    tile = e.get('target')
    if 'slot' in e:
        i = e['slot']
        if type(i) is int and 0 <= i < len(hand) and hand[i] == tile:
            return i
        return None
    # Legacy logs lack the viewport. Only infer the unique first face on
    # the conventional full-width layout, including the raised position.
    point = e.get('point')
    if hand and hand[0] == tile and hand.count(tile) == 1 and point and len(point) == 2:
        x, y = point
        if y > 0 and .25 <= x/y <= .35:
            return 0
    return None


_RED = {'0m': '5m', '0p': '5p', '0s': '5s'}


def _same_river(a, b):
    # Keep this offline CLI independent of the game engine and its extensions.
    # Only existing river faces can flicker. A new discard must match exactly.
    return len(a) == len(b) and all(_RED.get(x, x) == _RED.get(y, y) for x, y in zip(a, b))


def _retry(e, f):
    a, b = e.get('board'), f.get('board')
    if not (a and b and _cut(e) and _cut(f) and _round(a) == _round(b)
            and a['left'] == b['left'] and a['hand'] == b['hand']
            and a['taken'][0] == b['taken'][0] and a['melds'][0] == b['melds'][0]
            and _same_river(a['rivers'][0], b['rivers'][0])):
        return False
    if e.get('target') == f.get('target'):
        return True
    # A changed target needs stronger evidence of the very same turn.
    return (None not in _round(a) and a['kyoku'] and a['left'] >= 0
            and e.get('target') in a['hand'] and f.get('target') in a['hand']
            and e['label'].startswith('立直') == f['label'].startswith('立直')
            and not a.get('missing') and not b.get('missing')
            and all(a.get(k) == b.get(k) for k in ('indicators', 'riichi', 'incoming',
                    'melds', 'taken', 'ankans', 'banned', 'prompts'))
            and len(a['rivers']) == len(b['rivers']) == 4
            and all(_same_river(r, s) for r, s in zip(a['rivers'][1:], b['rivers'][1:])))


def _groups(events):
    # The receipt belongs to one sent ID. A retry may replace a pending ID
    # even when brief recognition jitter resets the attempt counter to zero.
    groups = []
    for i, e in enumerate(events):
        if e.get('event') == 'observed':
            if groups:
                prev = groups[-1][-1][1]
                if (e.get('id') and e['id'] == prev.get('id')
                        and e.get('label') == prev.get('label')):
                    groups[-1][-1][2] = (i, e)
            continue
        if e.get('event') != 'sent':
            e = {}
        previous = groups[-1][-1] if groups else None
        if (not previous or (previous[2] and previous[2][1].get('discard'))
                or not _retry(previous[1], e)):
            groups.append([])
        groups[-1].append([i, e, None])
    return groups


def _removed(e, f):
    """Infer one lost tile independently of the river and proposed action."""
    a, b = e.get('board'), f.get('board')
    if (not a or not b or not a.get('kyoku') or None in _round(a)
            or _round(a) != _round(b) or not 0 <= b['left'] <= a['left']
            or a.get('missing') or b.get('missing') or not a.get('indicators')
            or b['indicators'][:len(a['indicators'])] != a['indicators']
            or a['taken'][0] != b['taken'][0]):
        return None
    before = Counter(a['hand'])
    if _cut(e):
        if a['melds'][0] != b['melds'][0]:
            return None
    elif e['label'].startswith(('吃', '碰')):
        source = a.get('incoming')
        if source not in (1, 2, 3) or not a['rivers'][source]:
            return None
        offer = a['rivers'][source][-1]
        def groups(board):
            return Counter(tuple(sorted(g)) for g in board['melds'][0])
        added = groups(b) - groups(a)
        if sum(added.values()) != 1 or groups(a) - groups(b):
            return None
        meld = next(iter(added))
        if len(meld) != 3 or offer not in meld:
            return None
        before[offer] += 1
        before.subtract(meld)
        if min(before.values()) < 0:
            return None
    else:
        return None
    # A fresh draw is shown separately at the right. No sorting or grouping
    # of red fives with regular fives is allowed when accounting for a cut.
    hand = b['hand']
    if len(hand) % 3 == 2 and b['left'] < a['left']:
        hand = hand[:-1]
    after = Counter(hand)
    diff = before - after
    if not after - before and sum(diff.values()) == 1:
        return next(iter(diff))
    return None


def _later(groups):
    """Only corroborate a loss with the exact extension of our own river."""
    evidence = {}
    shots = [g[0][1] for g in groups]
    for i, (e, f) in enumerate(zip(shots, shots[1:])):
        tile = _removed(e, f)
        if not tile:
            continue
        old, new = (s['board']['rivers'][0] for s in (e, f))
        if new[-1:] == [tile] and _same_river(old, new[:-1]):
            evidence[i] = (tile, groups[i+1][0])
        elif (_same_river(old, new) and _cut(e) and _cut(f) and i+2 < len(groups)):
            # One stale river may catch up at the following draw. Verify
            # both hand transitions and both new faces in temporal order.
            g = shots[i+2]
            second = _removed(f, g)
            if not second:
                continue
            river = g['board']['rivers'][0]
            if river[-2:] == [tile, second] and _same_river(old, river[:-2]):
                evidence[i] = (tile, groups[i+2][0])
                evidence[i+1] = (second, groups[i+2][0])
    return evidence


def _elapsed(start, end):
    try:
        dt = datetime.fromisoformat(end['time']) - datetime.fromisoformat(start['time'])
        if dt.total_seconds() >= 0:
            return round(dt.total_seconds(), 3)
    except (KeyError, TypeError, ValueError):
        pass
    return None


def audit(events):
    """Return one row per discard turn and any evidenced unlogged post-call cut."""
    groups = _groups(events)
    later = _later(groups)
    rows = []
    for i, group in enumerate(groups):
        start, first, _ = group[0]
        end, last, receipt = group[-1]
        b = first.get('board') or {}
        target = first.get('target')
        proof, observed = receipt or (None, {})
        discard = observed.get('discard')
        slot = None
        switches = 0
        if _cut(first):
            targets = [e.get('target') for _, e, _ in group]
            switches = sum(a != b for a, b in zip(targets, targets[1:]))
            slots = {_slot(e) for _, e, _ in group if e.get('target') == target}
            if len(slots) == 1:
                slot = slots.pop()
            # The receipt describes the last click. Score the whole turn
            # against the first choice even when a later click changed it.
            if (target and discard and observed.get('target') == last.get('target')
                    and observed.get('matches') is (last.get('target') == discard)):
                status = 'confirmed' if discard == target else 'mismatch'
            elif i in later and target:
                discard, (proof, observed, _) = later[i]
                status = 'later_match' if discard == target else 'later_mismatch'
            else:
                status, discard = 'unknown', None
        elif i in later:
            status = 'call_gap'
            discard, (proof, observed, _) = later[i]
            target = next((c.get('discard') for c in first.get('options', [])
                           if c.get('label') == first['label']), None)
        else:
            continue
        rows.append(dict(start=start, end=end, time=first.get('time'), round=b.get('round'),
                         kyoku=b.get('kyoku'), honba=b.get('honba'), seat=b.get('seat'),
                         left=b.get('left'), label=first['label'], target=target, slot=slot,
                         attempts=0 if status == 'call_gap' else len(group), discard=discard,
                         status=status, evidence=proof, elapsed_s=_elapsed(first, observed),
                         target_switches=switches, last_target=last.get('target')))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('journal', type=Path)
    parser.add_argument('--left', action='store_true', help='Only first-slot cuts')
    parser.add_argument('--issues', action='store_true', help='Only unresolved cuts, differences, target switches and gaps')
    parser.add_argument('--csv', type=Path, help='Save a new UTF-8 CSV instead of printing TSV')
    args = parser.parse_args()
    rows = [r for r in audit(load(args.journal)) if (not args.left or r['slot'] == 0)
            and (not args.issues or r['target_switches'] or r['status'] not in ('confirmed', 'later_match'))]
    if not rows:
        return
    def write(stream, delimiter):
        table = csv.DictWriter(stream, fieldnames=list(rows[0]), delimiter=delimiter)
        table.writeheader()
        table.writerows(rows)
    if args.csv:
        with args.csv.open('x', encoding='utf-8-sig', newline='') as stream:
            write(stream, ',')
    else:
        write(sys.stdout, '\t')


if __name__ == '__main__':
    main()
