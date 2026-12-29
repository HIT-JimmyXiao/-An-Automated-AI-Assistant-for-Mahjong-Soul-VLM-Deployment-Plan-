"""Offline checks for immediate-riichi hidden dora on synthetic tile stocks."""
from collections import Counter
from dataclasses import replace
from itertools import combinations
from math import comb
import unittest

from engine import Board, INDEX, counts, dora, parse, parse_melds, score_win
from ura import _outcomes, ura_gain


def declared(hand='123m456p789s46s11z', indicators='7m2z'):
    return Board(hand=parse(hand), indicators=parse(indicators), seat=1, left=25,
                 riichi=[True, False, False, False])


class Ura(unittest.TestCase):
    def test_grouping_matches_physical_subsets_through_five_indicators(self):
        full = tuple(counts(parse('123m456p789s456s11z')))
        tiles = parse('44550s22m444z6z')
        stock = tuple(counts(tiles))
        tiles.remove('5s')

        def han(extra):
            return sum(full[INDEX[dora(t)]] for t in extra)

        for n in range(1, 6):
            exact = Counter(han(extra) for extra in combinations(tiles, n))
            actual = {}
            for p, extra in _outcomes(stock, full, INDEX['5s'], n):
                self.assertEqual(len(extra), n)
                self.assertTrue(all(a <= b for a, b in zip(counts(extra), counts(tiles))))
                self.assertNotIn(han(extra), actual)
                actual[han(extra)] = p
            self.assertEqual(set(actual), set(exact) - {0})
            for h, p in actual.items():
                self.assertAlmostEqual(p, exact[h] / comb(len(tiles), n), places=12)

    def check_physical_ev(self, board, releases, ron=True, furiten=False):
        # Score every winning copy and pair of hidden indicators separately.
        # This oracle never calls the grouped DP, _rates, _release or _variants.
        pool = parse('055444s29m7p2z38s')
        stock = counts(pool)
        bonus = [INDEX[dora(t)] for t in board.indicators]
        survive = [.99, .97, .94, .89, .81, .77, .70, .50, .10]
        before = board.signature()
        rows = []
        chance, payment = Counter(), Counter()
        for tile, release in releases.items():
            i = INDEX[tile]
            base = Counter()
            for j, win in enumerate(pool):
                if INDEX[win] != i:
                    continue
                rest = pool[:j] + pool[j+1:]
                for draw in (True, False):
                    points = score_win(board, board.hand, win, draw, True)
                    self.assertGreater(points, 0)
                    base[draw] += points
                    weight = 1. if draw else (release if ron and not furiten else 0.)
                    chance[draw] += weight
                    for extra in combinations(rest, 2):
                        pos = replace(board, indicators=board.indicators + list(extra))
                        delta = score_win(pos, board.hand, win, draw, True) - points
                        payment[draw] += weight * delta / comb(len(rest), 2)
            rows.append((i, stock[i], round(base[True] / stock[i]),
                         0 if furiten else round(base[False] / stock[i])))
        alive, expected = 1., 0.
        for k, cont in enumerate(survive):
            draw = k % 4 == 3
            expected += alive * payment[draw] / len(pool)
            alive *= cont * (1 - chance[draw] / len(pool))
        actual = ura_gain(board, board.hand, stock, {INDEX['0s']}, rows, bonus, survive, 3, ron)
        self.assertEqual(board.signature(), before)
        self.assertGreater(expected, 0.)
        self.assertAlmostEqual(actual, expected, places=8)

    def test_red_and_normal_winners_dora_release_multiple_waits(self):
        self.check_physical_ev(declared('123m456p789s67s11z', '4s2z'),
                               {'5s': .42 * .55, '8s': .69})

    def test_concealed_kan_gives_four_bonus_han(self):
        board = declared('456p789s46s11z')
        board.melds[0] = parse_melds('3333m')
        board.ankans[0] = ['3m']
        self.check_physical_ev(board, {'5s': .42})

    def test_furiten_and_ron_disabled_still_allow_self_draw(self):
        self.check_physical_ev(declared(), {'5s': .42}, furiten=True)
        self.check_physical_ev(declared(), {'5s': .42}, ron=False)

    def test_mangan_plateau_and_opportunity_timing(self):
        board = declared(indicators='4z9m')
        # Exactly one hidden han. Ron stays at mangan but tsumo goes to haneman.
        args = (board.hand, counts(parse('54s6z')), set(),
                [(INDEX['5s'], 1, 8000, 8000)], [INDEX['1z'], INDEX['1m']])
        self.assertEqual(ura_gain(board, *args, [1.], 3, True), 0.)
        self.assertAlmostEqual(ura_gain(board, *args, [1.], 0, True), 4000 / 3)
        self.assertEqual(ura_gain(board, *args, [0., 1.], 1, False), 0.)
        self.assertEqual(ura_gain(board, *args, [], 0, True), 0.)
        self.assertEqual(ura_gain(replace(board, indicators=[]), *args, [1.], 0, True), 0.)
        self.assertEqual(ura_gain(replace(board, riichi=[False] * 4), *args, [1.], 0, True), 0.)


if __name__ == '__main__':
    unittest.main()
