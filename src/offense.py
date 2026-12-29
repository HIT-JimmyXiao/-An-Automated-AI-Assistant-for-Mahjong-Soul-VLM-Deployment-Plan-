"""Finite-wall offensive forecast, independent of the two-draw reference EV.

Tenpai and the first improvement from one-shanten use legal, scored waits.
Farther out, a small Markov chain tracks shanten and an approximate yaku
model supplies the payoff. Release, interruption and route priors are
heuristics, not estimates fitted to Mahjong Soul logs.
"""
from collections import defaultdict
from math import comb

from engine import FOUR, INDEX, TILES, HONORS, bump, counts, cuts, dora, score_win, waits, xt

OUTSIDE = tuple(i for i in range(34) if i >= 27 or i % 9 in (0, 8))


def _remaining(b, c):
    # Number of rival discards before our next draw, assuming no intervening call.
    pre = 3
    if c['action'] == '待摸' or c.get('rinshan'):
        pre = 0
    elif c['action'] == '跳过':
        pre = 3 - b.incoming
    left = b.left if b.left >= 0 else max(0, 70 - sum(map(len, b.rivers + b.taken)))
    return left, pre


def _survival(b, left):
    # Chance the round continues past an opportunity if we do not win.
    # Immediate deal-in on the proposed discard is handled by the caller.
    pressure = .06 * sum(b.riichi[1:]) + .008 * sum(len(m) for m in b.melds[1:])
    return [1 - (.018 + .075 * ((70 - left + k) / 70) ** 2 + pressure) / 4
            for k in range(left)]


def _release(i, bonus):
    # Relative to blind tsumogiri, opponents tend to keep central tiles and dora.
    rate = .82 if i >= 27 else (.87, .69, .52, .45, .42, .45, .52, .69, .87)[i % 9]
    return rate * (.55 if i in bonus else 1.)


def _rates(rows, bonus, ron):
    """Per-copy weights and weighted points for tsumo and ron, respectively."""
    a = av = r = rv = 0.
    for i, n, ts, rs in rows:
        if ts:
            a += n
            av += n * ts
        if ron and rs:
            w = n * _release(i, bonus)
            r += w
            rv += w * rs
    return a, av, r, rv


def _variants(i, stock, reds):
    if i in reds and stock[i]:
        yield '0' + TILES[i][1], 1
    n = stock[i] - int(i in reds)
    if n > 0:
        yield TILES[i], n


def _scored(b, hand, shape, stock, reds, river, declare, ron):
    can_ron = ron and river.isdisjoint(shape)
    for i in shape:
        for t, n in _variants(i, stock, reds):
            ts = score_win(b, hand, t, True, declare)
            rs = score_win(b, hand, t, False, declare) if can_ron else 0
            yield i, n, ts, rs


def _tenpai(b, c, stock, hand, bonus, reds, survive, pre, ron):
    # The stage entries already include the furiten check and red-five split.
    rows = [(INDEX[w['tile']], w['n'], w['tsumo'], w['ron']) for w in c['waits']]
    first = rates = _rates(rows, bonus, ron)
    if c.get('rinshan'):
        # Rinshan applies to exactly one draw. Re-score ordinary waits after it.
        river = {INDEX[t] for t in b.rivers[0] + b.taken[0]}
        shape = waits(tuple(counts(hand)))[1]
        rates = _rates(_scored(b, hand, shape, stock, reds, river, b.riichi[0], ron), bonus, ron)
    passed = (c['action'] == '跳过' and b.incoming > 0 and
              INDEX[b.rivers[b.incoming][-1]] in waits(tuple(counts(hand)))[1])
    pool = sum(stock)
    alive = 1.
    prob = ev = 0.
    for k, cont in enumerate(survive):
        if (k - pre) % 4 == 0:
            a, av = (first if k == 0 else rates)[:2]
        elif passed and (k < pre or b.riichi[0]):
            a = av = 0.
        else:
            a, av = rates[2:]
        prob += alive * a / pool
        ev += alive * av / pool
        alive *= cont * (1 - a / pool)
    ura = 0.
    if c['action'] == '立直' and b.indicators:
        from ura import ura_gain
        ura = ura_gain(b, hand, stock, reds, rows, bonus, survive, pre, ron)
    return prob, ev + ura, ura


