"""Rank feasible wins and productive tenpai without rewriting point estimates."""
from call_pressure import pressure
from engine import INDEX


def _net(c):
    return .88*c['long_ev'] + .12*c['ev'] - c['deposit'] - c['risk_weight']*c['deal_loss']


def _bonuses(c, pace, passed, silent, danger):
    p = c['projected_win']
    if not p or not c['ukeire'] or c['action'] == '荣和':
        return 0., 0., 0., 0.
    # These horizons overlap. Use the short probability only as a preference
    # for earlier wins, capped by the wall forecast (blind discards in win2).
    # Farther hands rely on rollout estimates. Keep the original linear
    # preference, but taper the additional weight beyond one shanten.
    win = 1450*p/max(1, c['shanten'])**2 + 550*min(p, c['win2'])
    # ready2 also counts empty or no-yaku tenpai. Require live support from
    # the scoring forecast, and discount a current tsumo-only wait.
    quality = min(1., p/.18)
    if c['shanten'] == 0 and not c['ron']:
        quality *= .35
    ready = 460*c['ready2']*quality
    call = 0.
    if passed and c['action'] in ('吃', '碰', '大明杠'):
        gain = passed['shanten'] - c['shanten']
        if gain > 0 and p >= passed['projected_win']:
            call = (70 + 260*pace)*quality
    riichi = 0.
    if (silent and not danger and c['action']=='立直' and not c['furiten']
            and c['ron'] and (p > silent['projected_win'] or c['long_ev'] > silent['long_ev'])):
        riichi = 170*min(1., c['ron']/5)*min(1., p/.5)
    scale = (.18 if danger else 1.)*(1 + .55*pace)
    return win*scale, ready*scale, call*scale, riichi


def apply(board, states, stock, report):
    """A bounded preference over the original ranking, shared by CPU and CUDA."""
    from expectation import sortkey
    rows = [c for _, c in states if c.get('utility') is not None]
    if not rows:
        return
    base = min(rows, key=sortkey)
    if base['action'] in ('荣和', '待摸'):
        return
    evidence = pressure(board, stock)
    report['call_pressure'] = evidence
    pace = evidence['pace']
    # A genbutsu row can have a low risk weight even under an active threat.
    # Apply the same scale to the whole comparison.
    danger = any(c['risk_weight'] >= .7 for c in rows)
    silent = {c['discard']:c for c in rows if c['action']=='切牌'}
    passed = next((c for c in rows if c['action']=='跳过'), None)
    for c in rows:
        parts = _bonuses(c, pace, passed, silent.get(c['discard']), danger)
        exposure = evidence['feed'][INDEX[c['discard']]] if c['discard'] else 0.
        # Call exposure only breaks close ties. It is not a second ron loss.
        fee = min(18., 70*exposure) if not danger else 0.
        c.update(call_pace=pace, call_exposure=exposure, feed_penalty=fee,
                 win_bonus=parts[0], tenpai_bonus=parts[1], call_bonus=parts[2],
                 riichi_bonus=parts[3], tempo_bonus=sum(parts)-fee)
    # Keep the original leader if pursuing speed would sacrifice too much
    # cash EV, increase immediate danger materially, or break a strong defense.
    budget = 70. if danger else min(480., max(120., .20*_net(base)+60.))
    anchor = base['tempo_bonus']
    for c in rows:
        extra_loss = c['risk_weight']*c['deal_loss'] - base['risk_weight']*base['deal_loss']
        raw_extra = c['deal_loss'] - base['deal_loss']
        # Early risk weights are deliberately small. A high-loss tile must
        # still pass an absolute check. Do not trade a live faster hand for
        # a distant projection that is also less likely to reach tenpai soon.
        slower = (base['ukeire'] and base['projected_win'] > 0
                  and c['shanten'] > base['shanten'] and c['ready2'] < base['ready2'])
        allowance = budget
        if not danger and c['call_bonus'] and base is passed:
            # After repeated calls there may be less time for the closed
            # alternative. Do not relax either immediate-loss limit.
            allowance = min(480., budget + min(120., 200*pace))
        if (not danger and c['riichi_bonus'] and base['action']=='切牌'
                and base['discard']==c['discard'] and not base['ron']):
            # Same discard, but declaring unlocks ron. Allow a limited stake
            # for a real increase in win probability, not for the mere prompt.
            gain = max(0., c['projected_win']-base['projected_win'])
            allowance = min(480., budget + min(220., 1000*gain))
        blocked = (slower or _net(base)-_net(c) > allowance
                   or raw_extra > (0. if danger else 150.)
                   or extra_loss > (0. if danger else 65.))
        ceiling = anchor if blocked else anchor + allowance
        trim = max(0., c['tempo_bonus']-ceiling)
        change = c['tempo_bonus']-trim
        c['tempo_limit'] = trim
        c['tempo_bonus'] = change
        c['win_preference'] += change+c['feed_penalty']
        c['shape_adjustment'] -= c['feed_penalty']
        c['attack'] += change
        c['utility'] += change
