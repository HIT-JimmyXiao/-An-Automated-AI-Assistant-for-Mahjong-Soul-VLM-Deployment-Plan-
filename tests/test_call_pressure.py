"""Offline call-tempo regressions plus a physical-tile enumeration oracle."""
from itertools import combinations
import json
import unittest

from call_pressure import _opportunity, pressure
from engine import Board, INDEX, counts, parse, parse_melds


class CallPressureTests(unittest.TestCase):
    def board(self, p=1, groups='555z'):
        b = Board(hand=parse('123p456s147m23z67z'), left=45)
        b.melds[p] = parse_melds(groups)
        self.assertFalse(b.check())
        return b

    def test_physical_subsets_no_chi_or_kan_double_count(self):
        # Overlapping sequences, triplets, edges and a neighboring suit.
        pool = [INDEX[t] for t in parse('12333456m89m122p')]
        stock = counts(parse('12333456m89m122p'))
        hands = list(combinations(pool, 5))
        for i in range(12):
            pon = chi = 0
            for hand in hands:
                if hand.count(i) >= 2:
                    pon += 1
                elif any(i+a in hand and i+b in hand and (i+a)//9 == (i+b)//9 == i//9
                         for a, b in ((-2, -1), (-1, 1), (1, 2))):
                    chi += 1
            p, c = _opportunity(stock, len(pool), 5, i, True)
            self.assertAlmostEqual(p, pon / len(hands))
            self.assertAlmostEqual(c, chi / len(hands))
            self.assertEqual(_opportunity(stock, len(pool), 5, i, False), (p, 0.))

    def test_closed_or_riichi_or_empty_wall(self):
        b = self.board(groups='4444z')
        b.ankans[1] = ['4z']
        self.assertFalse(b.check())
        self.assertEqual(pressure(b, b.stock())['pace'], 0.)
        b.melds[1].append(parse('555z'))
        self.assertEqual(pressure(b, b.stock())['players'][0]['calls'], 1)
        for riichi, left in ((True, 45), (False, 0)):
            b.riichi[1], b.left = riichi, left
            r = pressure(b, b.stock())
            self.assertEqual(r['pace'], 0.)
            self.assertFalse(any(r['feed']))

    def test_only_next_player_can_chi_no_wrap_or_honors(self):
        for p in (1, 2, 3):
            b = self.board(p)
            stock = counts(parse('444m666m99m1p222z444z'))
            feed = pressure(b, stock)['feed']
            self.assertEqual(feed[INDEX['5m']] > 0., p == 1)
            self.assertEqual(feed[INDEX['1p']], 0.)
            self.assertEqual(feed[INDEX['3z']], 0.)
            self.assertGreater(feed[INDEX['2z']], 0.)

    def test_tempo_uses_frequency_recent_call_and_multiple_rivals(self):
        b = self.board()
        def pace():
            return pressure(b, b.stock())['pace']
        single = pace()
        b.left = 24
        self.assertLess(pace(), single)
        b.left = 45
        b.events = [dict(player=1, op='暗杠')]
        self.assertEqual(pace(), single)
        b.events = [dict(player=1, op='碰')] * 2
        recent = pace()
        self.assertGreater(recent, single)
        b.events.pop()
        self.assertEqual(pace(), recent)
        b.events.clear()
        b.melds[1].append(parse('567m'))
        two = pace()
        self.assertGreater(two, recent)
        b.melds[3].append(parse('888s'))
        self.assertGreater(pace(), two)
        before = b.signature()
        r = pressure(b, b.stock())
        self.assertEqual(r, pressure(b, [row['left'] for row in b.stock()]))
        self.assertEqual(before, b.signature())
        self.assertEqual(len(r['feed']), 34)
        self.assertTrue(all(0 <= x <= 1 for x in [r['pace'], *r['feed']]))
        json.dumps(r, allow_nan=False)

    def test_visible_flush_and_discards_affect_feed_not_ron(self):
        b = self.board(2, '123m 456m')
        b.rivers[2] = parse('234p345s')
        left = [3] * 34
        feed = pressure(b, left)['feed']
        self.assertGreater(feed[INDEX['8m']], feed[INDEX['8p']])
        b.taken[2] = ['8m']
        after = pressure(b, left)['feed'][INDEX['8m']]
        self.assertGreater(after, 0.)
        self.assertLess(after, feed[INDEX['8m']])
        left[INDEX['8m']] = 1
        self.assertEqual(pressure(b, left)['feed'][INDEX['8m']], 0.)

    def test_four_revealed_sets_leave_no_material_for_a_call(self):
        b = self.board(1, '123m 456p 789s 555z')
        r = pressure(b, b.stock())
        self.assertGreater(r['pace'], .7)
        self.assertFalse(any(r['feed']))


if __name__ == '__main__':
    unittest.main()
