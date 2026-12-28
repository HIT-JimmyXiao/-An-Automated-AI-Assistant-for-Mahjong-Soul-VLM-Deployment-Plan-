"""Local offensive policy checks. Synthetic histograms require no GPU."""
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True

from actions import reactions
from engine import Board, INDEX, counts, parse, parse_melds
from expectation import evaluate
from offense import _far, _outside_route, _pair_paths, project


def options(b, ron=True):
    before = b.signature()
    report = evaluate(b, '期望得点')
    assert not report['error'], report['error']
    stock = [s['left'] for s in report['stock']]
    results = {}
    for c in report['options']:
        pos = b
        if c['group']:
            pos = next(x for op, x, g, _ in reactions(b) if op == c['action'] and g == c['group'])
        forecast = project(pos, c, stock, ron)
        results[c['discard'] if c['action'] == '切牌' else c['action']] = {**c, **forecast}
    assert before == b.signature()
    return results


class Offense(unittest.TestCase):
    def test_keep_red_and_shape_without_opponent_history(self):
        # Independent hands. Breaking the indicated block loses one shanten.
        for left, code, river, block, red in [
            (57, '11127779s1348p03m', '2m7z8s', '3m', '0m'),
            (51, '1348m111277789s0p', '5m3z1p', '7s', '0p'),
            (41, '1349s111257789m0p', '6z2s6m', '7m', '0p'),
            (37, '11349p11125789s0m', '6p9s6z3m', '4p', '0m'),
        ]:
            b = Board(hand=parse(code), left=left, seat=1, round=1, kyoku=2)
            b.rivers[0] = parse(river)
            report = evaluate(b, '攻守期望')
            row = report['best']
            self.assertEqual(row['shanten'], 2, code)
            self.assertNotIn(row['discard'], (block, red), code)
            broken = next(c for c in report['options'] if c['discard'] == block)
            self.assertEqual(broken['shanten'], 3, code)

    def test_no_distant_outside_premium(self):
        for left, code in [
            (64, '2478m37p11448s136z'),
            (62, '224579m357p18s136z'),
            (58, '2267m1349p137s136z'),
            (54, '455m1479p2468s136z'),
        ]:
            b = Board(hand=parse(code), left=left, seat=3, round=1, kyoku=2, indicators=['7m'])
            b.rivers[0] = ['3z']
            report = evaluate(b, '攻守期望')
            self.assertEqual(report['best']['shanten'], 4, code)
            self.assertEqual(report['best']['discard'], '3z', code)
            for row in report['options']:
                if row['shanten'] >= 4:
                    self.assertFalse(any('带幺' in route for route in row['routes']), code)

    def test_keep_run_and_pair_over_wider_regression(self):
        for left, hand, kept_width, broken_width in [
            (48, '379m1126p46789s36z', 56, 70),
            (44, '379m1126p56789s36z', 58, 69),
            (40, '279m1126p56789s36z', 54, 65),
        ]:
            b = Board(hand=parse(hand), left=left, seat=3, round=1, kyoku=2, indicators=['3s'])
            b.rivers[0] = parse('3z2m7p4s')
            report = evaluate(b)
            self.assertEqual((report['best']['discard'], report['best']['shanten']), ('3z', 3))
            rows = {c['discard']: c for c in report['options']}
            self.assertEqual((rows['6s']['shanten'], rows['6s']['ukeire']), (4, broken_width))
            self.assertEqual(rows['3z']['ukeire'], kept_width)
            self.assertLess(rows['6s']['shape_adjustment'], 0)

    def test_outside_stock_and_incompatible_bonus(self):
        values = []
        for code, ind in [('119m15s33z', []), ('119m10s33z', []), ('119m10s33z', ['4s'])]:
            b = Board(hand=parse(code), left=50, indicators=ind)
            b.melds[0] = parse_melds('123m 789p')
            row = options(b)['待摸']
            self.assertIn('混全带幺九', row['routes'])
            values.append(row['projected_value'])
        self.assertTrue(values[0] > 0 and len(set(values)) == 1)
        stock = [s['left'] for s in b.stock()]
        def outside(turns):
            return _outside_route(b.melds[0], counts(b.hand), stock, 2, True, turns)
        self.assertIsNone(outside(2))
        self.assertLess(outside(5)[0], outside(12)[0])
        before = outside(12)[0]
        stock[INDEX['1s']] = 1
        self.assertLess(outside(12)[0], before)

    def test_tied_seven_pairs_preserves_56p(self):
        b = Board(hand=parse('45788m1156p44s246z'), indicators=['7p'], left=51, seat=2, round=1, kyoku=2)
        b.rivers[0] = parse('8s1m4z')
        rows = options(b)
        for discard, width in (('4z', 46), ('5p', 20), ('6p', 20)):
            self.assertEqual((rows[discard]['shanten'], rows[discard]['ukeire']), (3, width))
            self.assertIn('七对', rows[discard]['routes'])
        self.assertNotIn('七对', rows['1p']['routes'])
        # Sampling can change the order of close honor discards. Both sides
        # of 56p should still be worth keeping under either evaluation path.
        report = evaluate(b, '攻守期望')
        best = report['best']
        self.assertIn(best['discard'], ('2z', '4z', '6z'))
        self.assertEqual(best['shanten'], 3)
        self.assertGreaterEqual(best['ukeire'], 45)
        scores = {c['discard']: c['utility'] for c in report['options']}
        for discard in ('5p', '6p'):
            self.assertGreater(rows['4z']['long_ev'] - rows['4z']['future_deposit'],
                               rows[discard]['long_ev'] - rows[discard]['future_deposit'])
            self.assertGreater(scores['4z'], scores[discard])

    def test_seven_pairs_live_singletons(self):
        b = Board(hand=parse('45788m1156p44s26z'), indicators=['7p'], left=51, seat=2, round=1, kyoku=2)
        b.rivers[0] = parse('8s1m44z')
        c = dict(shanten=3, discard=None)
        stock = [s['left'] for s in b.stock()]
        def plan():
            return _pair_paths(b, c, b.hand, stock, [1.]*14, 0, True, [INDEX['8p']])[0]
        mass = plan()
        n = sum(stock)
        # To reach tenpai on the third draw all three must be improvements.
        # Each hit and discard removes two live singletons (7 -> 5 -> 3 -> 1).
        self.assertEqual(min(mass), 8)
        self.assertAlmostEqual(mass[8][0], (21/n) * (15/(n-1)) * (9/(n-2)))
        stock[INDEX['6p']] = 0
        self.assertLess(plan()[8][0], mass[8][0])
        for t in ('5p', '5m', '7m'):
            stock[INDEX[t]] = 0
        self.assertFalse(plan())  # Only three live singleton types for four pairs.

    def test_pair_projection_partitions_histogram(self):
        c = dict(shanten=2, ukeire=0, waits=[], gpu_hist=[0, 0, 100])
        stock = [3] * 34
        # Synthetic mixed form. Markov mass is zero, so the GPU contributes
        # 0.6. Assign only the supported 0.2 to pairs, not all of the 0.6.
        rest = _far(c, [], stock, [1.]*9, 0, True, value=2000)
        mixed = _far(c, [], stock, [1.]*9, 0, True, value=2000, pair_paths={4: (.2, .03, 120., 4.)})
        self.assertAlmostEqual(mixed[0], rest[0] * 2/3 + .03)
        self.assertAlmostEqual(mixed[1], rest[1] * 2/3 + 120.)
        self.assertAlmostEqual(mixed[2], 4.)

    def test_wind_retention(self):
        b = Board(hand=parse('2345p345s246m1345z'), left=65)
        rows = options(b)
        # Same effective tiles and same two-draw EV, different points by role.
        for t in ('1z', '3z', '4z', '5z'):
            self.assertEqual(rows[t]['ukeire'], rows['1z']['ukeire'])
            self.assertEqual(rows[t]['ev'], 0)
        self.assertGreater(rows['3z']['long_ev'], rows['5z']['long_ev'])
        self.assertGreater(rows['4z']['long_ev'], rows['5z']['long_ev'])
        self.assertGreater(rows['5z']['long_ev'], rows['1z']['long_ev'])
        self.assertIn('连风东潜力', rows['4z']['routes'])
        b.round, b.seat = 2, 3
        rows = options(b)
        self.assertIn('场风西潜力', rows['1z']['routes'])
        self.assertIn('自风北潜力', rows['1z']['routes'])
        self.assertGreater(rows['1z']['long_ev'], rows['3z']['long_ev'])
        self.assertGreater(rows['1z']['long_ev'], rows['4z']['long_ev'])

    def test_exhausted_honor(self):
        b = Board(hand=parse('2345p345s246m1345z'), left=46)
        b.rivers[1] = parse('11z')
        rows = options(b)
        self.assertFalse(any('东' in s for s in rows['4z']['routes']))

    def test_one_away_preserves_real_double_wind(self):
        b = Board(hand=parse('123m456p789s99m134z'), left=55)
        rows = options(b)
        self.assertEqual(rows['4z']['shanten'], 1)
        self.assertGreater(rows['4z']['projected_value'], rows['1z']['projected_value'])
        self.assertGreater(rows['4z']['long_ev'], rows['1z']['long_ev'])

    def test_deferred_declaration_is_optional_and_costed(self):
        for code, sh in [('123m456p789s99m13z', 1), ('2345p345s246m134z', 3)]:
            b = Board(hand=parse(code), left=50)
            plan = options(b)['待摸']
            self.assertEqual(plan['shanten'], sh)
            self.assertGreater(plan['future_deposit'], 0)
            self.assertLessEqual(plan['future_deposit'], 1000 * (1 - plan['projected_win']))
            b.scores = [900, 25000, 25000, 49100]
            dama = options(b)['待摸']
            self.assertEqual(dama['future_deposit'], 0)
            self.assertGreaterEqual(plan['long_ev'] - plan['future_deposit'], dama['long_ev'])
            b.scores, b.left = [], 4
            self.assertEqual(options(b)['待摸']['future_deposit'], 0)

    def test_outside_hands_and_locked_melds(self):
        for code, name in [('119m19s33z', '混全带幺九'), ('119m19s99p', '纯全带幺九')]:
            b = Board(hand=parse(code), left=50)
            b.melds[0] = parse_melds('123m 789p')
            row = options(b)['待摸']
            self.assertEqual(row['shanten'], 2)
            self.assertIn(name, row['routes'])
            self.assertGreater(row['long_ev'], 0)
            self.assertEqual(row['future_deposit'], 0)
            b.melds[0] = parse_melds('123m 456p')
            row = options(b)['待摸']
            self.assertNotIn(name, row['routes'])
            self.assertEqual(row['long_ev'], 0)

    def test_preserve_closed_route(self):
        b = Board(hand=parse('2334m12345s66p11z'), left=50, incoming=3)
        b.rivers[3] = ['1m']
        rows = options(b)
        self.assertGreater(rows['跳过']['long_ev'], rows['吃']['long_ev'])
        self.assertGreater(rows['跳过']['projected_value'], rows['吃']['projected_value'])

    def test_open_no_yaku_even_with_dora(self):
        b = Board(hand=parse('456m789p45s11z'), left=40, indicators=['4s'])
        b.melds[0] = parse_melds('123m')
        row = options(b)['待摸']
        self.assertEqual(row['shanten'], 0)
        self.assertEqual((row['long_ev'], row['projected_win']), (0, 0))
        b.melds[0] = parse_melds('555z')
        row = options(b)['待摸']
        self.assertGreater(row['long_ev'], 0)
        self.assertIn('三元白刻', row['routes'])

    def test_one_draw_matches_actual_weighted_score(self):
        b = Board(hand=parse('234m456s67p11z'), left=1, honba=2, sticks=1)
        b.melds[0] = parse_melds('555z')
        row = options(b)['待摸']
        self.assertAlmostEqual(row['long_ev'], row['ev'])
        self.assertAlmostEqual(row['projected_win'], row['win2'])
        b.left = 0
        self.assertEqual(options(b)['待摸']['long_ev'], 0)

    def test_furiten_and_tsumo(self):
        b = Board(hand=parse('123456m789p45s33z'), left=40)
        self.assertGreater(options(b)['待摸']['projected_win'], options(b, False)['待摸']['projected_win'])
        b.rivers[0] = ['3s']
        self.assertAlmostEqual(options(b)['待摸']['long_ev'], options(b, False)['待摸']['long_ev'])

    def test_ready_labels(self):
        for code, expected, rejected in [
            ('1133557799m22p4s', '七对', '混一色'),
            ('1122334455667m', '清一色', '七对'),
            ('19m19p19s1234567z', '国士无双', '七对'),
            ('112233m445566p7z', '门清默听', '七对'),
            ('123456789m11z55z', '混一色', '连风东刻'),
        ]:
            row = options(Board(hand=parse(code), left=41))['待摸']
            self.assertIn(expected, row['routes'])
            self.assertNotIn(rejected, row['routes'])

    def test_histogram_and_interruption(self):
        # Isolate the histogram term. First ready after draw two (k=4).
        c = dict(shanten=2, ukeire=0, waits=[], gpu_hist=[25, 0, 75])
        stock = [3] * 34
        self.assertEqual(_far(c, [], stock, [.9]*5, 0, True)[0], 0.)
        self.assertEqual(_far(c, [], stock, [.9]*6, 0, False)[0], 0.)
        self.assertAlmostEqual(_far(c, [], stock, [.9]*6, 0, True)[0],
                               .6 * .75 * .9**5 * 5 * .56 / sum(stock))
        self.assertAlmostEqual(_far(c, [], stock, [.9]*9, 0, False)[0],
                               .6 * .75 * .9**8 * 5 / sum(stock))
        for sh in (7, 8):
            c.update(shanten=sh, gpu_hist=[0, 0, 0])
            self.assertEqual(_far(c, [], stock, [.9]*40, 0, True)[0], 0.)

    def test_histogram_missing_fallback(self):
        b = Board(hand=parse('2345p345s246m134z'), left=40)
        row = options(b)['待摸']
        stock = [s['left'] for s in b.stock()]
        self.assertGreater(row['long_ev'], 0)
        value = project(b, dict(row, gpu_hist=[10, 0, 0]), stock)['long_ev']
        self.assertAlmostEqual(value, .4 * row['long_ev'])
        fallback = project(b, dict(row, gpu_hist=[]), stock)['long_ev']
        self.assertAlmostEqual(fallback, row['long_ev'])

    def test_histogram_cost_only_on_unrecovered_sticks(self):
        c = dict(shanten=2, ukeire=0, waits=[], gpu_hist=[25, 0, 75])
        stock = [3] * 34
        # First ready at k=4. Four tiles left, three ron and one tsumo chance.
        p, gross, cost = _far(c, [], stock, [1.]*9, 0, True, reach=16000.)
        win = 1 - (1 - .56 * 5 / sum(stock))**3 * (1 - 5 / sum(stock))
        self.assertAlmostEqual(p, .6 * .75 * win)
        self.assertAlmostEqual(gross, p * 16000)
        self.assertAlmostEqual(cost, .6 * .75 * (1 - win) * 1000)
        self.assertEqual(_far(c, [], stock, [1.]*8, 0, True, reach=16000.)[2], 0)
        self.assertEqual(_far(c, [], stock, [1.]*9, 0, True, reach=1000.)[2], 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
