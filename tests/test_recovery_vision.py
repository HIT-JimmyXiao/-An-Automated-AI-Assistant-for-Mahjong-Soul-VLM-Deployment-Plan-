"""Exercise the visual gate without storing any game screenshots."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import cv2
import numpy as np

import recovery as rec


def dialog(away=False):
    img = np.zeros((1369, 2560, 3), dtype=np.uint8)
    gold = (70, 224, 250)
    cv2.rectangle(img, (770, 383), (1797, 985), (68, 38, 20), -1)
    cv2.rectangle(img, (770, 383), (1797, 985), gold, 8)
    cv2.rectangle(img, (1110, 834), (1450, 923), gold, -1)
    parts = rec._AWAY if away else rec._RETRY
    if away:
        rec._crop(img, 1724, 448, 30, 30)[:21] = 160
    for x, y, dx, dy, _, code in parts:
        region = rec._crop(img, x, y, dx, dy)
        mask = cv2.resize(rec._glyph(code, 12), (2*dx, 2*dy),
                          interpolation=cv2.INTER_NEAREST) > 0
        region[mask] = 22 if y > 800 else 230
    return img


class VisionTests(unittest.TestCase):
    def setUp(self):
        self.words = Mock()
        self.lobby = SimpleNamespace(mode='四人东', _fixed_words=self.words)
        self.retry = [('銀之間·四人東', .99), ('請刷新重試', .98), ('确认', .95)]
        self.away = [self.retry[0], ('已切換成自動摸', .99), ('切', .99), ('我回了', .99)]

    def test_both_labels_and_button_centers(self):
        for away, words, result in [
                (False, self.retry, (rec.RECONNECT, (1280, 876))),
                (True, self.away, (rec.RETURN, (1283, 882)))]:
            with self.subTest(away=away):
                self.words.return_value = words
                self.assertEqual(rec.detect(dialog(away), self.lobby), result)

    def test_every_phrase_and_button_is_required_even_if_ocr_agrees(self):
        for away, parts in [(False, rec._RETRY), (True, rec._AWAY)]:
            self.words.return_value = self.away if away else self.retry
            for x, y, dx, dy, *_ in parts:
                with self.subTest(away=away, x=x):
                    img = dialog(away)
                    rec._crop(img, x, y, dx, dy)[:] = (70, 224, 250) if y > 800 else (68, 38, 20)
                    self.assertTrue(rec.modal_shape(img))
                    self.assertIsNone(rec.detect(img, self.lobby))
        self.words.assert_not_called()

    def test_ocr_rejects_wrong_room_wrong_action_and_low_confidence(self):
        img = dialog()
        for i, wrong in [(0, '银之间四人南'), (0, '金之间四人东'), (1, '请确认'), (2, '购买')]:
            self.words.return_value = self.retry.copy()
            self.words.return_value[i] = wrong, .99
            self.assertIsNone(rec.detect(img, self.lobby))
        self.words.return_value = [*self.retry[:-1], ('确认', .88)]
        self.assertIsNone(rec.detect(img, self.lobby))

    def test_small_dim_room_must_pass_second_read(self):
        img = cv2.resize(dialog(), (1280, 685), interpolation=cv2.INTER_AREA)
        dim = [('银之间四人束', .85), *self.retry[1:]]
        for room in ['银之间四人南', '银之间四人东']:
            self.words.side_effect = [dim, [(room, .95)]]
            expected = (rec.RECONNECT, (640, 438)) if room.endswith('东') else None
            self.assertEqual(rec.detect(img, self.lobby), expected)

    def test_missing_border_or_clipped_title_never_runs_ocr(self):
        img = dialog()
        self.assertIsNone(rec.detect(img[:, 200:-200], self.lobby))
        img[370:400] = 0
        self.assertFalse(rec.modal_shape(img))
        self.assertIsNone(rec.detect(img, self.lobby))
        self.words.assert_not_called()
