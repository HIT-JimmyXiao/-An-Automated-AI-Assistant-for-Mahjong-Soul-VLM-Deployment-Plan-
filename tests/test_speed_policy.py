"""Decision regressions. Run with CPU forecasts even on CUDA hosts."""
import unittest
from unittest.mock import patch

from engine import Board, parse
from expectation import evaluate, sortkey
from speed_policy import apply


class SpeedPolicy(unittest.TestCase):
    def check_hand(self, b):
        with patch('gpu_tree.simulate', return_value={}):
            r = evaluate(b)
        self.assertFalse(r['error'])
        for c in r['options']:
            self.assertAlmostEqual(c['attack'], .88*c['long_ev'] + .12*c['ev']
                                   + c['win_preference'] + c['shape_adjustment'])
            self.assertAlmostEqual(c['utility'], c['attack'] + c['draw_bonus']
                                   - c['risk_weight']*c['deal_loss'] - c['deposit'])
            if 'tempo_bonus' in c:
                self.assertAlmostEqual(c['tempo_bonus'], c['win_bonus'] + c['tenpai_bonus']
                                       + c['riichi_bonus'] + c['call_bonus']
                                       - c['feed_penalty'] - c['tempo_limit'])
        return r

    def test_live_wait_outweighs_distant_hand(self):
        b = Board(hand=parse('23345678m333p33z4p'), left=62, seat=1, indicators=['6s'])
        r = self.check_hand(b)
        c = r['best']
        self.assertEqual((c['action'], c['discard'], c['ron']), ('立直', '4p', 7))
        self.assertGreater(c['riichi_bonus'], 0)
        self.assertGreater(c['ura_ev'], 0)
        with patch('ura.ura_gain', return_value=0.):
            other = next(x for x in self.check_hand(b)['options'] if x['action']=='立直'
                         and x['discard']=='4p')
        self.assertAlmostEqual(c['long_ev']-other['long_ev'], c['ura_ev'])
        self.assertEqual((c['projected_win'], c['ev']), (other['projected_win'], other['ev']))

    def test_riichi_unlocks_ron_but_stake_still_matters(self):
        b = Board(hand=parse('123456m789p45s11z4p'), left=12, seat=1)
        r = self.check_hand(b)
        self.assertEqual(r['best']['action'], '立直')
        self.assertEqual(r['best']['ron'], 8)
        self.assertEqual(r['best']['ura_ev'], 0.)
        b.left = 5
        r = self.check_hand(b)
        self.assertEqual(r['best']['action'], '切牌')
        self.assertTrue(any(c['action']=='立直' for c in r['options']))
        b.left = 30
        b.rivers[0] = ['3s']
        for c in self.check_hand(b)['options']:
            if c['action']=='立直':
                self.assertTrue(c['furiten'])
                self.assertEqual(c['riichi_bonus'], 0.)

    def test_no_tempo_for_zero_live_tiles_or_open_no_yaku(self):
        dead = Board(hand=parse('123456m789p45s33z4p'), left=40, seat=1)
        dead.rivers[0] = parse('33336666s')
        opened = Board(hand=parse('456m789p45s11z4p'), seat=1, left=40)
        opened.melds[0] = [parse('123m')]
        for b in (dead, opened):
            r = self.check_hand(b)
            c = next(x for x in r['options'] if x['discard']=='4p' and x['action']=='切牌')
            self.assertAlmostEqual(c['ready2'], 1.)
            self.assertEqual((c['ukeire'], c['tempo_bonus']), (0, 0.))
            self.assertGreater(r['best']['projected_win'], 0.)

    def test_call_with_a_scoring_path(self):
        b = Board(hand=parse('234m345p45s66z19p2m'), left=44, incoming=3, seat=1)
        b.rivers[3] = ['6z']
        b.melds[2] = [parse('111s')]
        r = self.check_hand(b)
        c = r['best']
        self.assertEqual(c['action'], '碰')
        self.assertGreater(c['call_bonus'], 0)
        self.assertGreater(c['call_pace'], 0)
        self.assertGreater(c['projected_win'], next(x['projected_win'] for x in r['options']
                                                   if x['action']=='跳过'))

    # Hold all other forecasts fixed to isolate the effect of observed calls.
    def compare(self, melds, *, loss=40., weight=.01, value=575., p=.27, sh=1, ready=.55):
        b = Board(hand=parse('234m345p45s66z19p2m'), left=44, incoming=3, seat=1)
        b.rivers[3] = ['6z']
        b.melds[2] = [parse(t) for t in melds]
        def row(action, discard, points, prob, cost, distance, near):
            score = points + 1000*prob
            return dict(action=action, discard=discard, utility=score-weight*cost, attack=score,
                        ev=points, long_ev=points, projected_win=prob, ready2=near, win2=0.,
                        shanten=distance, expected_shanten=distance, ukeire=12, ron=0,
                        loss=0, risk=0, deposit=0., deal_loss=cost, risk_weight=weight,
                        win_preference=1000*prob, shape_adjustment=0.)
        skip = row('跳过', None, 850., .25, 0., 2, .32)
        call = row('碰', '2m', value, p, loss, sh, ready)
        self.assertLess(call['utility'], skip['utility'])
        apply(b, [(b, skip), (b, call)], [x['left'] for x in b.stock()], {})
        return min([skip, call], key=sortkey)['action'], call

    def test_repeated_opens_can_change_a_close_call(self):
        self.assertEqual(self.compare([])[0], '跳过')
        self.assertEqual(self.compare(['111s', '999s'])[0], '碰')
        self.assertEqual(self.compare(['111s', '999s'], value=100.)[0], '跳过')
        self.assertEqual(self.compare(['111s', '999s'], p=.21)[1]['call_bonus'], 0.)

    def test_safety_and_speed_guards(self):
        for args in (dict(loss=560.), dict(weight=.72), dict(sh=3, ready=.10, p=.31)):
            winner, c = self.compare(['111s', '999s'], value=730., **args)
            self.assertEqual(winner, '跳过')
            if 'sh' not in args:
                self.assertGreater(c['tempo_limit'], 0.)
            else:
                self.assertEqual(c['call_bonus'], 0.)


if __name__ == '__main__':
    unittest.main()
