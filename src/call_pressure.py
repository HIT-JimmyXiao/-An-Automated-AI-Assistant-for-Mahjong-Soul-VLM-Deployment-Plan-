"""Race pressure and exposure to further calls from players already open.

These are bounded policy features, independent of the immediate ron loss.
They describe observed tempo and possible calls, not calibrated win rates.
"""
from math import comb

from defense import _flush, _yakuhai
from engine import INDEX
from rival_model import _inventory


def _opportunity(stock, pool, hidden, i, can_chi):
    """P(pair or triplet), P(chi material without pair) in a random hidden hand.

    The offered tile is ours and already absent from stock. A triplet also
    allows pon, so do not count a possible open kan a second time.
    """
    if hidden < 2:
        return 0., 0.
    total = comb(pool, hidden)
    n = stock[i]

    def miss(k):
        # Hands containing at most one matching tile and none of k other
        # copies. The excluded faces are distinct from the offered face.
        size = pool - n - k
        return comb(size, hidden) + n * comb(size, hidden - 1)

    pon = total - miss(0)
    if not can_chi or i >= 27:
        return pon / total, 0.

    def both(x, y, absent=0):
        if not x or not y:
            return 0
        return miss(absent) - miss(absent+x) - miss(absent+y) + miss(absent+x+y)

    # An offer X can complete ABX, BXC or XCD. Count B+C first. Then
    # A+B without C and C+D without B are disjoint, even at suit edges.
    a, b, c, d = (stock[i+j] if 0 <= i % 9 + j < 9 else 0 for j in (-2, -1, 1, 2))
    chi = both(b, c) + both(a, b, c) + both(c, d, b)
    return pon / total, chi / total


def pressure(board, stock):
    """Return 0..1 pace, per-rival evidence and 34 relative call exposures.

    Pace increases with the number and frequency of exposed calls. Feed
    combines the chance of holding the material with a willingness prior.
    It is for close choices only. Neither value is a payment or a ron risk.
    """
    stock = _inventory(stock)
    pool = sum(stock)
    feed = [0.] * 34
    pace = 0.
    players = []
    for p in (1, 2, 3):
        groups = board.melds[p]
        calls = [g for g in groups if len(g) != 4 or g[0] not in board.ankans[p]]
        count = len(calls)
        row = dict(player=p, calls=count, recent=False, pace=0.)
        players.append(row)
        if not count or board.riichi[p] or board.left == 0:
            continue
        discards = [INDEX[t] for t in board.rivers[p] + board.taken[p]]
        river = set(discards)
        suit, signal, mixed = _flush(groups, discards)
        recent = any(e.get('player') == p and e.get('op') in ('吃', '碰', '杠', '加杠')
                     for e in board.events)
        turns = max(count, len(discards),
                    (70-board.left)/4 if board.left >= 0 else 0)
        # The event marks recency only. It does not count another exposed
        # set on top of the meld, including a pon upgraded to a kan.
        speed = (0., .20, .42, .64, .78)[count] + .08 * count / turns + .04 * recent
        row.update(recent=recent, pace=speed)
        pace += (1. - pace) * speed

        hidden = min(pool, 13 - 3 * len(groups))
        if hidden < 2:
            continue
        triplets = count >= 2 and all(INDEX[g[0]] == INDEX[g[1]] for g in groups)
        for i in range(34):
            pon, chi = _opportunity(stock, pool, hidden, i, p == 1)
            if triplets:
                chi *= .45
            want = (.42 + .48 * speed) * (1. + .18 * _yakuhai(i, (board.seat+p) % 4, board.round))
            if signal:
                if i < 27:
                    want *= 1. + (.5 if i // 9 == suit else -.8) * signal
                elif mixed:
                    want *= 1. + .2 * signal
            if i in river:
                want *= .45  # A weak negative cue, never a furiten ban on calls.
            feed[i] += (1. - feed[i]) * (pon + chi) * min(1., want)
    return dict(pace=pace, players=players, feed=feed)
