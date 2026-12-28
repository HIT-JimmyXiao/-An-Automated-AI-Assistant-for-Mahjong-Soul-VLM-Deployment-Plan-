"""Deterministic offline scenarios for the public-information risk estimator."""
import sys
import unittest
from pathlib import Path

from engine import Board, INDEX, danger, parse, parse_melds
from defense import expected_loss


class DefenseTests(unittest.TestCase):
    def setUp(self):
        self.b = Board(hand=parse('345m345p345s12345z'))

    def risks(self, tile):
        self.assertEqual(self.b.check(), '')
        return danger(INDEX[tile], self.b, [r['left'] for r in self.b.stock()])

    def test_safe_is_per_player_and_keeps_claimed_discards(self):
        self.b.riichi[1] = True
        self.b.rivers[1] = ['0m']
        self.b.taken[2] = ['5m']
        self.b.melds[3] = [parse('456m')]
        risks = self.risks('5m')
        self.assertEqual([r['player'] for r in risks], [1, 2, 3])
        self.assertEqual([r['index'] for r in risks[:2]], [0, 0])
        self.assertGreater(risks[2]['deal_in'], 0.)
        self.assertEqual(expected_loss(risks), risks[2]['cost'] * risks[2]['deal_in'])
        self.b.rivers[3] = ['5m']
        self.assertEqual(expected_loss(self.risks('5m')), 0.)
        self.assertEqual(expected_loss([]), 0.)

    def test_riichi_wall_and_suji(self):
        opening = expected_loss(self.risks('5m'))
        self.assertLess(opening, 15.)
        self.b.left = 20
        self.assertGreater(expected_loss(self.risks('5m')), opening)
        self.b.riichi[1] = True
        middle = self.risks('5m')[0]
        self.assertGreater(expected_loss([middle]), 400.)
        self.b.rivers[1] = parse('28m')
        suji = self.risks('5m')[0]
        self.assertLess(suji['deal_in'], middle['deal_in'])
        self.b.rivers[2] = parse('4446666m')
        wall = self.risks('5m')[0]
        self.assertLess(wall['deal_in'], suji['deal_in'])
        self.assertGreater(wall['deal_in'], 0.)

    def test_flush_inference_and_genbutsu_override(self):
        self.b.rivers[1] = parse('123p789s127z')
        self.b.melds[1] = parse_melds('123m 456m')
        hot = self.risks('5m')[0]
        cool = self.risks('5p')[0]
        self.assertGreater(hot['deal_in'], cool['deal_in'] * 4)
        self.assertGreater(hot['cost'], cool['cost'])
        self.assertGreater(expected_loss([hot]), 500)
        self.b.rivers[1] += ['5m']
        self.assertEqual(self.risks('5m')[0]['deal_in'], 0.)

    def test_mixed_flush_and_contradicting_evidence(self):
        self.b.rivers[1] = parse('123p789s12z')
        self.b.melds[1] = parse_melds('123m 456m 789m')
        pure_honor = self.risks('5z')[0]
        self.b.melds[1][-1] = parse('777z')
        mixed_honor = self.risks('5z')[0]
        self.assertGreater(mixed_honor['deal_in'], pure_honor['deal_in'])
        self.assertIn('混一色', mixed_honor['why'])
        self.b.melds[1][-1] = parse('789p')
        self.assertNotIn('染', self.risks('5m')[0]['why'])
        self.b.rivers[1] = parse('134p679s12z')
        self.assertEqual(self.risks('5m')[0]['deal_in'], self.risks('5s')[0]['deal_in'])

    def test_value_sets_bonus_and_honba(self):
        self.b.seat = 3  # Player 1 is dealer in East round.
        self.b.melds[1] = parse_melds('111z')
        double = self.risks('5m')[0]
        self.assertIn('役牌2番', double['why'])
        self.b.round = 1
        single = self.risks('5m')[0]
        self.assertLess(single['cost'], double['cost'])
        self.b.indicators = ['4z']
        bonus = self.risks('5m')[0]
        self.assertGreater(bonus['cost'], double['cost'])
        self.assertIn('明宝3', bonus['why'])
        self.b.honba, self.b.sticks = 2, 3
        self.assertEqual(self.risks('5m')[0]['cost'] - bonus['cost'], 600)

    def test_last_copy_cannot_complete_open_honor_wait(self):
        self.b.rivers[2] = parse('555z')
        self.b.melds[1] = parse_melds('111z 222z 123m 456m')
        self.assertEqual(self.risks('5z')[0]['deal_in'], 0.)
        self.assertGreater(self.risks('5z')[2]['deal_in'], 0.)


if __name__ == '__main__':
    unittest.main(verbosity=2)
