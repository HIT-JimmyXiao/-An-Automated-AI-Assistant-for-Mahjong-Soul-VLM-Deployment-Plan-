"""Synthetic WebGL call banners through legal move selection. No client or input."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

from actions import own_kans, reactions
from autoplay import Session, plan
from engine import Board, analyze, parse
from melds import find_prompt
from table_targets import attach, buttons, prompt_fallback
from vision import normalized


SKIP, KAN, PON = (1715, 1050), (1347, 1050), (980, 1050)
MAUVE = (114, 52, 127)  # B < R, the old blue-dominant kan test misses this.
INK = (195, 170, 191)


def paint(region, rows, width, color=INK):
    bits = (np.array(rows)[:, None] >> np.arange(width - 1, -1, -1)) & 1
    mask = cv2.resize(bits.astype(np.uint8), region.shape[1::-1], interpolation=cv2.INTER_NEAREST)
    region[mask != 0] = color


def banners(own=False):
    frame = np.zeros((1369, 2560, 3), np.uint8)
    paint(frame[970:1090, 1610:1820],
          [0, 0xa04, 0xf0e, 0x1f22, 0xf26, 0x1b26, 0x102, 0], 14, (165, 193, 215))
    frame[980:1097, 1225:1469] = MAUVE
    # A stylized single glyph, with small differences from the detector template.
    paint(frame[965:1093, 1235:1459],
          [0, 0, 0x2c0, 0x760, 0x7e0, 0x7c0, 0x60, 0], 16)
    if own:
        frame[632:645, 1230:1330] = (110, 230, 255)
    else:
        frame[1000:1097, 858:1102] = (137, 91, 10)
        frame[1012:1050, 945:1015] = INK
    return frame


def observe(board, frame, *, halo=True):
    # The green marker identifies an offer from the player across the table.
    regions = []
    if board.rivers[2]:
        regions.append((2, 0, (1200, 300, 60, 80), 0, False))
        if halo:
            frame[290:300, 1200:1260] = (70, 234, 115)
    find_prompt(frame, board, regions)
    details = [('hand', (346 + 120*i, 1176, 116, 182), tile, .98)
               for i, tile in enumerate(board.hand)]
    attach(frame, frame, 0, board, details)


def offer(tile='8m', *, halo=True):
    board = Board(hand=parse('12677888m6s7z'), indicators=['1z'], kyoku=1, left=44)
    board.melds[0] = [parse('222z')]
    board.rivers[2] = [tile]
    observe(board, banners(), halo=halo)
    return board


class KanPromptTests(unittest.TestCase):
    def test_webgl_kan_then_pon_at_multiple_sizes(self):
        image = banners()
        for width, height in [(2560, 1369), (1280, 685), (930, 498)]:
            with self.subTest(size=(width, height)):
                src = cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA)
                frame, _ = normalized(src)
                self.assertEqual(buttons(frame, False), {'跳过': SKIP, '杠': KAN, '碰': PON})
                self.assertEqual(prompt_fallback(src)[0], '跳过')

    def test_abortive_draw_uses_same_background_but_two_glyphs(self):
        frame = banners(own=True)
        frame[965:1097, 1225:1469] = MAUVE
        paint(frame[965:1093, 1235:1459],
              [0, 0xc18, 0xc38, 0x2c1c, 0x2c74, 0x7d3c, 0, 0], 16)
        self.assertEqual(buttons(frame, True), {'跳过': SKIP, '流局': KAN})

    def test_unreadable_kan_does_not_expose_the_next_slot(self):
        for kind in ('blank', 'stripe', 'faded', 'half', 'no_skip'):
            with self.subTest(kind=kind):
                frame = banners()
                region = frame[965:1097, 1225:1469]
                if kind in ('blank', 'stripe'):
                    region[:] = MAUVE
                    if kind == 'stripe':
                        frame[1000:1020, 1250:1444] = INK
                elif kind == 'faded':
                    region[:] = cv2.convertScaleAbs(region, alpha=.55)
                elif kind == 'half':
                    frame[965:1097, 1347:1469] = MAUVE
                else:
                    frame[970:1090, 1610:1820] = 0
                self.assertEqual(buttons(frame, False), {} if kind == 'no_skip' else {'跳过': SKIP})
                self.assertEqual(prompt_fallback(frame), ('', None))

    def test_legal_offer_routes_each_recommendation_and_waits_for_rinshan(self):
        board = offer()
        self.assertEqual(board.incoming, 2)
        self.assertEqual(board._buttons, {'跳过': SKIP, '杠': KAN, '碰': PON})
        report = analyze(board, '自摸期望')
        by_op = {c['action']: c for c in report['options']}
        self.assertEqual(set(by_op), {'大明杠', '碰', '跳过'})
        self.assertTrue(by_op['大明杠']['rinshan'])
        self.assertIsNone(by_op['大明杠']['discard'])
        self.assertIsNotNone(by_op['碰']['discard'])
        for op, point in [('大明杠', KAN), ('碰', PON), ('跳过', SKIP)]:
            with self.subTest(action=op):
                # Vary the ranking without assuming a particular EV policy.
                options = sorted(report['options'], key=lambda c: c['action'] != op)
                ranked = dict(report, options=options, best=options[0])
                self.assertEqual(plan(board, ranked), (by_op[op]['label'], point, None))

        post = next(c for op, c, _, _ in reactions(board) if op == '大明杠')
        self.assertEqual(post.melds[0][-1], parse('8888m'))
        self.assertEqual(post.taken[2], ['8m'])
        self.assertFalse(post.rivers[2])
        self.assertEqual(len(post.hand), 7)
        # Even an active seat marker and a stale discard recommendation must
        # not trigger a discard before the replacement tile arrives.
        frame = np.zeros((1369, 2560, 3), np.uint8)
        frame[632:645, 1230:1330] = (110, 230, 255)
        stale = dict(options=[dict(action='切牌', label='切1万', discard='1m')])
        observe(post, frame)
        self.assertTrue(post._own_turn)
        self.assertIsNone(plan(post, stale)[1])
        post.hand.append('3p')
        post.indicators.append('4s')
        observe(post, frame)
        self.assertEqual(plan(post, stale), ('切1万', post._hand_points[0], None))

    def test_banners_do_not_authorize_an_unverified_or_illegal_kan(self):
        for board, expected in [(offer(halo=False), {'跳过'}), (offer('7m'), {'跳过', '碰'}),
                                (offer('6p'), {'跳过'})]:
            with self.subTest(incoming=board.incoming, river=board.rivers[2]):
                self.assertEqual(set(board._raw_buttons), {'杠', '碰', '跳过'})
                self.assertEqual(set(board._buttons), expected)
                self.assertIsNone(plan(board, dict(options=[dict(action='大明杠', label='大明杠8万')]))[1])

    def test_own_closed_and_added_kan(self):
        for op, hand in [('暗杠', '126778888m6s7z'), ('加杠', '12677888m6s7z2z')]:
            with self.subTest(action=op):
                board = Board(hand=parse(hand), indicators=['1z'], kyoku=1, left=44)
                board.melds[0] = [parse('222z')]
                observe(board, banners(own=True))
                self.assertEqual(board._buttons, {'跳过': SKIP, '杠': KAN})
                self.assertEqual([name for name, *_ in own_kans(board)], [op])
                choice = dict(action=op, label=op)
                self.assertEqual(plan(board, dict(options=[choice])), (op, KAN, None))


class KanDispatchTests(unittest.TestCase):
    def setUp(self):
        self.image = banners()
        self.current = self.image.copy()
        self.grab = SimpleNamespace(hwnd=11, rect=(0, 0, 2560, 1400), offset=(0, 31),
                                    frame=lambda: self.current)
        self.board = offer()
        self.session = Session('四人东')
        self.session.verified_at = 10.
        for field, mock in [('client', patch('autoplay.client_id', return_value=(11, 42, 3))),
                            ('post', patch('autoplay.send_local', return_value=True)),
                            ('clock', patch('autoplay.monotonic', return_value=10.)),
                            ('confirmed', patch.object(type(self.session.lobby), 'confirmed', True))]:
            setattr(self, field, mock.start())
            self.addCleanup(mock.stop)

    def dispatch(self, op):
        choice = dict(action=op, label=op + '8万' if op in ('碰', '大明杠') else op)
        if op == '立直':
            choice.update(discard='1m', label='立直 → 切1万')
        for _ in range(2):
            self.session.table(self.grab, self.image, self.board, dict(options=[choice]))

    def test_verified_points_reach_the_bound_client_once(self):
        for op, point in [('大明杠', KAN), ('碰', PON), ('跳过', SKIP)]:
            with self.subTest(op=op):
                self.clock.return_value += 2
                self.dispatch(op)
                self.post.assert_called_once_with(11, (point[0], point[1]+31), (2560, 1400))
                self.post.reset_mock()

    def test_skip_and_pon_cannot_hide_a_changed_kan(self):
        for change in ('gone', 'replaced', 'swapped', 'wrong_point'):
            with self.subTest(change=change):
                self.board = offer()
                self.current = self.image.copy()
                if change == 'gone':
                    self.current[965:1097, 1225:1469] = 0
                elif change == 'replaced':
                    self.current[980:1097, 1225:1469] = (70, 114, 36)
                    self.current[1012:1050, 1300:1370] = INK
                elif change == 'swapped':
                    self.current[965:1097, 1225:1469] = self.image[965:1097, 858:1102]
                    self.current[965:1097, 858:1102] = self.image[965:1097, 1225:1469]
                else:
                    self.board._buttons['杠'] = PON
                if change == 'wrong_point':
                    self.dispatch('大明杠')
                else:
                    self.dispatch('跳过')
                    self.dispatch('碰')
                self.post.assert_not_called()

    def test_riichi_with_kan_requires_the_riichi_slot(self):
        self.board = Board(hand=parse('111124m456p789s22z'), indicators=['1z'], kyoku=1, left=44)
        self.image = banners(own=True)
        self.image[1000:1097, 858:1102] = (23, 90, 207)
        self.image[1012:1050, 945:1015] = INK
        observe(self.board, self.image)
        self.assertEqual(self.board._buttons, {'跳过': SKIP, '杠': KAN, '立直': PON})
        self.current = self.image.copy()
        self.current[1000:1097, 858:1102] = 0
        self.dispatch('立直')
        self.post.assert_not_called()
        self.assertIsNone(self.session.pending)
        self.current = self.image.copy()
        self.dispatch('立直')
        self.post.assert_called_once_with(11, (980, 1081), (2560, 1400))
        self.assertEqual(self.session.pending[1], '1m')

    def test_new_win_preempts_the_kan_then_gets_its_own_confirmation(self):
        self.current[980:1097, 491:735] = (38, 38, 150)
        paint(self.current[955:1091, 517:709],
              [0, 0, 0x300, 0xf00, 0x378, 0x7f8, 0xfd8, 0x578, 0, 0, 0, 0], 16, (44, 182, 250))
        self.dispatch('大明杠')
        self.post.assert_not_called()
        self.assertIn('和牌', self.session.status)
        self.session.fast_win(self.grab, self.current)
        self.post.assert_not_called()
        self.session.fast_win(self.grab, self.current)
        self.post.assert_called_once_with(11, (613, 1081), (2560, 1400))

    def test_retry_checks_the_current_offer_and_client_again(self):
        self.dispatch('跳过')
        self.post.assert_called_once()
        self.post.reset_mock()
        self.clock.return_value = 10.2
        self.dispatch('跳过')
        self.post.assert_not_called()
        self.clock.return_value = 11.5
        self.current = banners(own=True)
        self.dispatch('跳过')
        self.post.assert_not_called()
        self.current = self.image.copy()
        self.client.side_effect = lambda grab, point=None: (99 if point else 11, 42, 3)
        self.dispatch('跳过')
        self.post.assert_not_called()
        self.client.side_effect = None
        self.dispatch('跳过')
        self.post.assert_called_once_with(11, (1715, 1081), (2560, 1400))
        self.assertEqual(self.session.retries, 1)


if __name__ == '__main__':
    unittest.main()
