"""Per-rival tile release weights for ron opportunities.

These are bounded behavioral heuristics, not probabilities fitted to replays.
Rows correspond to Board players 1, 2, 3. A value of 1 means blind tsumogiri
conditional on drawing that face and the hand continuing. The caller supplies
the physical draw probability once, separately. There is no row normalization.

Only the observable board and the observer's inventory enter the model. An
opponent's hand is marginalized as a random subset of the unseen stock. The
opponent does not get to inspect the observer's actual private tiles.
"""
from collections import Counter

import numpy as np

from defense import _flush, _yakuhai
from engine import INDEX, TILES, dora


def _inventory(stock):
    if len(stock) != 34:
        raise ValueError('stock must contain 34 remaining tile counts')
    if isinstance(stock[0], dict):
        if any(row['tile'] != t for row, t in zip(stock, TILES)):
            raise ValueError('Board.stock() rows must follow TILES order')
        stock = [row['left'] for row in stock]
    a = np.asarray(stock)
    if (a.shape != (34,) or a.dtype.kind not in 'iuf' or not np.all((0 <= a) & (a <= 4))
            or not np.all(a == np.floor(a))):
        raise ValueError('stock must contain 34 integers between 0 and 4')
    return a.astype(np.int32, copy=False).tolist()


def _match_chances(pool, hidden):
    """P(at least one matching tile already held | one specified copy drawn).

    For n copies in the stock, the n-1 other copies are distributed over
    pool-1 slots, of which hidden belong to this rival. The product below is
    C(pool-1-hidden, n-1)/C(pool-1, n-1) for missing all of them.
    """
    hidden = min(hidden, max(0, pool - 1))
    out = [0., 0.]
    miss = 1.
    for n in range(2, 5):
        slots = pool - n + 1
        if slots > 0:
            miss *= max(0., 1. - hidden / slots)
        out.append(1. - miss)
    return out


def release_table(board, stock):
    """Return a C-contiguous float32[3,34] matrix in TILES order.

    stock may be a 34-vector or Board.stock(). For a wait set W, use
    sum(stock[i] * release[p-1,i] for i in W) / sum(stock) for a single
    rival opportunity, subject to yaku, furiten and survival checks. A face
    with no copies left contributes zero through stock, not through this table.
    """
    # Local import permits offense to use this table for its CPU forecasts.
    from offense import _release

    left = _inventory(stock)
    pool = sum(left)
    bonus = Counter(INDEX[dora(t)] for t in board.indicators)
    base = [_release(i, bonus) for i in range(34)]
    # The 34-face representation merges normal and red fives. Average the
    # same retention penalty as one dora over the one possible unseen red.
    visible = set(board.visible())
    for red in ('0m', '0p', '0s'):
        i = INDEX[red]
        if red not in visible and left[i]:
            base[i] *= 1. - .45 / left[i]
    for i, n in bonus.items():
        base[i] *= .8 ** (n - 1)
    discarded = [[INDEX[t] for t in board.rivers[p] + board.taken[p] if t in INDEX]
                 for p in range(4)]
    rivers = [set(row) for row in discarded]
    declared = [p for p in range(4) if board.riichi[p]]
    out = np.ones((3, 34), dtype=np.float32)
    for p in (1, 2, 3):
        if board.riichi[p]:
            # Conditional on no win, no abortive draw and no legal kan.
            continue
        groups = board.melds[p]
        seat = (board.seat + p) % 4
        suit, signal, mixed = _flush(groups, discarded[p])
        match = _match_chances(pool, 13 - 3 * len(groups))
        for i, prior in enumerate(base):
            w = prior
            if i >= 27:
                han = _yakuhai(i, seat, board.round)
                if han:
                    # A live honor is more attractive when a hidden mate is
                    # plausible. A double wind is worth an additional han.
                    pair = min(1., match[left[i]] / .30)
                    w *= 1. - (.25 + .16 * (han - 1)) * (.20 + .80 * pair)
            if signal:
                if i // 9 == suit:
                    w *= 1. - .65 * signal
                elif i < 27:
                    w *= 1. + .48 * signal
                elif mixed:
                    w *= 1. - .20 * signal
                # Without an exposed honor the distinction between honitsu
                # and chinitsu is weak. Do not force the honor either way.
            if i in rivers[p]:
                # Genbutsu against p rules out p's ron, not p discarding it.
                # A previous discard is weak evidence that p needs it less.
                w += .09 * max(0., 1. - w)
            if declared:
                # Against another player's riichi a non-declarer has an
                # incentive to prefer safe tiles, even from a valuable group.
                safe = sum(i in rivers[q] for q in declared) / len(declared)
                w *= .84 + .34 * safe
            out[p - 1, i] = min(.98, max(.04, w))
    return out
