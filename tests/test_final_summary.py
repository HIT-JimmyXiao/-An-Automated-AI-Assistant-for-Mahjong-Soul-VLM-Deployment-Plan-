"""Synthetic chest and bond results. No captured frames, OCR model or client."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

import lobby
from autoplay import Session


GOLD = (80, 190, 240)
HEADINGS = ((1737, 364, 94, 4), (1852, 871, 52, 2))
CONFIRM = (2276, 1255)
ACTION = '宝匣与羁绊 · 确认'


def summary_frame():
    frame = np.zeros((1369, 2560, 3), np.uint8)
    for x, y, dx, count in HEADINGS:
        frame[y-2:y+2, x-dx-100:x-dx-3] = GOLD
        frame[y-2:y+2, x+dx+3:x+dx+100] = GOLD
        # Abstract strokes occupy 488 of 44 × 44 pixels in each cell.
        for center in range(x-22*(count-1), x+22*count, 44):
            for offset in (-14, 10):
                frame[y-18:y+18, center+offset:center+offset+4] = GOLD
            for offset in (-10, 6):
                frame[y+offset:y+offset+5, center-10:center+10] = GOLD
    return frame


class FinalSummaryTests(unittest.TestCase):
    def setUp(self):
        self.img = summary_frame()
        self.session = Session('四人东')
        self.lobby = self.session.lobby
        self.words = [('銀之間・四人東', .97), ('終局', .96)] + [('', .1)] * 7
        self.ocr = self.mock('lobby.Lobby._fixed_words',
                             side_effect=lambda img, boxes: self.words[:len(boxes)])
        self.gold = self.mock('lobby._locate_gold', side_effect=lambda img, x, *rest:
                              CONFIRM if x == CONFIRM[0] else None)
        # Any fallback to generic recognition sees a blank page.
        self.mock('lobby.Lobby._engine', return_value=Mock(return_value=([], None)))
        self.mock('autoplay.client_id', return_value=(11, 42, 3))
        self.send = self.mock('autoplay.send_local', return_value=True)
        self.clock = self.mock('autoplay.monotonic', return_value=10.)
        self.grab = SimpleNamespace(hwnd=11, rect=(0, 0, 2560, 1369),
                                    frame=Mock(return_value=self.img.copy()))

    def mock(self, name, **options):
        p = patch(name, **options)
        self.addCleanup(p.stop)
        return p.start()

    def observe_twice(self):
        self.assertIsNone(self.lobby.observe(self.img)[1])
        return self.lobby.observe(self.img.copy())

    def test_confirm_only_requires_two_matching_frames(self):
        self.assertTrue(lobby._summary_shape(self.img))
        words = self.lobby._finish_page(self.img)
        self.assertEqual({v.text for v in words}, {'银之间四人东', '终局', '宝匣与羁绊', '确认'})
        self.assertTrue(all(v.anchored for v in words))
        self.assertEqual(self.observe_twice(), (ACTION, CONFIRM))
        self.assertIsNone(self.lobby.observe(self.img)[1])

    def test_untrusted_match_or_weak_heading_is_rejected(self):
        for index, value in [(0, ('金之间四人东', .99)), (0, ('银之间四人南', .99)),
                             (0, ('银之间三人东', .99)), (0, ('银之间四人东', .89)),
                             (1, ('流局', .99)), (1, ('终局', .89))]:
            with self.subTest(reading=value):
                original = self.words[index]
                self.words[index] = value
                self.assertFalse(self.lobby._finish_page(self.img))
                self.assertIsNone(self.lobby.finish_marker(self.img, include_lobby=False))
                self.words[index] = original

    def test_confirm_button_is_mandatory(self):
        self.gold.side_effect = None
        self.gold.return_value = None
        self.assertFalse(self.lobby._finish_page(self.img))
        self.assertIsNone(self.observe_twice()[1])
        self.ocr.assert_not_called()

    def test_each_side_of_both_headings_is_required(self):
        for x, y, dx, count in HEADINGS:
            for left, right in [(x-dx-100, x-dx-3), (x+dx+3, x+dx+100)]:
                with self.subTest(y=y, left=left):
                    broken = self.img.copy()
                    broken[y-2:y+2, left:right] = 0
                    self.assertFalse(lobby._summary_shape(broken))
                    self.assertFalse(self.lobby._finish_page(broken))
            for i in range(count):
                with self.subTest(y=y, missing_character=i):
                    broken = self.img.copy()
                    left = x-22*count+44*i
                    broken[y-22:y+22, left:left+44] = 0
                    self.assertFalse(lobby._summary_shape(broken))

    def test_ambiguous_replay_never_falls_back_to_confirmation(self):
        self.img[1215:1295, 1780:1860] = (180, 90, 55)
        self.assertFalse(self.lobby._finish_page(self.img))
        self.img[1215:1295, 1780:2048] = (180, 90, 55)
        self.words[7:] = [('再來一場', .97), ('再来一场', .89)]
        self.assertFalse(self.lobby._finish_page(self.img))

    def test_verified_blue_replay_takes_priority_over_summary(self):
        self.img[1215:1295, 1780:2048] = (180, 90, 55)
        self.words[7:] = [('再來一場', .97), ('再来一场', .95)]
        self.assertEqual(self.observe_twice(), ('银之间四人东 · 再来一场', (1914, 1255)))
        self.assertEqual(len(self.ocr.call_args.args[1]), 9)

    def test_stop_after_match_leaves_summary_open(self):
        self.session.set_finish_after(True)
        with patch.object(self.lobby, 'observe') as propose:
            self.session.menu(self.grab, self.img)
            self.assertFalse(self.session.stopped.is_set())
            self.clock.return_value += .8
            self.session.menu(self.grab, self.img.copy())
            self.assertTrue(self.session.finished.is_set() and self.session.stopped.is_set())
            propose.assert_not_called()
        self.send.assert_not_called()
        self.grab.frame.assert_not_called()

    def test_fresh_frame_missing_heading_cancels_unchanged_button(self):
        # The button patch stays identical. Only a fresh layout check can veto it.
        self.grab.frame.return_value[840:900, 1650:2050] = 0
        self.session.menu(self.grab, self.img)
        self.send.assert_not_called()
        self.clock.return_value += .8
        self.session.menu(self.grab, self.img.copy())
        self.grab.frame.assert_called_once_with()
        self.send.assert_not_called()
        self.assertEqual(self.session.count, 0)

    def test_unchanged_fresh_frame_allows_one_confirm(self):
        self.session.menu(self.grab, self.img)
        self.send.assert_not_called()
        self.clock.return_value += .8
        self.session.menu(self.grab, self.img.copy())
        self.grab.frame.assert_called_once_with()
        self.send.assert_called_once_with(11, CONFIRM, (2560, 1369))

    def test_result_chain_confirms_then_uses_newly_visible_replay(self):
        # The intervening page can be almost identical to the final page.
        # Only the newly rendered blue button enables a rematch proposal.
        self.session.awaiting = ('段位分 · 确认', 5., (), (), (),
                                 np.zeros((90, 160, 3), np.uint8), self.img.shape[:2])
        for at in (10., 11.):
            self.clock.return_value = at
            self.session.menu(self.grab, self.img)
        self.assertEqual(self.session.last_feedback, '画面已变 · 段位分 · 确认')
        self.assertEqual(self.send.call_count, 1)
        self.img[1215:1295, 1780:2048] = (180, 90, 55)
        self.grab.frame.return_value = self.img.copy()
        self.words[7:] = [('再來一場', .97), ('再来一场', .95)]
        for at in (12., 13.):
            self.clock.return_value = at
            self.session.menu(self.grab, self.img)
        self.assertEqual(self.send.call_count, 2)
        self.send.assert_called_with(11, (1914, 1255), (2560, 1369))

    def test_retries_require_new_evidence_and_backoff(self):
        for at in (10., 11., 17., 18., 24., 25., 33., 34.):
            self.clock.return_value = at
            with patch('lobby.monotonic', return_value=at):
                self.session.menu(self.grab, self.img)
        self.assertEqual(self.send.call_count, 2)
        self.grab.frame.return_value[840:900, 1650:2050] = 0
        for at in (40., 41.):
            self.clock.return_value = at
            with patch('lobby.monotonic', return_value=at):
                self.session.menu(self.grab, self.img)
        self.assertEqual(self.send.call_count, 2)
        self.grab.frame.return_value = self.img.copy()
        for at in (43., 44.):
            self.clock.return_value = at
            with patch('lobby.monotonic', return_value=at):
                self.session.menu(self.grab, self.img)
        self.assertEqual(self.send.call_count, 3)


if __name__ == '__main__':
    unittest.main()
