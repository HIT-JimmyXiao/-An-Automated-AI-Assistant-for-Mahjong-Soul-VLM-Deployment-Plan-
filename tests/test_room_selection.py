"""Offline room and mode checks. No screenshots, OCR, or client input."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import cv2

from autoplay import Session
from engine import Board, parse
from lobby import Lobby, _Word, _norm, _MATCH_ROOM, _glyph, _match_room_glyph


FRAME = np.zeros((720, 1280, 3), np.uint8)
ROOMS = (('铜之间', '银之间'), ('银之间', '铜之间'))
MODES = (('四人东', 320), ('四人南', 440))


def column(*labels):
    return [_Word(_norm(text), .99, 900, 200 + i * 120) for i, text in enumerate(labels)]


def replay(title):
    return [_Word(title, .99, 120, 140, True), _Word('终局', .99, 640, 60, True),
            _Word('再来一场', .99, 960, 655, True)]


def question(title):
    return [(text, .99) for text in ('再來一場', '要再進行一場', '段位場・' + title,
                                     '的匹配對局嗎？', '取消')]


class RoomSelectionTests(unittest.TestCase):
    def setUp(self):
        self.clock = self.mock('autoplay.monotonic', return_value=10.)
        self.mock('lobby.monotonic', side_effect=lambda: self.clock.return_value)
        self.mock('autoplay.client_id', return_value=(11, 42, 3))
        self.post = self.mock('autoplay.send_local', return_value=True)
        self.mock('table_targets.prompt_fallback', return_value=(None, None))
        self.mock('lobby.Lobby._engine', side_effect=AssertionError('Unexpected OCR'))
        self.title = self.mock('lobby.Lobby._title', return_value=('', 0.))
        self.words = self.mock('lobby.Lobby._words', return_value=[])
        self.gold = self.mock('lobby._locate_gold', return_value=None)
        self.lines = self.mock('lobby.Lobby._fixed_words', return_value=[])
        self.grab = SimpleNamespace(hwnd=11, rect=(0, 0, 1280, 720), frame=FRAME.copy)

    def mock(self, name, **kwargs):
        p = patch(name, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def twice(self, lobby, words):
        self.words.return_value = words
        self.assertIsNone(lobby.observe(FRAME)[1])
        return lobby.observe(FRAME)

    def test_default_and_supported_rooms(self):
        self.assertEqual(Lobby().expected, '银之间四人东')
        self.assertEqual(Session('四人南').lobby.expected, '银之间四人南')
        for constructor in (Lobby, Session):
            for mode, room in (('三人东', '铜之间'), ('四人东', '金之间'), ('四人南', '')):
                with self.assertRaises(ValueError):
                    constructor(mode, room=room)

    def test_title_must_identify_both_room_and_mode(self):
        for room, other in ROOMS:
            for mode, _ in MODES:
                lobby = Lobby(mode, room=room)
                expected = room + mode
                opposite = '四人南' if mode == '四人东' else '四人东'
                for text, confidence in ((other + mode, .99), (room + opposite, .99),
                                         (room + '三人东', .99), ('之间' + mode, .99),
                                         (expected, .86), ('', 0.)):
                    with self.subTest(expected=expected, text=text, score=confidence):
                        self.title.return_value = (expected, .99)
                        self.assertTrue(lobby.note_table(FRAME))
                        self.assertFalse(lobby.mismatch)
                        self.title.return_value = (text, confidence)
                        self.assertFalse(lobby.note_table(FRAME))
                        self.assertFalse(lobby.confirmed)
                        if text == other + mode:
                            self.assertIn(expected, lobby.mismatch)
                            self.assertIn(text, lobby.mismatch)

    def test_ranked_room_and_mode_are_chosen_independently(self):
        for room, other in ROOMS:
            for mode, y in MODES:
                with self.subTest(room=room, mode=mode):
                    lobby = Lobby(mode, room=room)
                    self.assertEqual(self.twice(lobby, column('段位場', '友人場'))[1], (900, 200))
                    ranked = column('銅之間', '銀之間', '金之間')
                    self.assertEqual(self.twice(lobby, ranked),
                                     ('选择' + room, (900, 200 if room == '铜之间' else 320)))
                    options = ('四人東', '四人南', '三人東')
                    for header in ((other,), (room, other), ()):
                        self.assertIsNone(self.twice(lobby, column(*header, *options))[1])
                    self.assertEqual(self.twice(lobby, column(room, *options)),
                                     (room + ' · ' + mode, (900, y)))
                    self.assertFalse(lobby.confirmed)

    def test_replay_and_match_question_each_require_the_selected_room(self):
        for room, other in ROOMS:
            for mode, _ in MODES:
                with self.subTest(room=room, mode=mode):
                    self.gold.return_value = None
                    lobby = Lobby(mode, room=room)
                    expected = room + mode
                    self.title.return_value = (expected, .99)
                    self.assertTrue(lobby.note_table(FRAME))
                    self.assertIsNone(self.twice(lobby, replay(other + mode))[1])
                    self.assertFalse(lobby.confirmed)
                    self.assertTrue(lobby.note_table(FRAME))
                    self.assertEqual(self.twice(lobby, replay(expected)),
                                     (expected + ' · 再来一场', (960, 655)))
                    self.assertFalse(lobby.confirmed)
                    self.gold.return_value = (525, 500)
                    opposite = '四人南' if mode == '四人东' else '四人东'
                    for bad in (other + mode, room + opposite, '之间' + mode):
                        self.lines.return_value = question(bad)
                        self.assertIsNone(self.twice(lobby, column('取消'))[1])
                    self.lines.return_value = question(expected)
                    self.assertEqual(self.twice(lobby, []), ('确认匹配 · ' + expected, (525, 500)))
                    self.assertFalse(lobby.confirmed)

    def test_missing_room_character_needs_independent_matching_strokes(self):
        self.gold.return_value=(1053,1007)
        for room,other in ROOMS:
            img=np.zeros((1369,2560,3),np.uint8)
            mask=cv2.resize(_glyph(_MATCH_ROOM[room],24),(68,68),
                            interpolation=cv2.INTER_NEAREST)>0
            img[612:680,1166:1234][mask]=(54,165,238)
            self.assertEqual(_match_room_glyph(img),room)
            target=Lobby(room=room)
            self.lines.return_value=question('之间四人东')
            self.assertIsNotNone(target._rematch(img))
            self.assertIsNone(Lobby(room=other)._rematch(img))
            self.assertIsNone(Lobby('四人南',room)._rematch(img))
            self.lines.return_value=question(other+'四人东')
            self.assertIsNone(target._rematch(img))
            self.lines.return_value=question('之间四人东')
            img[612:680,1200:1234]=0
            self.assertIsNone(target._rematch(img))

    def test_session_blocks_cross_room_table_and_prompts(self):
        board = Board(hand=parse('123456m345p456s22z'), kyoku=2, left=58, indicators=['7p'])
        board._buttons = {}
        for room, other in ROOMS:
            with self.subTest(room=room), patch('autoplay.plan', return_value=('切南', (880, 655), None)):
                self.post.reset_mock()
                session = Session('四人东', room=room)
                self.title.return_value = (other + '四人东', .99)
                for _ in range(2):
                    session.table(self.grab, FRAME, board, {})
                    self.clock.return_value += 1.5
                self.assertIn(room, session.status)
                self.assertIn(other, session.status)
                self.assertFalse(session.fallback(self.grab, FRAME, ('荣和', (700, 400))))
                self.assertFalse(session.fallback(self.grab, FRAME, ('跳过', (800, 400))))
                self.post.assert_not_called()
                self.title.return_value = (room + '四人东', .99)
                session.table(self.grab, FRAME, board, {})
                self.post.assert_not_called()
                self.clock.return_value += .2
                session.table(self.grab, FRAME, board, {})
                self.post.assert_called_once_with(11, (880, 655), (1280, 720))

    def test_session_never_posts_on_foreign_replay_or_match_question(self):
        for room, other in ROOMS:
            session = Session('四人东', room=room)
            self.title.return_value = (room + '四人东', .99)
            self.assertTrue(session.lobby.note_table(FRAME))
            for dialog in (False, True):
                self.words.return_value = column('取消') if dialog else replay(other + '四人东')
                self.gold.return_value = (525, 500) if dialog else None
                self.lines.return_value = question(other + '四人东')
                for _ in range(2):
                    session.menu(self.grab, FRAME)
                    self.clock.return_value += 1.
            self.post.assert_not_called()

    def test_same_button_but_foreign_title_on_final_capture_cancels_replay(self):
        # Only the title changes on the dispatch frame. The button and all
        # pixels in its vicinity remain identical on all three observations.
        for room, other in ROOMS:
            with self.subTest(room=room):
                self.post.reset_mock()
                session = Session('四人东', room=room)
                self.title.return_value = (room + '四人东', .99)
                self.assertTrue(session.lobby.note_table(FRAME))
                changed = FRAME.copy()
                changed[140, 120, 0] = 1
                self.grab.frame = changed.copy
                seen = []

                def read(img):
                    actual = other if img[140, 120, 0] else room
                    seen.append(actual)
                    return replay(actual + '四人东')

                self.words.side_effect = read
                for _ in range(2):
                    session.menu(self.grab, FRAME)
                    self.clock.return_value += 1.
                self.assertEqual(seen, [room, room, other])
                self.post.assert_not_called()
                self.assertEqual(session.count, 0)

                # The rejected proposal must not carry over to the next frame.
                self.grab.frame = FRAME.copy
                session.menu(self.grab, FRAME)
                self.post.assert_not_called()
                self.clock.return_value += 1.
                session.menu(self.grab, FRAME)
                self.post.assert_called_once_with(11, (960, 655), (1280, 720))

    def test_confirmation_rechecks_the_room_even_with_a_stationary_gold_button(self):
        self.gold.return_value = (525, 500)
        self.words.return_value = column('取消')
        for room, other in ROOMS:
            with self.subTest(room=room):
                self.post.reset_mock()
                session = Session('四人南', room=room)
                changed = FRAME.copy()
                changed[340, 640, 0] = 1
                self.grab.frame = changed.copy

                def dialog(img, boxes):
                    actual = other if img[340, 640, 0] else room
                    return question(actual + '四人南')

                self.lines.side_effect = dialog
                for _ in range(2):
                    session.menu(self.grab, FRAME)
                    self.clock.return_value += 1.
                self.post.assert_not_called()
                self.grab.frame = FRAME.copy
                for _ in range(2):
                    session.menu(self.grab, FRAME)
                    self.clock.return_value += 1.
                self.post.assert_called_once_with(11, (525, 500), (1280, 720))

    def pair(self, session, at):
        for t in (at, at+.8):
            self.clock.return_value=t
            session.menu(self.grab, FRAME)

    def test_missed_ocr_clicks_can_retry_beyond_two_sends_for_each_entry_step(self):
        for room, _ in ROOMS:
            for mode, _ in MODES:
                self.post.reset_mock()
                s=Session(mode,room=room)
                for i,labels in enumerate((('段位場','友人場'),('銅之間','銀之間','金之間'),
                                           (room,'四人東','四人南','三人東'))):
                    self.words.return_value=column(*labels)
                    start=100.+i*40.
                    for dt,expected in ((0,1),(2,1),(6,2),(12,2),(17,3),(33,4)):
                        self.pair(s,start+dt)
                        self.assertEqual(self.post.call_count,4*i+expected,(room,mode,labels,dt))
                        self.assertEqual(s.menu_step,s.lobby.entry_steps[i])
                        self.assertEqual(s.menu_attempt,expected)
                self.words.return_value=column(room,'四人東','四人南','取消匹配')
                self.pair(s,start+55)
                self.assertEqual(self.post.call_count,12)
                self.words.return_value=column(room,'四人東','四人南')
                self.pair(s,start+70)
                self.assertEqual(self.post.call_count,12)

    def test_home_veto_on_dispatch_and_retry_after_rejected_proposal(self):
        s=Session('四人东')
        home=column('段位場','好友','友人場')
        self.words.side_effect=[home,home,home+column('確認購買')]
        self.pair(s,10.)
        self.post.assert_not_called()
        self.words.side_effect=None
        self.words.return_value=home
        self.pair(s,12.)
        self.post.assert_called_once()

    def test_visible_contours_dont_override_queue_or_transaction_on_retry(self):
        s=Session('四人东',room='铜之间')
        words=[_Word(v.text,v.confidence,v.x,v.y,True)
               for v in column('銅之間','四人東','四人南','三人東')]
        self.words.return_value=words
        self.pair(s,10.)
        with patch('lobby._layout',return_value=words), patch('lobby.Lobby._ocr_words') as extra:
            for i,label in enumerate(('正在匹配','匹配中','取消匹配','匹配成功','銅幣不足','購買','確認')):
                extra.return_value=column(label)
                self.pair(s,17.+i*2.)
                self.post.assert_called_once()
            extra.return_value=[]
            self.pair(s,34.)
            self.assertEqual(self.post.call_count,2)
            s.set_finish_after(True)
            self.pair(s,51.)
            self.assertEqual(self.post.call_count,2)

    def test_replay_cannot_reuse_an_old_or_uncertain_title(self):
        lobby = Lobby('四人东', room='铜之间')
        self.title.return_value = (lobby.expected, .99)
        self.assertTrue(lobby.note_table(FRAME))
        words = replay(lobby.expected)
        label, point = self.twice(lobby, words)
        self.assertEqual(point, (960, 655))
        for title in ([], [_Word(lobby.expected, .8, 120, 140, True)],
                      [_Word(lobby.expected, 1., 120, 140, True, from_table=True)]):
            self.words.return_value = title + words[1:]
            self.assertFalse(lobby.recheck_queue(FRAME, label, point))
        self.words.return_value = words
        self.assertTrue(lobby.recheck_queue(FRAME, label, point))


if __name__ == '__main__':
    unittest.main()
