"""Two-stage riichi retries on a fake client, without screen or mouse access."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from autoplay import Session
from engine import Board, parse
from table_targets import (prompt_fallback, riichi_point, riichi_probe,
                           verify_riichi_button)


BUTTON = (504, 373)
TILE = (383, 444)
OFFSET = (13, 21)
POINTS = {'立直': BUTTON, '立直选牌': TILE, '等待': None, '结束': None}


class RiichiRetry(unittest.TestCase):
    def setUp(self):
        self.board = Board(hand=parse('123456m789p45s11z4p'), left=32, kyoku=1,
                           indicators=['8s'], prompts=['立直'])
        self.board._own_turn = self.board._prompt = True
        self.board._buttons = {'立直': BUTTON, '跳过': (645, 373)}
        self.board._hand_points = [(97 + 21*i, 463) for i in range(13)] + [(TILE[0], 463)]
        self.board._client_size = (940, 500)
        self.report = dict(options=[dict(action='立直', label='立直 → 切4筒', discard='4p')])
        self.session = Session('四人东', Mock())
        self.session.verified_at = 10.
        self.model = Mock()
        self.img = np.zeros((500, 940, 3), dtype=np.uint8)
        self.fresh = self.img.copy()
        self.grab = SimpleNamespace(hwnd=11, rect=(0, 0, 966, 542), offset=OFFSET,
                                    frame=lambda: self.fresh)
        self.stage = self.recheck = '立直'
        self.taps = []
        mocks = (
            ('ident', patch('autoplay.client_id', return_value=(11, 42, 3))),
            ('post', patch('autoplay.send_local', side_effect=self.post_local)),
            ('clock', patch('autoplay.monotonic', return_value=10.)),
            ('confirmed', patch.object(type(self.session.lobby), 'confirmed', True)),
            ('prompt', patch('table_targets.prompt_fallback', return_value=('', None))),
            ('probe', patch('table_targets.riichi_probe', side_effect=self.probe_frame)),
            ('verify', patch('table_targets.verify_riichi_button', side_effect=self.button_frame)),
        )
        for name, mock in mocks:
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)

    def probe_frame(self, src, before, discard, model):
        self.assertEqual(before.hand, self.board.hand)
        self.assertEqual(discard, '4p')
        self.assertIs(model, self.model)
        state = self.recheck if src is self.fresh else self.stage
        if state == 'occluded':
            return '立直选牌', None
        return state, POINTS[state]

    def button_frame(self, src, key, point, model):
        self.assertIs(src, self.fresh)
        self.assertIs(model, self.model)
        return self.recheck == '立直'

    def post_local(self, hwnd, point, size):
        self.assertEqual((hwnd, size), (11, self.grab.rect[2:]))
        # Convert back to canvas coordinates. Retrying may move a few pixels
        # within the same target. It may never hit Skip or a different tile.
        x, y = point[0] - OFFSET[0], point[1] - OFFSET[1]
        matches = [s for s, p in POINTS.items() if p and abs(x-p[0]) <= 8
                   and -8 <= y-p[1] <= (22 if s=='立直选牌' else 8)]
        self.assertEqual(matches, [self.recheck])
        self.taps.append((matches[0], self.clock.return_value))
        return True

    def declare(self):
        for t in (10., 10.25):
            self.clock.return_value = t
            self.session.table(self.grab, self.img, self.board, self.report, self.model)
            if t == 10.:
                self.post.assert_not_called()
        self.assertEqual(self.taps, [('立直', 10.25)])
        self.assertEqual(self.session.pending[1], '4p')

    def frames(self, stage, count, fresh=None):
        self.stage, self.recheck = stage, fresh or stage
        for _ in range(count):
            self.clock.return_value += .25
            self.session.followup(self.grab, self.img, self.model)

    def test_initial_button_must_still_be_present_on_fresh_frame(self):
        self.recheck = '结束'
        for _ in range(3):
            self.clock.return_value += .25
            self.session.table(self.grab, self.img, self.board, self.report, self.model)
        self.verify.assert_called()
        self.post.assert_not_called()
        self.assertIsNone(self.session.pending)

    def test_button_retries_after_old_timeout_then_switches_to_discard(self):
        self.declare()
        self.frames('立直', 36)
        self.assertGreaterEqual(len(self.taps), 3)
        self.assertTrue(all(s == '立直' for s, _ in self.taps))
        self.assertGreater(self.taps[-1][1] - self.taps[0][1], 4.5)
        self.assertTrue(all(b[1] - a[1] >= .35 for a, b in zip(self.taps, self.taps[1:])))
        self.frames('等待', 2)
        after_button = len(self.taps)
        self.frames('立直选牌', 10)
        self.assertGreater(len(self.taps), after_button)
        self.assertTrue(all(s == '立直选牌' for s, _ in self.taps[after_button:]))

    def test_transition_and_briefly_missing_highlight_do_not_lose_target(self):
        self.declare()
        self.frames('等待', 5)
        self.assertEqual(len(self.taps), 1)
        for _ in range(12):
            self.frames('立直选牌', 1)
            if len(self.taps) > 1:
                break
        self.assertEqual(len(self.taps), 2)
        self.clock.return_value += .4
        self.frames('等待', 1)
        self.assertEqual(len(self.taps), 2)
        self.frames('立直选牌', 32)
        self.assertGreaterEqual(len(self.taps), 4)
        self.assertGreater(self.taps[-1][1] - self.taps[0][1], 4.5)
        self.assertTrue(all(s == '立直选牌' for s, _ in self.taps[1:]))

    def test_new_turn_on_dispatch_frame_blocks_stale_highlight(self):
        self.declare()
        self.frames('立直选牌', 12, fresh='结束')
        self.assertEqual(len(self.taps), 1)

    def test_retries_cover_raised_and_resting_overlap_without_leaving_tile(self):
        self.declare()
        self.frames('立直选牌', 24)
        ys = [args[1][1] - OFFSET[1] for args, _ in self.post.call_args_list[1:]]
        self.assertIn(TILE[1], ys)
        self.assertIn(TILE[1]+17, ys)
        self.assertTrue(all(439 <= y <= 465 for y in ys))

    def test_picker_stays_open_while_target_is_occluded(self):
        self.declare()
        self.frames('occluded', 22)
        self.frames('立直选牌', 8, fresh='occluded')
        self.assertEqual(len(self.taps), 1)
        self.frames('立直选牌', 8)
        self.assertGreater(len(self.taps), 1)
        self.assertTrue(all(s == '立直选牌' for s, _ in self.taps[1:]))
        self.assertEqual(self.session.log.sent.call_args.args[2], '立直切4筒')

    def test_timed_out_message_may_have_entered_picker(self):
        # A delivery timeout need not mean the declaration missed.
        self.post.side_effect = lambda *args: self.post_local(*args) and False
        self.declare()
        self.assertEqual(self.session.count, 0)
        self.post.side_effect = self.post_local
        self.frames('立直选牌', 8)
        self.assertGreater(len(self.taps), 1)
        self.assertTrue(all(s == '立直选牌' for s, _ in self.taps[1:]))

    def test_a_single_faded_turn_marker_does_not_end_selection(self):
        self.declare()
        self.frames('结束', 1)
        self.frames('立直选牌', 8)
        self.assertGreater(len(self.taps), 1)
        self.assertEqual(self.taps[1][0], '立直选牌')

    def test_win_preempts_stale_riichi_step(self):
        self.declare()
        self.prompt.return_value = ('自摸', BUTTON)
        self.frames('立直选牌', 12)
        self.frames('立直', 12)
        self.assertEqual(len(self.taps), 1)

    def test_completed_hand_cannot_reactivate_an_old_target(self):
        self.declare()
        self.frames('立直选牌', 8)
        self.assertGreater(len(self.taps), 1)
        after_tile = len(self.taps)
        self.frames('结束', 8)
        self.assertIsNone(self.session.pending)
        self.frames('立直选牌', 10)
        self.frames('立直', 10)
        self.assertEqual(len(self.taps), after_tile)

    def test_stop_prevents_followup(self):
        self.declare()
        self.session.stop()
        self.frames('立直', 12)
        self.frames('立直选牌', 12)
        self.assertEqual(len(self.taps), 1)

    def test_swapped_client_cannot_receive_either_step(self):
        self.declare()
        self.ident.return_value = (11, 43, 4)
        self.frames('立直', 12)
        self.frames('立直选牌', 12)
        self.assertEqual(len(self.taps), 1)

    def test_changed_geometry_invalidates_old_canvas(self):
        self.declare()
        self.grab.offset = (14, 21)
        self.frames('立直选牌', 12)
        self.assertEqual(len(self.taps), 1)


class RiichiScreen(unittest.TestCase):
    """Use the real slot detector with a controlled center read and tile class."""
    def setUp(self):
        self.frame = np.zeros((1369, 2560, 3), np.uint8)
        self.frame[632:645, 1230:1330] = (85, 197, 246)
        self.frame[1013:1133, 1825:1956] = (65, 32, 24)
        self.frame[1050:1090, 1825:1956] = (51, 168, 235)
        self.frame[1176:1358, 1947:2063] = (221, 221, 224)
        self.before = Board(hand=parse('123456m789s23p55z5p'), left=25, kyoku=2,
                            indicators=['3z'], seat=2)
        self.before._buttons = {'立直': (1347,1050), '跳过': (1715,1050)}
        self.before._own_turn = True
        self.before._client_size = (2560,1369)
        self.before._hand_points = [(405+120*i,1267) for i in range(13)] + [(2005,1267)]
        self.model = Mock()
        self.model.predict.return_value = [('5p',.99)]
        self.model.read.return_value = self.before
        self.left = self.before.left
        def center(_, b):
            b.seat, b.kyoku, b.left = 2, 2, self.left
        p = patch('vision.read_center', side_effect=center)
        p.start()
        self.addCleanup(p.stop)

    def probe(self):
        return riichi_probe(self.frame, self.before, '5p', self.model)

    def test_requires_bright_exact_slot_and_same_five(self):
        self.assertEqual(self.probe(), ('立直选牌',(2005,1267)))
        self.frame[1176:1358, 1947:2063] = 0
        self.frame[1116:1298, 1947:2063] = 220
        self.assertEqual(self.probe(), ('立直选牌',(2005,1207)))
        for predicted in [('0p',.99), ('5p',.77), ('6p',1.)]:
            self.model.predict.return_value = [predicted]
            self.assertEqual(self.probe(), ('立直选牌',None))
        self.model.predict.return_value = [('5p',.99)]
        self.frame[1116:1298, 1947:2063] = 0
        self.frame[1176:1358, 1789:1905] = 220
        self.assertEqual(self.probe(), ('立直选牌',None))

    def test_without_back_arrow_or_changed_turn_no_selection(self):
        self.left -= 1
        self.assertEqual(self.probe(), ('结束',None))
        self.left += 1
        self.frame[632:645,1230:1330] = 0
        self.assertEqual(self.probe(), ('立直选牌',None))
        self.frame[632:645,1230:1330] = (85,197,246)
        self.frame[1013:1133,1825:1956] = 0
        self.assertIsNone(riichi_point(self.frame, self.before, '5p', self.model))
        self.frame[632:645,1230:1330] = 0
        self.assertEqual(self.probe(), ('结束',None))

    def test_unreadable_hand_never_auto_passes_riichi(self):
        raw = self.before._buttons
        with patch('table_targets._prompt_points', return_value=raw):
            self.assertEqual(prompt_fallback(self.frame), ('', None))
            self.assertEqual(prompt_fallback(self.frame, allow_riichi_pass=True),
                             ('跳过', raw['跳过']))
            raw['自摸'] = (980,1050)
            self.assertEqual(prompt_fallback(self.frame), ('自摸', (980,1050)))

    def test_fresh_declaration_needs_unchanged_hand_and_button(self):
        b = self.before
        key = (b.round,b.kyoku,b.seat,b.honba,b.left,tuple(b.hand),-1,
               ((),(),(),()),tuple(b.riichi),tuple(b._buttons),'立直 → 切5筒')
        def check():
            return verify_riichi_button(self.frame,key,(1347,1050),self.model)
        self.assertTrue(check())
        b.hand[-1] = '0p'
        self.assertFalse(check())
        b.hand[-1] = '5p'
        b._buttons['立直'] = (980,1050)
        self.assertFalse(check())
        b._buttons['立直'] = (1347,1050)
        b.rivers[0].append('5p')
        self.assertFalse(check())


if __name__ == '__main__':
    unittest.main()
