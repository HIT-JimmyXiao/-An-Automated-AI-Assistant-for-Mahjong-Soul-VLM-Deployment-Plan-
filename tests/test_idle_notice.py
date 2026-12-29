"""Purely synthetic idle notices. No game, desktop capture or OCR dependency."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

import idle_notice
import recovery
from autoplay import Session


GOLD = (70, 224, 250)
NAVY = (68, 38, 20)
TRADITIONAL = '由於您長時間未操作，系統已將您下線。'
SIMPLIFIED = '由于您长时间未操作，系统已将您下线。'


def notice(lines=((642, 18),)):
    img = np.zeros((1369, 2560, 3), np.uint8)
    cv2.rectangle(img, (770, 383), (1797, 985), NAVY, -1)
    cv2.rectangle(img, (770, 383), (1797, 985), GOLD, 8)
    cv2.rectangle(img, (1110, 834), (1450, 923), GOLD, -1)
    x, y, dx, dy, _, code = recovery._RETRY[-1]
    button = recovery._crop(img, x, y, dx, dy)
    mask = cv2.resize(recovery._glyph(code, 12), (2*dx, 2*dy), interpolation=cv2.INTER_NEAREST)
    button[mask > 0] = 22
    # Strokes are intentionally abstract. The mock only supplies OCR text,
    # while actual geometry, projection and matching run on these pixels.
    for y, count in lines:
        for i in range(count):
            x = 1280 - count*22 + i*44
            cv2.rectangle(img, (x+6, y-17), (x+36, y+17), (235, 235, 235), 3)
            img[y-2:y+2, x+6:x+36] = 230
    return img


class IdleNoticeTests(unittest.TestCase):
    def setUp(self):
        self.ocr = Mock(return_value=[(TRADITIONAL, .97)])
        # No title, mode, room state or input methods are available here.
        self.lobby = SimpleNamespace(_fixed_words=self.ocr)

    def detect(self, img):
        return idle_notice.detect(img, self.lobby)

    def test_inactive_room_is_not_required_in_either_script(self):
        img = notice()
        for text in (TRADITIONAL, SIMPLIFIED, '由于您长时间未操作 系统已将您下线',
                     '由於您長時間未操作，系統已強制您下線。', '由于您长时间未操作，系统已强制您下线。'):
            with self.subTest(text=text):
                self.ocr.return_value = [(text, .97)]
                self.assertEqual(self.detect(img), ('长时间未操作 · 确认下线提示', (1280, 876)))
                boxes = self.ocr.call_args.args[1]
                self.assertEqual(len(boxes), 1)
                self.assertAlmostEqual(boxes[0][1], 642, delta=2)
                self.assertGreaterEqual(boxes[0][2], 380)

    def test_two_lines_and_reduced_window_use_canvas_coordinates(self):
        img = notice(((615, 10), (669, 8)))
        self.ocr.return_value = [('由於您長時間未操作，', .96), ('系統已將您下線。', .95)]
        for w, h in [(2560, 1369), (1280, 685)]:
            with self.subTest(size=(w, h)):
                sample = cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA)
                self.assertEqual(self.detect(sample), (idle_notice.IDLE, (w//2, round(876*h/1369))))
                boxes = self.ocr.call_args.args[1]
                self.assertEqual(len(boxes), 2)
                self.assertLess(boxes[0][1], boxes[1][1])

    def test_only_the_complete_sign_out_message_is_accepted(self):
        img = notice()
        for text in ['由於您長時間未操作，', '系統已將您下線。', '連接異常，請刷新重試。',
                     '由于您长时间未操作，系统已切换成自动摸切。', '由于您长时间未操作，系统将您下线。',
                     '由於您長時間未操作，系統已**您下線。', '由于您长时间未操作，系统已要求您下线。',
                     '由於您長時間未操作，系統已將您下線？', '购买' + SIMPLIFIED,
                     SIMPLIFIED + '确认支付', SIMPLIFIED + '取消', SIMPLIFIED + '充值',
                     '由于您长时间未操作，系统已将您上线。', '請重新登錄', '確認', '']:
            with self.subTest(text=text):
                self.ocr.return_value = [(text, .999)]
                self.assertIsNone(self.detect(img))

    def test_extra_lines_missing_lines_and_low_confidence_are_rejected(self):
        img = notice()
        for words in [[], [(TRADITIONAL, .89)], [(SIMPLIFIED, float('nan'))],
                      [(SIMPLIFIED, .99), ('充值', .99)], [(None, .99)], None]:
            with self.subTest(words=words):
                self.ocr.return_value = words
                self.assertIsNone(self.detect(img))
        self.ocr.side_effect = RuntimeError('unavailable')
        self.assertIsNone(self.detect(img))

    def test_borderline_reading_requires_exact_confident_second_read(self):
        img = notice()
        for second, accepted in [((SIMPLIFIED, .94), True), ((TRADITIONAL, .89), False),
                                 (('由于您长时间未操作，系统已强制您下线。', .99), False),
                                 (('购买', .99), False)]:
            with self.subTest(second=second):
                self.ocr.reset_mock()
                self.ocr.side_effect = [[(TRADITIONAL, .88)], [second]]
                self.assertEqual(bool(self.detect(img)), accepted)
                self.assertEqual(self.ocr.call_count, 2)
                self.assertNotEqual(self.ocr.call_args_list[0].args[1], self.ocr.call_args_list[1].args[1])

    def test_both_confirm_glyphs_and_gold_background_are_required(self):
        for x in (1254, 1306):
            img = notice()
            img[847:905, x-26:x+26] = GOLD
            self.assertTrue(recovery.modal_shape(img))
            self.assertIsNone(self.detect(img))
        img = notice()
        img[834:924, 1110:1451] = NAVY
        self.assertIsNone(self.detect(img))
        self.ocr.assert_not_called()

    def test_multiple_controls_or_more_button_text_are_rejected_before_ocr(self):
        for x, color in [(970, GOLD), (1590, GOLD), (1180, NAVY), (1380, NAVY)]:
            img = notice()
            img[855:899, x-28:x+28] = color
            self.assertIsNone(self.detect(img))
        self.ocr.assert_not_called()

    def test_unrelated_shapes_and_short_notices_do_not_trigger_ocr(self):
        broken = notice()
        broken[375:394] = 0
        for img in [None, broken, notice()[:, :700], notice()[:, :, 0],
                    notice(()), notice(((642, 8),)), notice(((575, 8), (635, 8), (695, 8)))]:
            self.assertIsNone(self.detect(img))
        self.ocr.assert_not_called()

    def test_dispatch_rechecks_text_and_clears_previous_room(self):
        img=notice()
        session=Session('四人东', room='铜之间')
        session.lobby._fixed_words=self.ocr
        session.lobby.seen_title=session.lobby.expected
        grab=SimpleNamespace(hwnd=11,rect=(0,0,2560,1369),frame=Mock(return_value=img))
        with patch('autoplay.client_id',return_value=(11,42,3)), \
                patch('autoplay.send_local',return_value=True) as post, \
                patch('autoplay.monotonic') as clock:
            self.ocr.side_effect=[[(TRADITIONAL,.96)],[(TRADITIONAL,.96)],[('确认购买',.99)]]
            for now in (10.,11.):
                clock.return_value=now
                session.recover(grab,img)
            post.assert_not_called()
            self.ocr.side_effect=None
            for now in (12.,13.):
                clock.return_value=now
                session.recover(grab,img)
            post.assert_called_once_with(11,(1280,876),(2560,1369))
            self.assertEqual(session.lobby.seen_title,'')
            self.assertTrue(session.awaiting_login)
            self.assertFalse(session.lobby.confirmed)
            self.assertEqual(session.recoveries,0)
            session.recover(grab,np.zeros_like(img))
            self.assertEqual(session.last_recovery,idle_notice.IDLE)
            self.assertTrue(session.awaiting_login)
            self.assertEqual(post.call_count,1)


if __name__ == '__main__':
    unittest.main()
