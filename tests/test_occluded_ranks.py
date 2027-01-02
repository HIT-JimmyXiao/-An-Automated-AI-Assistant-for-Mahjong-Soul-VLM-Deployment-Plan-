"""Synthetic final standings with the room name hidden by character artwork."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

from autoplay import Session
from lobby import Lobby, _rank_layout


CONFIRM = (2276, 1255)
SCORES = ('40100', '27400', '20300', '12200')


class OccludedRanksTests(unittest.TestCase):
    def setUp(self):
        self.img = np.zeros((1369, 2560, 3), np.uint8)
        self.lobby = Lobby('四人东')
        self.words = [('八間·四東', .65), ('終局', .95), ('', .1)]
        self.words.extend((score, .99) for score in SCORES)
        self.words.extend([('再來一場', .98), ('再來一場', .99)])
        self.clock = self.mock('lobby.monotonic', return_value=100.)
        self.layout = self.mock('lobby._rank_layout', return_value=True)
        self.gold = self.mock('lobby._locate_gold', side_effect=lambda img, x, *rest:
                              CONFIRM if x == CONFIRM[0] else None)
        self.title = self.mock('lobby.Lobby._title', return_value=('银之间四人东', .99))
        self.mock('lobby.Lobby._fixed_words', side_effect=lambda img, boxes: self.words[:len(boxes)])
        # The fallback detector sees no text. Never load a real OCR engine.
        self.mock('lobby.Lobby._engine', return_value=Mock(return_value=([], None)))
        self.mock('lobby._layout', return_value=[])

    def mock(self, name, **options):
        p = patch(name, **options)
        self.addCleanup(p.stop)
        return p.start()

    def verify_table(self):
        self.assertTrue(self.lobby.note_table(self.img))
        self.assertTrue(self.lobby.confirmed)

    def assert_no_action(self):
        self.assertFalse(self.lobby._finish_page(self.img))
        self.assertIsNone(self.lobby.observe(self.img)[1])
        self.clock.return_value += .8
        self.assertIsNone(self.lobby.observe(self.img.copy())[1])

    def test_recent_verified_table_can_confirm_only_after_two_frames(self):
        self.verify_table()
        self.clock.return_value += 15.
        result = self.lobby._finish_page(self.img)
        self.assertEqual({v.text for v in result}, {'银之间四人东', '终局', '最终顺位', '确认'})
        self.assertTrue(all(v.anchored for v in result))
        self.assertIsNone(self.lobby.observe(self.img)[1])
        self.clock.return_value += .8
        self.assertEqual(self.lobby.observe(self.img.copy()), ('最终顺位 · 确认', CONFIRM))
        self.assertIsNone(self.lobby.observe(self.img)[1])
        self.assertEqual(self.lobby._verified, 100.)

    def test_partial_title_must_not_contradict_the_table(self):
        self.verify_table()
        for name in ('金之間·四東', '銀之間·四南', '間·三東', '玉之間', '取消'):
            with self.subTest(current=name):
                self.words[0] = (name, .67)
                self.assert_no_action()

    def bright_standings(self):
        self.words[:2] = [('', 0.), ('终人', .58)]
        self.img[65:151, 1170:1330] = (253, 244, 231)
        for x in (1205, 1265):
            self.img[80:132, x:x+20] = (239, 240, 248)
        for x, y, r in ((1917, 298, 29), (1916, 572, 23),
                        (2040, 805, 23), (2164, 1035, 23)):
            cv2.circle(self.img, (x, y), r, (65, 120, 210), -1)
            cv2.circle(self.img, (x, y), r//3, (20, 20, 20), -1)
        read = self.lobby._engine().text_rec
        read.return_value = ([('終局', .99), ('终局', .98)], None)
        return read

    def test_artwork_over_both_titles_can_only_dismiss_standings(self):
        read = self.bright_standings()
        self.assertIsNone(self.lobby.observe(self.img)[1])
        self.clock.return_value += 1
        self.assertEqual(self.lobby.observe(self.img), ('最终顺位 · 确认', CONFIRM))
        self.assertEqual(len(read.call_args.args[0]), 2)
        self.assertIsNone(self.lobby._verified)
        self.assertFalse(self.lobby.confirmed)
        self.assertEqual(self.lobby.finish_marker(self.img), '终局')
        self.img[1215:1295, 1780:2048] = (180, 90, 55)
        self.words[1] = ('終局', .99)
        self.assert_no_action()

    def test_artwork_requires_real_ink_two_exact_reads_and_no_conflicts(self):
        read = self.bright_standings()
        good = ('终局', .99)
        for checks in ([good], [good, ('流局', .99)], [good, ('终局', .94)]):
            read.return_value = (checks, None)
            self.assert_no_action()
        read.return_value = ([good, good], None)
        for title in [('流局', .6), ('東四局', .4), ('取消', .5), ('确认', .96)]:
            self.words[1] = title
            self.assert_no_action()
        self.words[1] = ('终人', .58)
        self.words[0] = ('铜之间四人东', .62)
        self.assert_no_action()
        self.words[0] = ('', 0.)
        self.img[65:151, 1170:1330] = 255
        self.assert_no_action()

    def test_cold_dismissal_rechecks_badges_scores_and_button(self):
        self.bright_standings()
        self.words[6] = ('12100', .99)
        self.assert_no_action()
        self.words[6] = (SCORES[3], .99)
        self.img[1000:1070, 2130:2200] = 0
        self.assert_no_action()
        self.bright_standings()
        self.layout.return_value = False
        self.assert_no_action()
        self.layout.return_value = True
        self.gold.side_effect = None
        self.gold.return_value = None
        self.assert_no_action()

    def test_rank_timeout_requires_continuous_recent_evidence(self):
        self.bright_standings()
        self.words[6] = ('12100', .99)
        for at in range(100, 190, 5):
            self.clock.return_value = at
            self.assertEqual(self.lobby.observe(self.img), ('等待核对终局四家分数', None))
            self.assertFalse(self.lobby.rank_stalled())
        self.clock.return_value = 190.
        self.lobby.observe(self.img)
        self.assertTrue(self.lobby.rank_stalled())
        self.clock.return_value += 3.
        self.assertFalse(self.lobby.rank_stalled())
        self.clock.return_value += 4.
        self.lobby.observe(self.img)
        self.assertFalse(self.lobby.rank_stalled())
        self.img[1000:1070, 2130:2200] = 0
        self.lobby.observe(self.img)
        self.assertIsNone(self.lobby._rank_window)

    def test_stale_button_is_rechecked_and_only_verified_ranks_can_retry(self):
        self.verify_table()
        session = Session('四人东')
        session.lobby = self.lobby
        grab = SimpleNamespace(hwnd=11, rect=(0, 0, 2560, 1369),
                               frame=Mock(return_value=self.img.copy()))
        self.mock('autoplay.client_id', return_value=(11, 42, 3))
        self.mock('autoplay.monotonic', side_effect=lambda: self.clock.return_value)
        post = self.mock('autoplay.send_local', return_value=True)

        def observe_pair(at):
            for t in (at, at+1):
                self.clock.return_value = t
                session.menu(grab, self.img)

        # The button remains visible but the fourth badge has disappeared.
        self.layout.side_effect = lambda frame: frame is self.img
        observe_pair(101.)
        grab.frame.assert_called_once()
        post.assert_not_called()
        self.layout.side_effect = None
        observe_pair(104.)
        post.assert_called_once_with(11, CONFIRM, (2560, 1369))
        observe_pair(111.)
        observe_pair(118.)
        self.assertEqual(post.call_count, 2)
        observe_pair(137.)
        self.assertEqual(post.call_count, 3)
        observe_pair(281.)
        self.assertEqual(post.call_count, 3)

    def test_stop_after_match_recognizes_covered_standings_without_input(self):
        self.verify_table()
        session = Session('四人东')
        session.lobby = self.lobby
        session.set_finish_after(True)
        grab = SimpleNamespace(hwnd=11, rect=(0, 0, 2560, 1369), frame=Mock())
        self.mock('autoplay.client_id', return_value=(11, 42, 3))
        self.mock('autoplay.monotonic', side_effect=lambda: self.clock.return_value)
        post = self.mock('autoplay.send_local')
        for at in (102., 103.):
            self.clock.return_value = at
            session.menu(grab, self.img)
        self.assertTrue(session.finished.is_set())
        post.assert_not_called()

    def test_unknown_expired_or_invalidated_table_cannot_supply_room(self):
        self.assert_no_action()
        self.verify_table()
        self.clock.return_value += 181.
        self.assertFalse(self.lobby.confirmed)
        self.assert_no_action()
        self.verify_table()
        self.lobby.invalidate_table()
        self.assert_no_action()

    def test_prior_wrong_room_or_mode_does_not_verify_this_match(self):
        for name in ('金之间四人东', '银之间四人南', '银之间三人东'):
            with self.subTest(previous=name):
                self.title.return_value = (name, .99)
                self.assertFalse(self.lobby.note_table(self.img))
                self.assert_no_action()

    def test_clear_contradictory_room_or_mode_overrides_prior_verification(self):
        for name in ('金之間·四人東', '銀之間·四人南', '銀之間·三人東'):
            with self.subTest(current=name):
                self.verify_table()
                self.words[0] = (name, .99)
                self.assert_no_action()

    def test_missing_button_or_rank_layout_blocks_confirmation(self):
        self.verify_table()
        self.layout.return_value = False
        self.assert_no_action()
        self.verify_table()
        self.layout.return_value = True
        self.gold.side_effect = None
        self.gold.return_value = None
        self.assert_no_action()

    def test_weak_or_nonfinal_heading_is_not_a_match_result(self):
        for heading in [('終局', .81), ('流局', .99), ('東四局', .99)]:
            with self.subTest(heading=heading):
                self.verify_table()
                self.words[1] = heading
                self.assert_no_action()

    def test_every_rank_requires_a_confident_numeric_score(self):
        for i, score in enumerate(SCORES, 3):
            for reading in [(score, .89), ('', .99), ('?', .99)]:
                with self.subTest(row=i-2, reading=reading):
                    self.verify_table()
                    self.words[i] = reading
                    self.assert_no_action()
                    self.words[i] = (score, .99)

    def test_out_of_order_or_inconsistent_total_is_rejected(self):
        for scores in [('40100', '20300', '27400', '12200'),
                       ('40100', '27400', '20300', '12100')]:
            with self.subTest(scores=scores):
                self.verify_table()
                self.words[3:7] = [(s, .99) for s in scores]
                self.assert_no_action()

    def test_short_negative_score_needs_two_clear_rereads_and_two_frames(self):
        self.words[:7] = [('銀之間·四人東', .96), ('終局', .96), ('', 0.),
                          ('44100', .99), ('28900', .99), ('27300', .99), ('Y-300', .86)]
        def read(img, boxes):
            if len(boxes) == 7:
                return self.words[:7]
            self.assertEqual(len(boxes), 2)
            self.assertNotEqual(boxes[0], boxes[1])
            self.assertTrue(all(b[:2] == (1821, 1095) and b[2] < 128 for b in boxes))
            return [('−300', .98), ('-300', .99)]
        with patch.object(self.lobby, '_fixed_words', side_effect=read):
            self.assertIsNone(self.lobby.observe(self.img)[1])
            self.clock.return_value += .8
            self.assertEqual(self.lobby.observe(self.img), ('最终顺位 · 确认', CONFIRM))

    def zero_standings(self):
        self.words[:7] = [('銀之間·四人東', .96), ('終局', .96), ('', 0.),
                          ('36000', .99), ('34000', .99), ('30000', .99), ('0', .47)]
        cv2.ellipse(self.img, (1810, 1098), (14, 26), 0, 0, 360, (240, 240, 240), 10)
        return [self.words[:7], [('0', .56), ('0', .69)], [('0', .92), ('0', .94)]]

    def test_single_zero_after_weak_wide_reads_requires_two_frames(self):
        reads = self.zero_standings()
        with patch.object(self.lobby, '_fixed_words', side_effect=reads*2) as ocr:
            self.assertIsNone(self.lobby.observe(self.img)[1])
            self.clock.return_value += .8
            self.assertEqual(self.lobby.observe(self.img.copy()), ('最终顺位 · 确认', CONFIRM))
            boxes = ocr.call_args[0][1]
            self.assertEqual(len(set(boxes)), 2)
            self.assertTrue(all(b[:2] == (1821, 1095) and b[2] < 60 for b in boxes))

    def test_zero_requires_agreement_and_consistent_standings(self):
        for batch, pos, bad in [(0, 6, ('', .92)), (1, 0, ('-300', .83)),
                                (1, 1, ('O', .84)), (2, 0, ('0', .89)),
                                (2, 1, ('00', .94)), (2, 0, ('6', .99)),
                                (0, 4, ('34100', .99))]:
            reads = self.zero_standings()
            reads[batch][pos] = bad
            with self.subTest(batch=batch, bad=bad), patch.object(
                    self.lobby, '_fixed_words', side_effect=reads):
                self.assertFalse(self.lobby._finish_page(self.img))

    def test_blank_or_truncated_score_cannot_pass_as_zero(self):
        reads = self.zero_standings()
        for kind in ('blank', 'minus', 'extra digit', 'solid'):
            frame = self.img.copy()
            if kind == 'blank':
                frame[:] = 0
            elif kind == 'solid':
                frame[1070:1127, 1797:1823] = 255
            else:
                height = 8 if kind == 'minus' else 56
                frame[1070:1070+height, 1730:1755] = 255
            with self.subTest(kind=kind), patch.object(
                    self.lobby, '_fixed_words', side_effect=reads) as ocr:
                self.assertFalse(self.lobby._finish_page(frame))
                self.assertEqual(ocr.call_count, 2)

    def test_invalid_or_missing_reread_must_not_infer_fourth_score(self):
        self.words[0] = ('銀之間·四人東', .98)
        self.words[3:7] = [('44100', .99), ('28900', .99), ('27300', .99), ('Y-300', .95)]
        good = ('-300', .99)
        for checks in ([], [good], [good, ('-300', .89)], [good, ('300', .99)],
                       [('Y-300', .98)]*2, [('300', .99)]*2, [('-200', .99)]*2):
            with self.subTest(checks=checks), patch.object(self.lobby, '_fixed_words',
                    side_effect=[self.words[:7], checks]):
                self.assertFalse(self.lobby._finish_page(self.img))
        self.layout.return_value = False
        with patch.object(self.lobby, '_fixed_words', return_value=self.words[:7]) as read:
            self.assertFalse(self.lobby._finish_page(self.img))
            read.assert_called_once()

    def test_score_reread_does_not_change_clear_but_conflicting_numbers(self):
        self.words[0] = ('銀之間·四人東', .98)
        self.words[6] = ('100', .98)
        with patch.object(self.lobby, '_fixed_words', return_value=self.words[:7]) as read:
            self.assertFalse(self.lobby._finish_page(self.img))
            read.assert_called_once()

    def test_small_standings_need_an_independent_read_of_ambiguous_east(self):
        small = np.zeros((540, 960, 3), np.uint8)
        self.words[0] = ('銀之間·四人束', .85)
        for title in (('', 0.), ('银之间四人东', .89), ('银之间四人南', .99),
                      ('铜之间四人东', .99)):
            self.title.return_value = title
            self.assertFalse(self.lobby._finish_page(small))
        self.title.return_value = ('银之间四人东', .97)
        self.assertEqual(self.lobby._finish_page(small)[2].text, '最终顺位')
        self.layout.return_value = False
        self.assertFalse(self.lobby._finish_page(small))

    def test_faint_heading_needs_two_exact_high_confidence_rereads(self):
        self.words[:2] = [('銀之間·四人東', .98), ('終局', .88)]
        ok = ('終局', .97)
        for checks,expected in (([ok,ok], True), ([ok], False),
                                ([ok,('流局',.99)], False), ([('终局',.89),ok], False)):
            with patch.object(self.lobby, '_fixed_words', side_effect=[self.words[:7],checks]):
                self.assertEqual(bool(self.lobby._finish_page(self.img)), expected)
        self.layout.return_value = False
        with patch.object(self.lobby, '_fixed_words', return_value=self.words[:7]) as read:
            self.assertFalse(self.lobby._finish_page(self.img))
            read.assert_called_once()

    def test_contradictory_second_read_overrides_recent_table(self):
        self.verify_table()
        self.words[0] = ('銀之間·四人束', .87)
        self.title.return_value = ('铜之间四人东', .99)
        self.assertFalse(self.lobby._finish_page(np.zeros((768,1366,3), np.uint8)))

    def test_rank_evidence_never_authorizes_blue_replay(self):
        self.verify_table()
        self.img[1215:1295, 1780:2048] = (180, 90, 55)
        # Both replay OCR readings are strong. The room must still be legible.
        self.assert_no_action()
        self.words[0] = ('銀之間·四人東', .99)
        self.assertIsNone(self.lobby.observe(self.img)[1])
        self.clock.return_value += .8
        self.assertEqual(self.lobby.observe(self.img.copy()),
                         ('银之间四人东 · 再来一场', (1914, 1255)))


class RankBadgeTests(unittest.TestCase):
    def test_all_four_discs_and_their_lettering_are_required(self):
        img = np.zeros((1369, 2560, 3), np.uint8)
        for i, (x, y, r) in enumerate(((1947, 378, 28), (1939, 635, 23),
                                        (2064, 869, 23), (2188, 1099, 23))):
            cv2.circle(img, (x, y), r, (210, 110, 46), -1)
            self.assertFalse(_rank_layout(img))
            cv2.rectangle(img, (x-9, y-6), (x+9, y+6), (235, 204, 164), -1)
            self.assertEqual(_rank_layout(img), i == 3)
        half = cv2.resize(img, (1280, 685), interpolation=cv2.INTER_AREA)
        self.assertTrue(_rank_layout(half))


if __name__ == '__main__':
    unittest.main()
