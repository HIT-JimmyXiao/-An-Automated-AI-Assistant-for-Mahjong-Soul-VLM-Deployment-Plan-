"""Marginal hidden-dora payout for a declaration made on this discard."""
from collections import defaultdict
from dataclasses import replace
from functools import lru_cache
from math import comb

from engine import INDEX, TILES, bump, counts, dora, score_win

_DORA = tuple(INDEX[dora(t)] for t in TILES)


@lru_cache(maxsize=512)
def _outcomes(stock, complete, win, count):
    """Conditional (probability, representative indicators) for each positive han.

    After reserving one winning copy, group the remaining physical indicators
    by the bonus each would give this exact completed hand. A group of size m
    contributes C(m, j) ways to choose j copies without replacement. Equal
    bonus totals have identical payouts, so only one real tuple needs scoring.
    """
    groups = defaultdict(list)
    for face, copies in enumerate(stock):
        available = copies - int(face == win)
        if available:
            groups[complete[_DORA[face]]].extend([TILES[face]] * available)
    states = {(0, 0): (1, ())}
    for gain, tiles in groups.items():
        next_states = {}
        for (used, han), (ways, example) in states.items():
            for take in range(min(count - used, len(tiles)) + 1):
                key = used + take, han + take * gain
                extra = ways * comb(len(tiles), take)
                if key in next_states:
                    old, rep = next_states[key]
                    next_states[key] = old + extra, rep
                else:
                    next_states[key] = extra, example + tuple(tiles[:take])
        states = next_states
    total = comb(sum(stock) - 1, count)
    return tuple((ways / total, example) for (used, han), (ways, example) in states.items()
                 if used == count and han)


def ura_gain(b, hand, stock, reds, rows, bonus, survive, pre, ron):
    """Unconditional extra gross EV under the immediate-riichi tenpai hazards.

    The caller supplies the declared board and the legal waits from stage.
    Hidden indicators change the payment, never the release rate or legality.
    """
    if not b.riichi[0] or b.open_hand() or b.missing or not b.indicators:
        return 0.
    from offense import _rates, _release, _variants
    stock = tuple(map(int, stock))
    pool, count = sum(stock), len(b.indicators)
    if pool <= count:
        return 0.
    ts, _, rs, _ = _rates(rows, bonus, ron)
    # Factor out the common, survival-weighted opportunities once per wait set.
    alive, draw_mass, ron_mass = 1., 0., 0.
    for k, cont in enumerate(survive):
        draw = (k - pre) % 4 == 0
        if draw:
            draw_mass += alive / pool
        else:
            ron_mass += alive / pool
        alive *= cont * (1 - (ts if draw else rs) / pool)
    held = tuple(counts(hand + sum(b.melds[0], [])))
    gain = 0.
    for i, n, tsumo, offered in rows:
        if not n or not stock[i]:
            continue
        weights = ((True, draw_mass if tsumo else 0.),
                   (False, ron_mass * _release(i, bonus) if ron and offered else 0.))
        outcomes = _outcomes(stock, bump(held, i, 1), i, count)
        boards = [(p, replace(b, indicators=b.indicators + list(extra))) for p, extra in outcomes]
        for tile, copies in _variants(i, stock, reds):
            for draw, weight in weights:
                if not weight:
                    continue
                base = score_win(b, hand, tile, draw, True)
                if base:
                    gain += copies * weight * sum(
                        p * (score_win(pos, hand, tile, draw, True) - base) for p, pos in boards)
    return gain
