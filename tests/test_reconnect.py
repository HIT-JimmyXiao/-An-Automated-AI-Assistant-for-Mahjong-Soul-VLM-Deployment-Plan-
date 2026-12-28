"""Recovery dispatch on synthetic frames. No OCR models, windows or real input."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

import numpy as np

from autoplay import Session, recovery


CLEAR, UNKNOWN, RECONNECT, RETURN, MOVED, REPLACED = range(6)
FIRST = (640, 494)
SECOND = (523, 502)
SIZE = (1280, 720)


def frame(tag):
    # Leave both click patches unchanged, even for a different prompt. Only
    # re-reading the complete dialog can identify the change in these tests.
    img = np.zeros((SIZE[1], SIZE[0], 3), np.uint8)
    img[0, 0, 0] = tag
    return img


class ReconnectTests(unittest.TestCase):
    def setUp(self):
        self.session = Session('四人东')
        self.grab = SimpleNamespace(hwnd=11, rect=(0, 0, *SIZE), frame=Mock())
        self.clock = self.mock('autoplay.monotonic', return_value=10.)
        self.mock('autoplay.client_id', side_effect=lambda grab, *args: (grab.hwnd, 42, 3))
        self.post = self.mock('autoplay.send_local', return_value=True)
        self.mock('autoplay.recovery.modal_shape', side_effect=lambda img: bool(img[0, 0, 0]))
        self.detect = self.mock('autoplay.recovery.detect', side_effect=self.recognize)
        self.mock('table_targets.prompt_fallback', return_value=(None, None))

    def mock(self, name, **options):
        p = patch(name, **options)
        self.addCleanup(p.stop)
        return p.start()

    def recognize(self, img, lobby):
        self.assertIs(lobby, self.session.lobby)
        return {
            RECONNECT: (recovery.RECONNECT, FIRST),
            RETURN: (recovery.RETURN, SECOND),
            MOVED: (recovery.RECONNECT, (FIRST[0] + 70, FIRST[1])),
            REPLACED: (recovery.RETURN, FIRST),
        }.get(int(img[0, 0, 0]))

    def see(self, tag, *, fresh=None, after=.75):
        self.clock.return_value += after
        self.grab.frame.return_value = frame(tag if fresh is None else fresh)
        return self.session.recover(self.grab, frame(tag))

    def test_no_modal_keeps_normal_play_untouched(self):
        pending = self.session.pending = (object(), '4p', 20.)
        pair = self.session.pair = (('discard',), (415, 643), 10.)
        self.assertFalse(self.see(CLEAR))
        self.assertIs(self.session.pending, pending)
        self.assertIs(self.session.pair, pair)
        self.detect.assert_not_called()
        self.grab.frame.assert_not_called()
        self.post.assert_not_called()

    def test_two_dialogs_require_independent_observations_and_fresh_frames(self):
        for n, (tag, label, point) in enumerate([
                (RECONNECT, recovery.RECONNECT, FIRST), (RETURN, recovery.RETURN, SECOND)]):
            with self.subTest(prompt=label):
                self.detect.reset_mock()
                self.grab.frame.reset_mock()
                self.assertTrue(self.see(tag, after=1.6))
                self.assertEqual(self.post.call_count, n)
                self.grab.frame.assert_not_called()
                self.assertTrue(self.see(tag))
                self.grab.frame.assert_called_once_with()
                self.assertGreaterEqual(self.detect.call_count, 3)
                self.assertIs(self.detect.call_args.args[0], self.grab.frame.return_value)
                self.assertEqual(self.session.last, ('恢复', label))
                self.assertEqual(self.post.call_count, n+1)
                self.post.assert_called_with(11, point, SIZE)
                # Sending a click alone does not establish a successful recovery.
                self.assertEqual(self.session.recoveries, n)
        self.assertEqual(self.post.call_args_list, [call(11, FIRST, SIZE), call(11, SECOND, SIZE)])
        self.see(CLEAR, after=.08)
        self.assertFalse(self.see(CLEAR, after=.55))
        self.assertEqual(self.session.count, 2)
        self.assertEqual(self.session.recoveries, 2)
        self.assertEqual(self.session.last_recovery, recovery.RETURN)

    def test_unrecognized_modal_blocks_input_and_breaks_confirmation(self):
        for tag in (RECONNECT, UNKNOWN, UNKNOWN, RECONNECT):
            self.assertTrue(self.see(tag))
        self.post.assert_not_called()
        self.grab.frame.assert_not_called()
        self.assertTrue(self.see(RECONNECT))
        self.post.assert_called_once_with(11, FIRST, SIZE)

    def test_prompt_changes_cannot_share_the_first_observation(self):
        for tag in (RECONNECT, REPLACED, RETURN, RECONNECT, MOVED):
            self.assertTrue(self.see(tag))
        self.post.assert_not_called()
        self.grab.frame.assert_not_called()

    def test_clear_frame_or_old_observation_starts_confirmation_again(self):
        self.assertTrue(self.see(RECONNECT))
        self.assertFalse(self.see(CLEAR))
        self.assertTrue(self.see(RECONNECT))
        self.assertTrue(self.see(RECONNECT, after=6.))
        self.post.assert_not_called()
        self.assertTrue(self.see(RECONNECT))
        self.post.assert_called_once_with(11, FIRST, SIZE)

    def test_unrelated_modal_cancels_a_queued_normal_action(self):
        self.assertTrue(self.session.bind(self.grab))
        self.grab.frame.return_value = frame(UNKNOWN)
        self.assertFalse(self.session.send(self.grab, frame(CLEAR), FIRST, '跳过',
                                           ('提示', '跳过', FIRST, 0)))
        self.post.assert_not_called()

    def test_fresh_capture_must_still_show_the_same_action_and_coordinates(self):
        for change in (CLEAR, UNKNOWN, REPLACED, MOVED):
            with self.subTest(fresh=change):
                self.session = Session('四人东')
                self.grab.frame.reset_mock()
                self.assertTrue(self.see(RECONNECT))
                self.assertTrue(self.see(RECONNECT, fresh=change))
                self.grab.frame.assert_called_once_with()
                self.post.assert_not_called()
                self.assertEqual(self.session.count, 0)

    def test_recovery_clears_pre_disconnect_hand_actions(self):
        self.session.pending = (object(), '7s', 19.)
        self.session.pair = (('discard',), (390, 647), 10.)
        self.session.unreadable = (('提示', '跳过', (782, 507), 0), 10.)
        self.session.skip_visible = True
        self.assertTrue(self.see(RECONNECT))
        self.assertIsNone(self.session.pending)
        self.assertIsNone(self.session.pair)
        self.assertIsNone(self.session.unreadable)
        self.assertFalse(self.session.skip_visible)
        self.post.assert_not_called()

    def test_stop_after_match_permits_recovery_and_stays_armed(self):
        self.session.set_finish_after(True)
        with patch.object(self.session.lobby, '_title', return_value=('银之间四人东', .99)):
            self.assertTrue(self.session.lobby.note_table(frame(CLEAR)))
        self.assertTrue(self.see(RECONNECT))
        self.assertTrue(self.see(RECONNECT))
        self.post.assert_called_once_with(11, FIRST, SIZE)
        self.assertFalse(self.session.lobby.confirmed)
        self.assertTrue(self.session.finish_after.is_set())
        self.assertFalse(self.session.stopped.is_set())
        self.assertFalse(self.session.finished.is_set())

    def test_immediate_stop_between_observations_prevents_input(self):
        self.assertTrue(self.see(RECONNECT))
        self.session.stop()
        self.see(RECONNECT)
        self.post.assert_not_called()

    def test_stop_during_fresh_capture_prevents_input(self):
        def stopped_frame():
            self.session.stop()
            return frame(RECONNECT)
        self.grab.frame.side_effect = stopped_frame
        self.assertTrue(self.see(RECONNECT))
        self.see(RECONNECT)
        self.grab.frame.assert_called_once_with()
        self.post.assert_not_called()

    def test_replacement_window_cannot_inherit_or_use_the_armed_session(self):
        self.assertTrue(self.see(RETURN))
        self.grab.hwnd = 12
        self.see(RETURN)
        self.see(RETURN)
        self.post.assert_not_called()

    def test_replacement_during_final_capture_cancels_dispatch(self):
        def changed_window():
            self.grab.hwnd = 12
            return frame(RETURN)
        self.grab.frame.side_effect = changed_window
        self.assertTrue(self.see(RETURN))
        self.assertTrue(self.see(RETURN))
        self.grab.frame.assert_called_once_with()
        self.post.assert_not_called()

    def test_moved_window_requires_two_new_observations(self):
        self.assertTrue(self.see(RECONNECT))
        self.grab.rect = (100, 0, *SIZE)
        self.assertTrue(self.see(RECONNECT))
        self.post.assert_not_called()
        self.assertTrue(self.see(RECONNECT))
        self.post.assert_called_once_with(11, FIRST, SIZE)


if __name__ == '__main__':
    unittest.main()