def _consider(best, times, survive, pre, pool, rates, declare):
    """Choose by net points plus win preference at each future tenpai time.

    Gross payouts omit our new stick. Only declaration paths that fail to
    win pay that stick, with the same timing and survival as the payout.
    """
    ts, tv, rs, rv = rates
    if not ts and not rs:
        return
    p = v = 0.
    for k in range(len(survive) - 1, pre - 1, -1):
        if k in times and (not declare or len(survive) - k - 1 >= 4):
            cost = 1000 * (1. - p) if declare else 0.
            # Match finish.cuh. Return only gross payout and actual stick
            # cost to the caller, never this preference as part of EV.
            plan = (v - cost + 600*p, -cost, p, v)
            if k not in best or plan > best[k]:
                best[k] = plan
        a, av = (ts, tv) if (k - pre) % 4 == 0 else (rs, rv)
        carry = survive[k] * (1 - min(1., a / pool))
        p = a / pool + carry * p
        v = av / pool + carry * v


def _one_away(b, c, stock, hand, bonus, reds, survive, pre, ron):
    """Enumerate the first effective tile, then choose a cut by legal wait EV.

    The chance of reaching each first improvement time uses sampling without
    replacement on our own draws. The wait after that cut uses stationary
    hazards. Optimize the discard and declaration jointly at each turn.
    """
    pool, eff = sum(stock), c['ukeire']
    if not eff:
        return 0., 0., 0.
    can_declare = (not b.open_hand() and (not b.scores or b.scores[0] >= 1000)
                   and len(survive) - pre >= 5)
    entries = {}
    alive = 1.
    for k, cont in enumerate(survive):
        if (k - pre) % 4 == 0:
            p = min(1., eff / max(1, pool - (k - pre) // 4))
            if k + 1 < len(survive):
                entries[k] = alive * p * cont / eff
            alive *= 1 - p
        alive *= cont
    h = tuple(counts(hand))
    river = {INDEX[t] for t in b.rivers[0] + b.taken[0]} | {INDEX.get(c['discard'], -1)}
    ev = prob = deposit = 0.
    if not entries:
        return prob, ev, deposit
    for w in c['waits']:
        i = INDEX[w['tile']]
        drawn = bump(h, i, 1)
        choices = cuts(drawn)[1]
        rem = bump(stock, i, -1)
        for tile, n in _variants(i, stock, reds):
            red_left = reds - {i} if tile[0] == '0' else reds
            best = {}
            for cut in choices:
                sh, shape = waits(bump(drawn, cut, -1))
                if sh != 0:
                    continue
                kept = hand + [tile]
                kept.remove(TILES[cut] if TILES[cut] in kept else '0' + TILES[cut][1])
                for declare in ((False, True) if can_declare else (False,)):
                    rows = _scored(b, kept, shape, rem, red_left, river | {cut}, declare, ron)
                    _consider(best, entries, survive, pre, pool-1, _rates(rows, bonus, ron), declare)
            for k, (_, minus_cost, p, v) in best.items():
                weight = n * entries[k]
                ev += weight * v
                prob += weight * p
                deposit -= weight * minus_cost
    return prob, ev, deposit


def _collect(pool, copies, need, draws):
    """Hypergeometric chance of collecting enough copies of an honor."""
    if need <= 0:
        return 1.
    if need > min(copies, draws):
        return 0.
    draws = min(pool, draws)
    return sum(comb(copies, x) * comb(pool - copies, draws - x)
               for x in range(need, min(copies, draws) + 1)) / comb(pool, draws)


def _special(b, hand):
    """Only name a nonstandard route if the ordinary form is strictly farther."""
    if b.melds[0]:
        return ''
    shape = xt.calculate_necessary_tiles(tuple(counts(hand)), FOUR)
    if shape.standard[0] == shape.overall[0]:
        return ''
    return '七对' if shape.qiduizi[0] == shape.overall[0] else '国士无双'


def _honor(b, i):
    if i >= 31:
        return '三元' + HONORS[i - 27], 1
    seat, round_wind = i == 27 + b.seat, i == 27 + b.round
    role = '连风' if seat and round_wind else '场风' if round_wind else '自风'
    return role + HONORS[i - 27], int(seat) + int(round_wind)


def _ready_routes(b, c, hand):
    """Only describe properties shared by all legal waits, never distant plans."""
    faces = [INDEX[w['tile']] for w in c['waits'] if w['n'] and w['tsumo']]
    if not faces:
        return ['当前无有效和张']
    names = ['立直'] if b.riichi[0] else ['副露听牌' if b.open_hand() else '门清默听']
    special = _special(b, hand)
    if special:
        names.append(special)
    held = counts(hand + sum(b.melds[0], []))
    for i in range(27, 34):
        role, han = _honor(b, i)
        if han and (held[i] >= 3 or (held[i] == 2 and faces == [i])):
            names.append(role + '刻')
    completed = {i for i, n in enumerate(held) if n} | set(faces)
    suits = {i // 9 for i in completed if i < 27}
    if len(suits) == 1 and special != '国士无双':
        if max(completed) < 27:
            names.append('清一色')
        elif any(held[27:]) or min(faces) >= 27:
            names.append('混一色')
    if completed.isdisjoint(OUTSIDE):
        names.append('食断' if b.open_hand() else '断幺')
    return names


def _outside_route(groups, h, stock, sh, opened, turns):
    """Count shortest physical completions of each outside-hand family.

    Each block is one honor or the 123/987 edge of a suit. A block can supply
    several runs, a triplet and/or a head subject to the physical copy limit.
    For each (sets, heads, has_run, has_honor) retain both the fewest missing
    tiles and the number of ways to supply them from the unseen inventory.
    """
    # Do not extrapolate a rare, concealed outside hand from a distant shape.
    if (sh >= 4 and not opened) or not turns:
        return None
    if any(not any(INDEX[t] in OUTSIDE for t in g) for g in groups):
        return None
    if sum(h[i] for i in range(27) if 3 <= i % 9 <= 5) > sh + 1:
        return None
    has_run = any(len({INDEX[t] for t in g}) == 3 for g in groups)
    has_honor = any(INDEX[g[0]] >= 27 for g in groups)
    states = {(len(groups), 0, has_run, has_honor): (0, 1)}
    for i in OUTSIDE:
        honor = i >= 27
        step = 1 if i % 9 == 0 else -1
        edge = () if honor else (i + step, i + 2*step)
        supply = h[i] + stock[i]
        nxt = states.copy()
        for runs in range(1 if honor else min(4, supply) + 1):
            if any(h[j] + stock[j] < runs for j in edge):
                continue
            need = sum(max(0, runs - h[j]) for j in edge)
            edge_ways = 1
            for j in edge:
                edge_ways *= comb(stock[j], max(0, runs - h[j]))
            for triplet, pair in ((0, 0), (1, 0), (0, 1)):
                target = runs + triplet*3 + pair*2
                if not target or target > supply:
                    continue
                extra = need + max(0, target - h[i])
                choices = edge_ways * comb(stock[i], max(0, target - h[i]))
                for (m, p, seq, z), (misses, ways) in states.items():
                    sets = m + runs + triplet
                    total = misses + extra
                    if sets > 4 or p + pair > 1 or total > sh + 2:
                        continue
                    state = sets, p + pair, seq or bool(runs), z or honor
                    old, count = nxt.get(state, (99, 0))
                    if total <= old:
                        nxt[state] = total, choices * ways + (count if total == old else 0)
        states = nxt
    best = None
    best_distance = 99
    for mixed in (False, True):
        needed, ways = states.get((4, 1, True, mixed), (99, 0))
        if not ways or needed > turns:
            continue
        # Expected number of viable draw subsets, not a bonus for stepping
        # back in shanten. Overlapping completions can share physical tiles,
        # so saturate the estimate instead of treating all as disjoint.
        pool = sum(stock)
        support = ways * comb(min(pool, turns), needed) / comb(pool, needed)
        p = support / (1. + support)
        han = 3 - int(opened) - int(mixed)
        # Prefer a direct route over one which first has to throw out a
        # retained honor pair. Use value to break ties at equal distance.
        if needed < best_distance or (needed == best_distance and p * han > best[0] * best[1]):
            best = p, han, '混全带幺九' if mixed else '纯全带幺九'
            best_distance = needed
    return best


def _route_model(b, hand, stock, sh, turns, bonus, ron):
    """Estimate yaku coverage separately from bonus han. No dora-only wins."""
    groups = b.melds[0]
    fixed = sum(groups, [])
    tiles = hand + fixed
    locked, h, total = counts(fixed), counts(hand), counts(tiles)
    opened = b.open_hand()
    # Distant shape-only tenpai samples do not tell us what yaku won.
    # Avoid valuing every divergent path as a rare high-paying special hand.
    special = _special(b, hand) if sh <= 3 else ''
    # For distant hands the ordinary and seven-pairs branches are valued
    # separately. A shape-only GPU sample does not identify the winning form.
    if sh >= 2 and special == '七对':
        special = ''
    if special == '国士无双':
        if any(not h[i] and not stock[i] for i in OUTSIDE):
            return 0., 0., ['国士无双缺张已尽'], 0., None
        return 1., (48000 if not b.seat else 32000) + 300*b.honba + 1000*b.sticks, [special], 1., None
    names = []
    # Each path is a probability of keeping that yaku conditional on progress.
    # Don't assign the full payoff to a speculative one-tile honor.
    paths = []
    for i in range(27, 34):
        role, han = _honor(b, i)
        if special or not han or not total[i]:
            continue
        p = _collect(sum(stock), stock[i], 3 - total[i], turns)
        if p:
            names.append(role + ('刻' if total[i] >= 3 else '对' if total[i] == 2 else '潜力'))
            paths.append((p, han))

    off = sum(total[i] for i in OUTSIDE)
    if not any(locked[i] for i in OUTSIDE) and off <= min(2, sh):
        paths.append(((.87, .45, .14)[off], 1))
        names.append('食断' if opened else '断幺')

    suits = [sum(total[j:j+9]) for j in (0, 9, 18)]
    main = suits.index(max(suits))
    off = sum(suits) - suits[main]
    honors = sum(total[27:])
    if (suits[main] >= 7 and off <= min(3, sh) and
            all(i >= 27 or i // 9 == main for i, count in enumerate(locked) if count)):
        mixed = (.92, .59, .28, .10)[off]
        pure = (0. if any(locked[27:]) or off + honors > min(sh, 3)
                else (.89, .55, .24, .08)[off + honors])
        paths.append((mixed, (2 if opened else 3) + 3 * pure / mixed))
        names.append(('清一色' if pure > .35 else '混一色') + '万筒索'[main])

    if special == '七对':
        paths.append((1., 2))
        names.append(special)
    elif all(len({INDEX[t] for t in g}) == 1 for g in groups):
        triples = sum(n >= 3 for n in h) + len(groups)
        live_pairs = sum(n == 2 and stock[i] > 0 for i, n in enumerate(h))
        if triples + live_pairs >= 4 and triples >= 2:
            paths.append((.34 if triples == 2 else .68, 2))
            names.append('对对和')
    outside_p = 0.
    if not special:
        outside = _outside_route(groups, h, stock, sh, opened, turns)
        if outside:
            probability, han, name = outside
            outside_p = probability
            paths.append((probability, han))
            if probability >= .01 or (opened and not names):
                names.append(name)

    # A locked chi may itself be one part of a sanshoku or ittsu.
    exposed_runs = {min(INDEX[t] for t in g) for g in groups if len({INDEX[t] for t in g}) == 3}
    runs = [(j, j+9, j+18) for j in range(7)] + [(j, j+3, j+6) for j in (0, 9, 18)]
    for seq in (() if special else runs):
        needed = set(seq) - exposed_runs
        if len(needed) + len(groups) > 4:
            continue
        missing = [i for j in needed for i in range(j, j+3) if not h[i]]
        if len(missing) <= min(2, sh) and all(stock[i] for i in missing):
            p = 1. if not needed else (.78, .31, .08)[len(missing)]
            paths.append((p, 1 if opened else 2))
            names.append('一气通贯' if seq[1] - seq[0] == 3 else '三色同顺')
            break

    # Rounded 30/40-fu child ron scale. Interpolate only the model's
    # *conditional* han. Exact tenpai payments never pass through this table.
    no_yaku = 1.
    for p, _ in paths:
        no_yaku *= 1 - p
    coverage = 1 - no_yaku if opened else 1.
    if not coverage:
        return 0., 0., ['暂缺可见役种'], 0., None
    han = sum(p * v for p, v in paths) / coverage
    # A 4, 5 or 6 can never survive into 123/789 or a terminal triplet.
    # If the only open yaku is chanta, no such dora can contribute at all.
    middle_share = max(0., 1. - outside_p / coverage)
    for i in bonus:
        linked = i < 27 and any(h[j] for j in (i-1, i+1) if j // 9 == i // 9)
        eligible = middle_share if i < 27 and 3 <= i % 9 <= 5 else 1.
        han += eligible * total[i] * (1. if locked[i] or h[i] >= 2 or linked else .32)
    han += middle_share * sum(t[0] == '0' for t in tiles)
    scale = ([0, 0, 1600, 3200, 6400, 8000] if special == '七对' else
             [0, 1000, 2000, 3900, 7700, 8000] if opened else
             [0, 1300, 2600, 5200, 8000, 8000]) + [12000, 12000, 16000]
    def value(estimated_han):
        lo = min(7, int(estimated_han))
        points = scale[lo] + (scale[lo+1] - scale[lo]) * min(1., estimated_han - lo)
        return points * (1.5 if b.seat == 0 else 1.) + 300*b.honba + 1000*b.sticks
    if opened:
        return coverage, value(han), names, 1., None
    # Menzen tsumo cannot legalize a ron. Riichi adds both a yaku and the
    # chance to ron on shapes that otherwise require a self-draw.
    ron_share = 1. - no_yaku
    dama = value(max(1., han + 1. / (1. + 1.68 * ron_share * ron)))
    reach = None
    if turns > sh and (not b.scores or b.scores[0] >= 1000):
        reach = value(han + 1. + 1. / (1. + 1.68 * ron))
    return coverage, dama, names, ron_share, reach


def _pair_paths(b, c, hand, stock, survive, pre, ron, bonus):
    """Model direct seven-pairs progress independently of standard-shape draws.

    Keep completed pairs. Match one live singleton per improvement, then
    release a surplus third/fourth tile or the least promising singleton.
    Misses are discarded, so replacing dead waits is not priced in here.
    """
    if b.melds[0] or c['shanten'] not in (2, 3):
        return {}, 0
    h = tuple(counts(hand))
    shape = xt.calculate_necessary_tiles(h, FOUR)
    if shape.qiduizi[0] != shape.overall[0]:
        return {}, 0
    earliest = shape.standard[0] - 1
    pairs = frozenset(i for i, n in enumerate(h) if n >= 2)
    red = {INDEX[t] for t in hand if t[0] == '0'}
    river = {INDEX[t] for t in b.rivers[0] + b.taken[0]} | {INDEX.get(c['discard'], -1)}
    def priority(i):
        return stock[i], i in bonus or i in red, i not in river, _release(i, bonus)
    singles = tuple(sorted((i for i, n in enumerate(h) if n == 1), key=priority))
    if sum(stock[i] > 0 for i in singles) < 7 - len(pairs):
        return {}, earliest
    pool = sum(stock)
    states = {(pairs, singles): 1.}
    arrivals = defaultdict(lambda: defaultdict(float))
    draws = 0
    alive = 1.
    for k, cont in enumerate(survive):
        alive *= cont
        if (k - pre) % 4:
            continue
        fresh = defaultdict(float)
        for (made, free), mass in states.items():
            active = sum(stock[i] for i in free)
            denom = max(active, pool - draws, 1)
            fresh[made, free] += mass * (1 - active / denom)
            spare = 13 - 2 * len(made) - len(free)
            for j, i in enumerate(free):
                if not stock[i]:
                    continue
                p = mass * stock[i] / denom
                rest = free[:j] + free[j+1:]
                if not spare:
                    rest = rest[1:]
                paired = made | {i}
                if len(paired) < 6:
                    fresh[paired, rest] += p
                    continue
                wait = rest[0]
                faces = paired | {wait}
                # Count each completed pair twice for dora, never a discarded
                # third copy. Use retained reds only, not hypothetical new reds.
                han = 2 + 2 * sum(d in faces for d in bonus) + len(red & faces)
                han += int(faces.isdisjoint(OUTSIDE)) + 2 * int(faces.issubset(OUTSIDE))
                if len({t // 9 for t in faces if t < 27}) == 1:
                    han += 3 if max(faces) >= 27 else 6
                release = _release(wait, bonus) if ron and wait not in river else 0.
                arrivals[stock[wait], release, han][k] += p * alive
        states = fresh
        draws += 1

    def payoff(han, self_draw):
        # Seven pairs has fixed 25 fu. Tsumo payments are rounded per payer.
        base = (8000 if han >= 13 else 6000 if han >= 11 else 4000 if han >= 8 else
                3000 if han >= 6 else min(2000, 25 * 2**(han+2)))
        factors = ((2, 2, 2) if b.seat == 0 else (2, 1, 1)) if self_draw else (6 if b.seat == 0 else 4,)
        return sum((base*f+99)//100*100 for f in factors) + 300*b.honba + 1000*b.sticks

    # Time-indexed absolute reach, win, payoff and lost-stick mass.
    result = defaultdict(lambda: [0., 0., 0., 0.])
    for (width, release, han), times in arrivals.items():
        best = {}
        for declare in (False, True):
            if declare and b.scores and b.scores[0] < 1000:
                continue
            ts, rs = width, width * release
            rates = ts, ts * payoff(han + declare + 1, True), rs, rs * payoff(han + declare, False)
            _consider(best, times, survive, pre, pool, rates, declare)
        for k, (_, neg_cost, p, v) in best.items():
            entry = result[k]
            entry[0] += times[k]
            entry[1] += times[k] * p
            entry[2] += times[k] * v
            entry[3] -= times[k] * neg_cost
    return result, earliest


def _far(c, hand, stock, survive, pre, ron, wait_width=5., value=1., ron_share=1., reach=None,
         pair_paths=None, earliest_standard=0):
    # First two transitions use actual effective tiles and the best next
    # breadth per improvement. Subsequent widths and final waits are priors.
    sh, eff, pool = c['shanten'], c['ukeire'], sum(stock)
    h = tuple(counts(hand))
    width = [wait_width] + [12.*s + 3. for s in range(1, sh+1)]
    width[sh] = eff
    second = 0.
    for w in c['waits']:
        i = INDEX[w['tile']]
        draw = bump(h, i, 1)
        possible = [waits(bump(draw, j, -1))[1] for j in cuts(draw)[1]]
        second += w['n'] * max((sum(stock[k] - (k == i) for k in faces)
                               for faces in possible), default=0)
    width[sh-1] = second / max(eff, 1)
    mass = [0.] * sh + [1.]
    entries = {}
    # Histogram 0 is never ready, bins 1..T are first tenpai on own draw t.
    # Draw t enters tenpai only *after* that draw. Model rival wins before
    # entry and afterwards separately so survival is applied exactly once.
    hist = c.get('gpu_hist')
    n = float(sum(hist)) if hist is not None else 0.
    uninterrupted = 1.
    turn = 0
    for k, cont in enumerate(survive):
        own = (k - pre) % 4 == 0
        if own:
            turn += 1
            for s in range(1, sh+1):
                improve = mass[s] * min(1., width[s] / pool)
                mass[s] -= improve
                mass[s-1] += improve
            first = mass[0]
            mass[0] = 0.
            if n:
                gpu = uninterrupted * float(hist[turn]) / n if turn < len(hist) else 0.
                first = .6 * gpu + .4 * first
            if first:
                entries[k] = first * cont
        mass = [v * cont for v in mass]
        uninterrupted *= cont
    best = {}
    for declared, points, share in ((False, value, ron_share), (True, reach, 1.)):
        if points is None:
            continue
        ts = min(pool, width[0])
        rs = ts * .56 * ron * share
        _consider(best, entries, survive, pre, pool, (ts, ts*points, rs, rs*points), declared)
    prob = ev = deposit = 0.
    for k, (_, minus_cost, p, v) in best.items():
        # Split each first-tenpai bin. Only the independently supported
        # fraction receives seven-pairs rates. Never count a path twice.
        remaining = entries[k]
        if pair_paths and k in pair_paths:
            reached, wins, gross, cost = pair_paths[k]
            if reached > 0:
                share = min(1., remaining / reached)
                prob += share * wins
                ev += share * gross
                deposit += share * cost
                remaining = max(0., remaining - reached)
        if (k - pre) // 4 + 1 >= earliest_standard:
            prob += remaining * p
            ev += remaining * v
            deposit -= remaining * minus_cost
    return prob, ev, deposit


def project(board, candidate, stock, ron_model=True):
    """Gross wall-horizon points. Do not add the separate two-draw EV."""
    b, c = board, candidate
    if b.missing:
        return dict(long_ev=None, projected_value=None, projected_win=None, routes=[], future_deposit=0.)
    if c['action'] == '荣和':
        return dict(long_ev=c['ev'], projected_value=c['ev'], projected_win=1., routes=['荣和'], future_deposit=0.)
    hand = b.hand[:]
    if c['discard']:
        hand.remove(c['discard'])
    left, pre = _remaining(b, c)
    turns = (left + 3 - pre) // 4
    survive = _survival(b, left)
    bonus = [INDEX[dora(t)] for t in b.indicators]
    reds = {INDEX[t] for t in ('0m', '0p', '0s') if t not in b.visible()}
    sh = c['shanten']
    deposit = ura = 0.
    if sh == 0:
        prob, ev, ura = _tenpai(b, c, stock, hand, bonus, reds, survive, pre, ron_model)
        routes = _ready_routes(b, c, hand)
    else:
        coverage, value, routes, ron_share, reach = _route_model(b, hand, stock, sh, turns, bonus, ron_model)
        if sh == 1:
            prob, ev, deposit = _one_away(b, c, stock, hand, bonus, reds, survive, pre, ron_model)
            if prob and not coverage:
                routes = ['按有役待牌计分']
        else:
            width = 4. if '国士无双' in routes else 5.
            pairs, earliest = _pair_paths(b, c, hand, stock, survive, pre, ron_model, bonus)
            if pairs:
                routes.insert(0, '七对')
            prob, ev, deposit = _far(c, hand, stock, survive, pre, ron_model, width, value, ron_share, reach,
                                     pairs, earliest)
            prob *= coverage
            ev *= coverage
            # Use a shrinkage estimate, not a sum. Each terminal sample
            # includes first-tenpai timing, interruption, yaku, red fives,
            # furiten, possible declaration and weighted ron opportunities.
            # Keep part of the prior for unsampled calls and thin late walls.
            term=c.get('terminal') if ron_model else None
            if term:
                n=term['ready']
                w=.82*n/(n+96)
                term['weight']=w
                prob=(1-w)*prob+w*term['prob']
                ev=(1-w)*ev+w*term['ev']
                deposit=(1-w)*deposit+w*term['cost']
        if not b.open_hand():
            routes.append('门清立直潜力' if deposit else '门清')
    return dict(long_ev=ev, ura_ev=ura, future_deposit=deposit, projected_value=round(ev/prob) if prob else 0,
                projected_win=prob, routes=routes)
