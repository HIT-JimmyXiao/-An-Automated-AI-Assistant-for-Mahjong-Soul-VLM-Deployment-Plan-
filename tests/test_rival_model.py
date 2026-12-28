"""Local, deterministic tests for the CPU/CUDA release-table contract."""
from math import comb
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
import numpy as np

from engine import Board, INDEX, parse, parse_melds
from offense import _release
from rival_model import release_table, _match_chances


class TestRival(unittest.TestCase):
    def setUp(self):
        self.b = Board(hand=parse('123567m467p2289s'), seat=3, round=0, left=50)

    def test_interface_and_no_mutation(self):
        b = self.b
        key = b.signature()
        counts = [s['left'] for s in b.stock()]
        x = release_table(b, counts)
        self.assertEqual(x.shape, (3, 34))
        self.assertTrue(x.flags.c_contiguous)
        self.assertEqual(x.dtype, np.float32)
        self.assertEqual(x.nbytes, 3 * 34 * 4)
        self.assertEqual(b.signature(), key)
        for stock in (b.stock(), tuple(counts), np.array(counts, dtype=np.uint8)):
            np.testing.assert_array_equal(release_table(b, stock), x)
        for i in (INDEX['1m'], INDEX['4p'], INDEX['4z']):
            self.assertAlmostEqual(x[0, i], _release(i, []), places=6)
        self.assertEqual(x.ravel()[34 + INDEX['2z']], x[1, INDEX['2z']])
        x[1, :] = 0
        self.assertGreater(release_table(b, counts)[1].min(), 0)

    def test_winds_are_relative_to_each_rival(self):
        b = self.b
        x = release_table(b, b.stock())
        east, south, west, north = range(27, 31)
        # We sit North. The player on the right sits East and has double East.
        self.assertLess(x[0, east], x[1, east])
        self.assertLess(x[1, east], x[1, north])
        self.assertLess(x[1, south], x[1, north])
        self.assertLess(x[2, west], x[2, north])
        self.assertLess(x[0, INDEX['5z']], x[0, north])
        b.round = 1
        y = release_table(b, b.stock())
        self.assertLess(y[1, south], y[2, south])
        self.assertLess(x[0, east], y[0, east])

    def test_riichi_tsumogiri_and_genbutsu(self):
        b = self.b
        b.indicators = ['3m']
        b.rivers[1] = ['4m']
        b.riichi[1] = True
        x = release_table(b, b.stock())
        np.testing.assert_array_equal(x[0], np.ones(34, np.float32))
        # The earlier discarder is not forbidden from discarding it again.
        b.riichi[1] = False
        y = release_table(b, b.stock())
        self.assertGreater(y[0, INDEX['4m']], 0)
        self.assertGreater(y[0, INDEX['4m']], y[1, INDEX['4m']])

    def test_other_players_prefer_safe_against_our_declaration(self):
        b = self.b
        b.riichi[0] = True
        b.taken[0] = ['4s']
        x = release_table(b, b.stock())
        self.assertTrue(np.all(x[:, INDEX['4s']] > x[:, INDEX['6s']]))

    def test_flush_and_contradiction(self):
        b = self.b
        # Two manzu melds and no manzu discards supply coherent evidence.
        b.melds[2] = parse_melds('123m 456m')
        b.rivers[2] = parse('123p345s')
        x = release_table(b, b.stock())
        self.assertLess(x[1, INDEX['7m']], .60*x[1, INDEX['7s']])
        self.assertLess(x[1, INDEX['7m']], x[0, INDEX['7m']])
        b.melds[2] = parse_melds('123m 456p')
        y = release_table(b, b.stock())
        self.assertAlmostEqual(y[1, INDEX['7m']], y[1, INDEX['7s']])

    def test_dora_and_red(self):
        b = self.b
        baseline = release_table(b, b.stock())
        b.indicators = ['3p']
        once = release_table(b, b.stock())
        b.indicators.append('3p')
        twice = release_table(b, b.stock())
        i = INDEX['4p']
        self.assertLess(once[0, i], baseline[0, i])
        self.assertLess(twice[0, i], once[0, i])
        self.assertLess(baseline[0, INDEX['5p']], _release(INDEX['5p'], []))
        b.rivers[3] = ['0p']
        after = release_table(b, b.stock())
        self.assertAlmostEqual(after[0, INDEX['5p']], _release(INDEX['5p'], []), places=6)

    def test_hypergeometric_and_low_stock(self):
        for size, hidden in ((122, 13), (77, 10), (41, 1)):
            for n, p in enumerate(_match_chances(size, hidden)):
                if n:
                    self.assertAlmostEqual(p, 1-comb(size-n, hidden)/comb(size-1, hidden))
        live = [4]*34
        lone = live[:]
        lone[27] = 1
        self.assertLess(release_table(self.b, live)[0, 27], release_table(self.b, lone)[0, 27])

    def test_bounds_and_physical_probability(self):
        b = self.b
        b.indicators = parse('7777z')
        b.melds[1] = parse_melds('234m 567m 789m')
        b.rivers[1] = parse('1188p2244s')
        for stock in ([4]*34, [0]*34, [1]+[0]*33):
            x = release_table(b, stock)
            self.assertTrue(np.isfinite(x).all())
            self.assertTrue(np.all((x >= np.float32(.04)) & (x <= 1)))
            self.assertTrue(np.all(x @ stock <= sum(stock)))
        dead = [4]*34
        dead[0] = 0
        self.assertTrue(np.all((release_table(b, dead) * dead)[:, 0] == 0))

    def test_reject_invalid_input(self):
        for stock in ([0]*33, [1]*35, [-1]*34, [5]*34, [.5]*34, [np.nan]*34,
                      np.zeros((34, 2)), self.b.stock()[::-1]):
            with self.assertRaises(ValueError):
                release_table(self.b, stock)


if __name__ == '__main__':
    unittest.main(verbosity=2)
