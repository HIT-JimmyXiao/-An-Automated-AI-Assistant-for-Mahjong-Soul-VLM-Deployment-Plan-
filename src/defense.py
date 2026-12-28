"""Immediate ron risk from public information. Heuristic priors, not fitted rates.

The conditional wait weights refer to a *particular discarded face*. They
do not form a probability distribution over tile types (multi-sided waits).
"""
from collections import Counter
from math import sqrt
from engine import INDEX, dora


def _yakuhai(i, seat, round_wind):
    return int(i >= 31) + int(i == 27 + seat) + int(i == 27 + round_wind)


def _flush(groups, discards):
    """Suit, strength of the evidence, and whether an honor set forces honitsu."""
    exposed = [INDEX[g[0]] // 9 for g in groups]
    suits = set(exposed) - {3}
    if len(suits) > 1:
        return None, 0., False
    river = Counter(i // 9 for i in discards if i < 27)
    suit = next(iter(suits)) if suits else min(range(3), key=lambda s: river[s])
    off = sum(river.values()) - river[suit]
    honors = 3 in exposed
    shown = exposed.count(suit)
    if not shown:
        # Avoid reading an ordinary sparse river as a concealed flush.
        if off < 8 or river[suit] or min(river[s] for s in range(3) if s != suit) < 2:
            return None, 0., False
        return suit, min(.42, .24 + .03 * (off - 8)), honors
    # A single chi with no other evidence is commonplace. Two or more sets
    # in one suit plus early discards in the other suits matter much more.
    strength = (0., 0., .57, .81, .91)[shown] + .08 * honors
    strength += min(.55, .055 * max(0, off - int(shown == 1))) - .11 * river[suit]
    return suit, min(.96, max(0., strength)), honors


def _wait(i, river, unseen, seat, round_wind, sets):
    """Approximate P(tile is a winning face | tenpai) before suit evidence."""
    if not unseen[i] and (sets == 4 or (sets and i >= 27)):
        return 0., '绝张'
    if sets == 4:
        # Only a pair can be missing, so a wall or suji has no relevance.
        return .011 * unseen[i], '单骑'
    if i >= 27:
        n = unseen[i]
        # A last visible copy can still complete kokushi against a closed hand.
        prob = (.0003, .016, .042, .067, .073)[n]
        value = _yakuhai(i, seat, round_wind)
        return prob * (1 + .14 * value), ('役牌' if value else '字牌') + '余' + str(n)
    v = i % 9
    prob = (.047, .066, .083, .093, .098, .093, .083, .066, .047)[v]
    sides = [i + j for j in (-3, 3) if 0 <= v + j < 9]
    suji = sum(x in river for x in sides)
    prob *= .5 if suji == len(sides) else .8 if suji else 1.
    why = '筋' if suji == len(sides) else '半筋' if suji else '无筋'
    # Include the inside wait as well as both possible consecutive pairs.
    paths = [(i+a, i+c) for a,c in ((-2,-1), (-1,1), (1,2)) if 0 <= v+a and v+c < 9]
    blocked = sum(not unseen[a] or not unseen[c] for a,c in paths)
    if blocked:
        prob *= 1 - .67 * blocked / len(paths)
        why = '壁' if blocked == len(paths) else why + '·薄壁'
    return prob, why


def danger(i, b, unseen):
    """Three marginal deal-in estimates for a single discard, in seat order."""
    result = []
    bonuses = Counter(INDEX[dora(t)] for t in b.indicators)
    for p in range(1, 4):
        discards = [INDEX[x] for x in b.rivers[p] + b.taken[p] if x in INDEX]
        river = set(discards)
        if i in river:
            result.append(dict(player=p, index=0, why='现物', deal_in=0., cost=0))
            continue
        seat = (b.seat + p) % 4
        groups = b.melds[p]
        turn = max(len(discards), (70 - b.left) // 4 if b.left >= 0 else 0)
        # Calls hasten tenpai. Four revealed sets leave just a lone tile.
        speed = (0., .045, .155, .395, 1.)[len(groups)]
        ready = min(.94, .006 + .002*turn + .00135*turn**2 + speed*(1 + turn/14))
        if b.riichi[p] or len(groups) == 4:
            ready = 1.
        wait, why = _wait(i, river, unseen, seat, b.round, len(groups))
        notes = ['立直'] if b.riichi[p] else []
        value = sum(_yakuhai(INDEX[g[0]], seat, b.round) for g in groups)
        visible_bonus = sum(bonuses[INDEX[t]] + (t[0] == '0') for g in groups for t in g)
        # Conditional ron cost, excluding the winner's table deposit receipts.
        base = 5600 if b.riichi[p] else 2600 if b.open_hand(p) else 4300
        suit, strength, mixed = _flush(groups, discards)
        if strength:
            if i // 9 == suit:
                wait *= 1 + 1.52 * strength
                base += strength * (2300 if mixed else 5300)
            elif i >= 27:
                wait *= 1 + (.75 if mixed else .18) * strength
                base += strength * 2300
            else:
                wait *= 1 - .92 * strength
            if strength >= .35:
                notes.append(('疑混一色' if mixed else '疑染') + '万筒索'[suit])
        if value:
            notes.append('役牌' + str(value) + '番')
        if visible_bonus:
            notes.append('明宝' + str(visible_bonus))
        if bonuses[i]:
            notes.append('宝牌')
        notes.append(why)
        extra = value + visible_bonus + bonuses[i]
        cost = min(32000, base * (1 + .4 * extra))
        cost = round(cost * (1.5 if seat == 0 else 1.) / 100) * 100 + 300 * b.honba
        prob = min(.32, ready * wait)
        # Display a bounded index. Only the raw probability and cost feed EV.
        index = min(100, max(1, round(2.9 * sqrt(prob * cost)))) if prob else 0
        result.append(dict(player=p, index=index, why='·'.join(notes), deal_in=prob, cost=cost))
    return result


def expected_loss(by_player):
    """Expected points paid on this discard, allowing multiple ron winners."""
    return sum((p['deal_in'] * p['cost'] for p in by_player), 0.)
