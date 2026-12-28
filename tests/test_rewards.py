"""Synthetic post-match rewards. No recorded images, OCR engine or Windows input."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from autoplay import Session
from lobby import Lobby, _Word, _glyph, _REWARD_GLYPH, _reward_shape


WORDS = [('銀之間・四人東', .97), ('終局', .96), ('獲得', .99)]
LABEL = '终局奖励 · 关闭'


def reward_frame(w=2560, h=1369):
    """Paint a blank overlay with a title, separators and two generic cards."""
    img = np.full((h, w, 3), (39, 33, 25), np.uint8)
    def box(x, y, dx, dy):
        k = h / 1369
        left, right = [round(w/2 + (v-1280)*k) for v in (x-dx, x+dx)]
        return img[round((y-dy)*k):round((y+dy)*k), left:right]
    title = box(1294, 317, 216, 54)
    shape = _glyph(_REWARD_GLYPH, 16)
    mask = cv2.resize(shape, title.shape[1::-1], interpolation=cv2.INTER_NEAREST)
    title[mask > 0] = (84, 215, 248)
    for y in (415, 774, 926):
        box(1280, y, 1100, 2)[:] = (104, 158, 167)
    for x in (1144, 1416):
        box(x, 581, 87, 87)[:] = (99, 149, 196)
        box(x, 581, 84, 84)[:] = (75, 108, 47)
        box(x, 727, 4, 19)[:] = (216, 235, 255)
    return img


class RewardTests(unittest.TestCase):
    def setUp(self):
        self.lobby = Lobby('四人东')
        self.img = reward_frame()
        p = patch.object(self.lobby, '_fixed_words', return_value=WORDS)
        self.ocr = p.start()
        self.addCleanup(p.stop)

    def test_shape_room_and_center_in_client_pixels(self):
        for w, h in [(2560, 1369), (2464, 1292), (1641, 860), (1280, 720)]:
            with self.subTest(size=(w, h)):
                frame = reward_frame(w, h)
                self.assertTrue(_reward_shape(frame))
                self.ocr.reset_mock()
                self.assertEqual(self.lobby._reward_page(frame), (w//2, round(h*.642)))
                self.ocr.assert_called_once()
                self.assertEqual(len(self.ocr.call_args.args[1]), 3)
                self.assertEqual(self.lobby.finish_marker(frame, include_lobby=False), '终局')

    def test_each_title_character_and_both_panel_edges_are_required(self):
        for i in range(4):
            with self.subTest(missing_character=i):
                img = self.img.copy()
                x = 1078 + 108*i
                img[263:371, x:x+108] = 0
                self.assertFalse(_reward_shape(img))
                self.assertIsNone(self.lobby._reward_page(img))
                self.assertIsNone(self.lobby.finish_marker(img, include_lobby=False))
        for y in (415, 926):
            with self.subTest(missing_separator=y):
                img = self.img.copy()
                img[y-8:y+8] = 0
                self.assertFalse(_reward_shape(img))
        self.ocr.assert_not_called()

    def test_invalid_frame_or_button_in_blank_area_cannot_authorize(self):
        occupied = self.img.copy()
        occupied[869:889, 1180:1380] = (80, 186, 242)
        for frame in [None, occupied, self.img[:, :760], reward_frame(720, 405),
                      self.img[:, :, 0], self.img.astype('float32')]:
            self.assertFalse(_reward_shape(frame))
            self.assertIsNone(self.lobby._reward_page(frame))
        self.ocr.assert_not_called()

    def test_ocr_words_alone_or_purchase_dialog_are_not_a_reward(self):
        words = self.lobby._words(self.img)
        unanchored = [_Word(v.text, v.confidence, v.x, v.y) for v in words]
        for page in [unanchored, words + [_Word('购买', .99, 1280, 879, True)]]:
            self.assertIsNone(self.lobby._decide(page, 2560, 1369)[1])

    def test_wrong_room_round_dialog_or_weak_text_cannot_authorize(self):
        readings = [WORDS[:2]]
        for i, text in [(0, '銀之間・四人南'), (0, '金之間・四人東'), (0, '銀之間・三人東'),
                        (1, '東四局'), (1, '流局'), (2, '購買'), (2, '領取')]:
            readings.append(WORDS[:i] + [(text, .99)] + WORDS[i+1:])
        for i in range(3):
            readings.append(WORDS[:i] + [(WORDS[i][0], .899)] + WORDS[i+1:])
        for words in readings:
            with self.subTest(words=words):
                self.ocr.return_value = words
                self.assertIsNone(self.lobby._reward_page(self.img))
                self.assertIsNone(self.lobby.finish_marker(self.img, include_lobby=False))

    def test_south_requires_selected_mode_and_accepts_threshold(self):
        south = Lobby('四人南')
        words = [('银之间 · 四人南', .90), ('终局', .90), ('获得', .90)]
        with patch.object(south, '_fixed_words', return_value=words):
            self.assertEqual(south._reward_page(self.img), (1280, round(1369*.642)))

    def test_two_matching_frames_and_no_immediate_repeat(self):
        point = (1280, round(1369*.642))
        self.assertIsNone(self.lobby.observe(self.img)[1])
        self.assertEqual(self.lobby.observe(self.img.copy()), (LABEL, point))
        self.assertTrue(self.lobby.confirmed)
        self.assertIsNone(self.lobby.observe(self.img)[1])

    def test_client_resize_restarts_confirmation(self):
        small = reward_frame(1280, 720)
        self.assertIsNone(self.lobby.observe(self.img)[1])
        self.assertIsNone(self.lobby.observe(small)[1])
        self.assertEqual(self.lobby.observe(small), (LABEL, (640, round(720*.642))))

    def test_recover_final_after_restart_or_expiry_requires_complete_evidence(self):
        frame = np.zeros_like(self.img)
        frame[1215:1295, 1780:2048] = (180, 90, 55)
        labels = WORDS[:2] + [('', .1)] * 5 + [('再來一場', .94)] * 2
        self.ocr.side_effect = lambda img, boxes: labels[:len(boxes)]
        with patch('lobby._locate_gold', side_effect=lambda img, x, *rest:
                   (2276, 1255) if x == 2276 else None):
            for stage in ('unknown', 'table'):
                self.lobby._stage = stage
                self.lobby._verified = -500.
                self.lobby._last = None
                self.assertFalse(self.lobby.confirmed)
                self.assertIsNone(self.lobby.observe(frame)[1])
                self.assertEqual(self.lobby.observe(frame),
                                 ('银之间四人东 · 再来一场', (1914, 1255)))
            self.lobby._stage = 'unknown'
            self.assertFalse(self.lobby._finish_page(frame*0))
            for index, value in [(0, ('銀之間·四人南', .99)), (1, ('流局', .95)),
                                 (7, ('再來一場', .85)), (8, ('返回大廳', .99))]:
                old = labels[index]
                labels[index] = value
                self.assertFalse(self.lobby._finish_page(frame))
                labels[index] = old

    def test_plain_replay_text_does_not_renew_an_expired_room(self):
        self.lobby._stage = 'table'
        self.lobby._verified = -500.
        words = [_Word('银之间四人东', 1., 274, 267), _Word('终局', 1., 1250, 108),
                 _Word('再来一场', 1., 1914, 1255)]
        self.assertIsNone(self.lobby._decide(words, 2560, 1369)[1])

    def test_fresh_frame_rechecks_heading_even_when_tap_area_is_unchanged(self):
        for changed in (True, False):
            with self.subTest(heading_disappeared=changed):
                s = Session('四人东')
                current = self.img.copy()
                if changed:
                    current[263:371, 1078:1510] = 0
                grab = SimpleNamespace(hwnd=11, rect=(0, 0, 2560, 1369),
                                       frame=Mock(return_value=current))
                with patch.object(s.lobby, '_fixed_words', return_value=WORDS), \
                        patch('autoplay.client_id', return_value=(11, 42, 3)), \
                        patch('autoplay.send_local', return_value=True) as send, \
                        patch('autoplay.monotonic', return_value=10.) as clock:
                    s.menu(grab, self.img)
                    send.assert_not_called()
                    clock.return_value += .8
                    s.menu(grab, self.img)
                    grab.frame.assert_called_once_with()
                    if changed:
                        send.assert_not_called()
                        self.assertFalse(s.lobby.confirmed)
                    else:
                        send.assert_called_once_with(11, (1280, round(1369*.642)), (2560, 1369))

    def test_stop_after_match_never_dismisses_reward(self):
        s = Session('四人东')
        s.lobby = self.lobby
        s.set_finish_after(True)
        grab = SimpleNamespace(hwnd=11, rect=(0, 0, 2560, 1369), frame=Mock())
        with patch('autoplay.client_id', return_value=(11, 42, 3)), \
                patch('autoplay.send_local') as send, \
                patch('autoplay.monotonic', return_value=10.) as clock, \
                patch.object(self.lobby, 'observe') as propose:
            s.menu(grab, self.img)
            self.assertFalse(s.stopped.is_set())
            clock.return_value += .8
            s.menu(grab, self.img.copy())
            self.assertTrue(s.finished.is_set() and s.stopped.is_set())
            propose.assert_not_called()
            grab.frame.assert_not_called()
            send.assert_not_called()


if __name__ == '__main__':
    unittest.main()
