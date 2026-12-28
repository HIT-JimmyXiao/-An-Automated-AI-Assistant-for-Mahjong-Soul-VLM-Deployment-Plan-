"""Offline WebGL viewport regressions. No desktop capture or real input."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
from autoplay import Session
from engine import parse
from table_targets import prompt_fallback
from vision import Model, WaitForTable, web_viewport

NARROW = ROOT / 'live' / 'verify' / 'narrow_1.png'
RON = NARROW.with_name('ron_white.jpg')


def image(path):
    return cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)


class ViewportTests(unittest.TestCase):
    def setUp(self):
        for name, value in [('client_id', (11, 42, 3)), ('send_local', True), ('monotonic', 10.)]:
            p = patch('autoplay.' + name, return_value=value)
            setattr(self, name, p.start())
            self.addCleanup(p.stop)
        self.session = Session('四人东')

    def frame(self, raw):
        view, offset = web_viewport(raw)
        h, w = raw.shape[:2]
        self.grab = SimpleNamespace(hwnd=11, rect=(-1300, 33, w, h), offset=offset,
                                    frame=Mock(return_value=view.copy()))
        return view

    @unittest.skipUnless(NARROW.is_file(), 'Optional Windows Snap replay')
    def test_table_two_frames_translate_discard_once(self):
        view = self.frame(image(NARROW))
        self.assertEqual(self.grab.offset, (0, 320))
        self.assertEqual(view.shape[:2], (720, 1278))
        model = Model()
        report = {'options': [dict(action='切牌', discard='5p', label='切五筒')]}
        for i in range(2):
            b = model.read(view.copy(), web=True)
            self.assertEqual((b.round, b.kyoku, b.seat, b.left), (0, 3, 3, 58))
            self.assertEqual(b.hand, parse('2238m13067p2359s5p'))
            self.assertEqual(b.rivers, [parse(r) for r in ('32z', '7z19p', '29p5z', '271z')])
            self.assertEqual(b._hand_points[-1], (1019, 666))
            self.session.table(self.grab, view, b, report, model)
            self.assertTrue(self.session.lobby.confirmed)
            if not i:
                self.send_local.assert_not_called()
        self.grab.frame.assert_called_once_with()
        self.send_local.assert_called_once_with(11, (1019, 986), (1278, 1360))
        self.assertEqual(self.session.last_point, (1019, 986))

    @unittest.skipUnless(RON.is_file(), 'Optional WebGL win replay')
    def test_prompt_recheck_uses_canvas_then_sends_client_pixels(self):
        banner = cv2.resize(image(RON), (2560, 1369))
        for label, x in [('荣和', 674), ('跳过', 868)]:
            with self.subTest(label=label):
                if label == '跳过':
                    # Replace the win with a chi offer, retaining the real skip glyph.
                    banner[950:1100, 1210:1485] = (70, 114, 36)
                    banner[1012:1050, 1300:1370] = (194, 229, 190)
                raw = np.zeros((1360, 1278, 3), np.uint8)
                raw[320:1040] = cv2.resize(banner[:, 65:-65], (1278, 720))
                view = self.frame(raw)
                self.assertEqual(prompt_fallback(view), (label, (x, 552)))
                s = Session('四人东')
                self.send_local.reset_mock()
                with patch.object(type(s.lobby), 'confirmed', True):
                    s.fallback(self.grab, view)
                    self.send_local.assert_not_called()
                    s.fallback(self.grab, view)
                self.send_local.assert_called_once_with(11, (x, 872), (1278, 1360))

    def test_menu_translation_and_regular_canvas(self):
        for height, width, dx, dy in [(720, 1280, 0, 0), (1360, 1280, 0, 320),
                                      (720, 1920, 320, 0)]:
            with self.subTest(size=(width, height)):
                raw = np.zeros((height, width, 3), np.uint8)
                raw[dy:dy+720, dx:dx+1280] = 140
                view = self.frame(raw)
                self.assertEqual(self.grab.offset, (dx, dy))
                self.assertEqual(view.shape[:2], (720, 1280))
                s = Session('四人东')
                self.send_local.reset_mock()
                with patch.object(s.lobby, 'observe', return_value=('银之间', (900, 200))):
                    s.menu(self.grab, view)
                self.send_local.assert_called_once_with(11, (900+dx, 200+dy), (width, height))

    def test_layout_change_cancels_send_even_if_view_looks_identical(self):
        raw = np.zeros((1360, 1280, 3), np.uint8)
        raw[320:1040] = 140
        for attr, changed in [('offset', (0, 319)), ('rect', (-1300, 33, 1280, 1362))]:
            with self.subTest(attr=attr):
                view = self.frame(raw)
                s = self.session
                self.assertTrue(s.bind(self.grab))
                s.pair = s.pending = s.unreadable = ('stale',)
                def changed_frame():
                    setattr(self.grab, attr, changed)
                    return view.copy()
                self.grab.frame.side_effect = changed_frame
                self.assertFalse(s.send(self.grab, view, (900, 200), '银之间', ('菜单', '银之间')))
                self.send_local.assert_not_called()
                self.assertTrue(s.bind(self.grab))
                self.assertEqual((s.pair, s.pending, s.unreadable), (None, None, None))

    def test_reject_portrait_without_two_dark_bands_and_visible_canvas(self):
        raw = np.full((1360, 1280, 3), 140, np.uint8)
        with self.assertRaises(WaitForTable):
            web_viewport(raw)
        raw[:320] = 0
        with self.assertRaises(WaitForTable):
            web_viewport(raw)
        raw.fill(0)
        with self.assertRaises(WaitForTable):
            web_viewport(raw)


if __name__ == '__main__':
    unittest.main()
