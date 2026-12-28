"""Read-only, offline table recognition tests. No Windows input is used."""
import os
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True

import cv2
import numpy as np
from engine import Board, parse
from melds import Tracker
from table_targets import attach, buttons, own_turn, riichi_point, prompt_fallback, refresh_buttons
from vision import Model, normalized, read_center

RON_JPG = Path(__file__).resolve().parents[1] / 'live' / 'verify' / 'ron_white.jpg'
WIN_CROP = Path(os.environ.get('RIICHI_WIN_CROP', ''))


class TableTests(unittest.TestCase):
    def setUp(self):
        self.a = np.zeros((1369, 2560, 3), dtype=np.uint8)
        self.b = Board(hand=parse('2789m440p123567s2m'), indicators=['3z'],
                       kyoku=1, left=44, seat=2)
        self.rows = [('hand', (346+120*i+(38 if i == 13 else 0), 1176, 116, 182), tile, .98)
                     for i, tile in enumerate(self.b.hand)]

    def test_client_points(self):
        src = np.zeros((1080, 1920, 3), dtype=np.uint8)
        a, edge = normalized(src)
        attach(src, a, edge, self.b, self.rows[::-1])
        self.assertEqual(len(self.b._hand_points), 14)
        self.assertEqual(self.b._hand_points[0], (round((404-edge)*1080/1369), round(1267*1080/1369)))
        self.assertFalse(self.b._buttons)
        self.assertNotIn('_hand_points', self.b.public())

    def test_weak_or_incomplete_hand(self):
        bad_prob = list(self.rows)
        bad_prob[5] = (*bad_prob[5][:3], .53)
        for rows in (self.rows[1:], bad_prob, self.rows + [self.rows[-1]]):
            attach(self.a, self.a, 0, self.b, rows)
            self.assertFalse(self.b._hand_points or self.b._buttons)
        self.b.notes = ['自风待校对']
        attach(self.a, self.a, 0, self.b, self.rows)
        self.assertFalse(self.b._hand_points)

    def test_no_buttons_on_skin_or_sleeve(self):
        self.a[981:1056, 1550:1798] = (160, 185, 198)
        self.a[1056:1098, 1550:1798] = (67, 65, 63)
        self.assertEqual(buttons(self.a, False), {})
        self.assertFalse(own_turn(self.a))
        self.a[631:648, 1217:1337] = (110, 230, 255)
        self.assertTrue(own_turn(self.a))

    def _web_skip(self):
        strokes = [0, 0x0a04, 0x0f0e, 0x1f22, 0x0f26, 0x1b26, 0x0102, 0]
        bits = (np.array(strokes)[:, None] >> np.arange(13, -1, -1)) & 1
        mask = cv2.resize(bits.astype('uint8'), (210, 120), interpolation=cv2.INTER_NEAREST)
        self.a[970:1090, 1610:1820][mask > 0] = (165, 193, 215)

    def _gold_win(self, x, backing=(38, 38, 150)):
        # Deliberately unlike the old magenta/white 自摸 banner. The red base
        # has equal B and G, the gold strokes have almost no blue.
        self.a[980:1097, x-122:x+122] = backing
        patch = self.a[955:1091, x-96:x+96]
        gold = (44, 182, 250)
        cv2.line(patch, (87, 27), (53, 42), gold, 15)
        cv2.line(patch, (83, 34), (83, 85), gold, 18)
        cv2.line(patch, (51, 60), (104, 60), gold, 14)
        cv2.line(patch, (79, 57), (56, 79), gold, 16)
        cv2.rectangle(patch, (113, 52), (144, 83), gold, 12)

    def test_webgl_gold_win_precedes_other_calls(self):
        for x in (1347, 980, 613):
            with self.subTest(slot=x):
                self.a.fill(0)
                self._web_skip()
                if x == 980:
                    self.a[1000:1097, 1225:1469] = (137, 91, 10)
                    self.a[1012:1050, 1300:1370] = (194, 229, 190)
                    self.assertIn('碰', buttons(self.a, False))
                self._gold_win(x)
                self.assertEqual(buttons(self.a, False), {'跳过': (1715, 1050), '荣和': (x, 1050)})
                self.assertEqual(prompt_fallback(self.a), ('荣和', (x, 1050)))
                self.a[631:648, 1217:1337] = (110, 230, 255)
                self.assertEqual(buttons(self.a, True), {'跳过': (1715, 1050), '自摸': (x, 1050)})
                self.assertEqual(prompt_fallback(self.a), ('自摸', (x, 1050)))

    def test_gold_win_requires_visible_skip_red_backing_and_strokes(self):
        self._gold_win(1347)
        self.assertEqual(buttons(self.a, False), {})
        self.assertEqual(prompt_fallback(self.a), ('', None))
        self._web_skip()
        self.assertIn('荣和', buttons(self.a, False))
        # Leave the skip button intact while the action itself fades out.
        self.a[955:1097, 1225:1469] = cv2.convertScaleAbs(self.a[955:1097, 1225:1469], alpha=.58)
        self.assertEqual(set(buttons(self.a, False)), {'跳过'})
        self.assertEqual(prompt_fallback(self.a), ('', None))
        self._gold_win(1347, backing=(74, 81, 82))
        self.assertEqual(set(buttons(self.a, False)), {'跳过'})
        self.a[955:1097, 1225:1469] = (38, 38, 150)
        self.assertEqual(set(buttons(self.a, False)), {'跳过'})
        # A gold stripe has enough bright pixels but the wrong shape.
        self.a[1060:1080, 1252:1442] = (44, 182, 250)
        self.assertEqual(set(buttons(self.a, False)), {'跳过'})
        self.assertEqual(prompt_fallback(self.a), ('', None))

    @unittest.skipUnless(RON_JPG.is_file(), 'Optional compressed white-dragon ron replay')
    def test_webgl_gold_win_compressed_replay(self):
        image = cv2.imdecode(np.fromfile(RON_JPG, np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(image.shape[:2], (411, 768))
        frame, _ = normalized(image)
        self.assertFalse(own_turn(frame))
        self.assertEqual(buttons(frame, False), {'跳过': (1715, 1050), '荣和': (1347, 1050)})
        self.assertEqual(prompt_fallback(image), ('荣和', (404, 315)))
        self.assertEqual(prompt_fallback(cv2.convertScaleAbs(image, alpha=.6)), ('', None))

    @unittest.skipUnless(WIN_CROP.is_file(), 'Optional original WebGL win crop')
    def test_real_webgl_gold_win_crop(self):
        image = cv2.imdecode(np.fromfile(WIN_CROP, np.uint8), cv2.IMREAD_COLOR)
        self.a[469:, 46:46+image.shape[1]] = image[:900]
        b = Model().read(self.a, web=True)
        self.assertEqual(b.hand, parse('567m33456p333s55z'))
        self.assertEqual(b.prompts, ['荣和'])
        self.assertEqual(b._raw_buttons, {'跳过': (1715, 1050), '荣和': (1347, 1050)})
        self.assertEqual(b._buttons.get('荣和'), (1347, 1050))
        self.assertEqual(prompt_fallback(self.a), ('荣和', (1347, 1050)))
        self.assertEqual(prompt_fallback(cv2.GaussianBlur(self.a, (3, 3), 0)), ('荣和', (1347, 1050)))
        self.assertEqual(prompt_fallback(cv2.convertScaleAbs(self.a, alpha=.6)), ('', None))

    def test_draw_shape_is_not_a_kan_or_win(self):
        self._web_skip()
        # Reduced font features from the 1857x509 first-turn screenshot.
        self.a[980:1097, 1225:1469] = (121, 82, 120)
        self.assertEqual(set(buttons(self.a, True)), {'跳过'})
        strokes = [0, 0xc18, 0xc38, 0x2c1c, 0x2c74, 0x7d3c, 0, 0]
        bits = (np.array(strokes)[:, None] >> np.arange(15, -1, -1)) & 1
        mask = cv2.resize(bits.astype('uint8'), (224, 128), interpolation=cv2.INTER_NEAREST)
        self.a[965:1093, 1235:1459][mask > 0] = (195, 170, 191)
        for full in (True, False):
            self.assertEqual(buttons(self.a, full), {'流局': (1347, 1050), '跳过': (1715, 1050)})
        self.assertEqual(prompt_fallback(self.a), ('跳过', (1715, 1050)))
        self.a[965:1097, 1225:1469] = (142, 70, 112)
        self.a[1012:1050, 1300:1370] = (194, 229, 190)
        self.assertEqual(set(buttons(self.a, True)), {'杠', '跳过'})

    def test_draw_only_on_legal_first_turn(self):
        from copy import deepcopy
        b = Board(hand=parse('1349m39p189s24564z'), indicators=['7z'], kyoku=1, left=69)
        b._candidate_points = {'流局': (1347, 1050), '跳过': (1715, 1050)}
        b._hand_points = [(400 + 120*i, 1260) for i in range(14)]
        b._own_turn = True
        refresh_buttons(b)
        self.assertEqual(set(b._buttons), {'跳过', '流局'})
        for kind in ('continued', 'river', 'meld', 'wrong_turn', 'not_enough_kinds'):
            other = deepcopy(b)
            if kind == 'continued':
                other.left = 57
            if kind == 'river':
                other.rivers[0] = ['7p']
            if kind == 'meld':
                other.melds[1] = [parse('222p')]
            if kind == 'wrong_turn':
                other._own_turn = False
            if kind == 'not_enough_kinds':
                other.hand[0] = '2m'
            refresh_buttons(other)
            self.assertEqual(set(other._buttons), {'跳过'})

    @unittest.skipUnless(os.environ.get('RIICHI_KYUUSHU_CROP'), 'Optional real first-turn crop')
    def test_real_nine_terminals_crop(self):
        raw = cv2.imdecode(np.fromfile(os.environ['RIICHI_KYUUSHU_CROP'], np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(raw.shape[:2], (509, 1857))
        self.a[881:, 324:2181] = raw[:488]  # Exclude the Windows taskbar.
        model = Model()
        b = model.read(self.a, web=True)
        self.assertEqual(b.hand, parse('1349m39p189s24564z'))
        self.assertEqual(b._raw_buttons, {'流局': (1347, 1050), '跳过': (1715, 1050)})
        self.assertEqual(b.prompts, ['流局'])
        self.assertEqual(prompt_fallback(self.a), ('跳过', (1715, 1050)))
        self.assertEqual(set(b._buttons), {'跳过'})
        # Only this second assertion supplies synthetic missing table metadata.
        b.kyoku, b.left, b.indicators, b.notes = 1, 69, ['7z'], []
        self.a[631:648, 1217:1337] = (110, 230, 255)
        attach(self.a, self.a, 0, b, model.details)
        self.assertEqual(set(b._buttons), {'流局', '跳过'})

    def test_web_skip_and_fallback(self):
        # A blank rest of the image simulates a completely unreadable hand.
        self._web_skip()
        self.assertEqual(prompt_fallback(self.a), ('', None))
        self.a[1000:1097, 1225:1469] = (70, 114, 36)
        self.a[1012:1050, 1300:1370] = (194, 229, 190)
        self.assertEqual(set(buttons(self.a, False)), {'吃', '跳过'})
        self.assertEqual(prompt_fallback(self.a), ('跳过', (1715, 1050)))
        self.a[1000:1097, 1225:1469] = (137, 91, 10)
        self.a[1012:1050, 1300:1370] = (194, 229, 190)
        self.assertEqual(set(buttons(self.a, False)), {'碰', '跳过'})
        self.a[1000:1097, 1225:1469] = (70, 39, 139)
        self.a[1012:1050, 1300:1370] = (194, 229, 190)
        self.assertEqual(prompt_fallback(self.a), ('荣和', (1347, 1050)))
        self.a[631:648, 1217:1337] = (110, 230, 255)
        self.assertEqual(prompt_fallback(self.a), ('自摸', (1347, 1050)))

    def test_decline_illegal_actions(self):
        b = self.b
        b._raw_buttons = {'跳过': (1715, 1050), '碰': (1347, 1050), '荣和': (980, 1050)}
        attach(self.a, self.a, 0, b, self.rows)
        self.assertEqual(set(b._buttons), {'跳过'})
        self.assertIsNone(riichi_point(self.a, b, '2m', None))

    def test_dealer_conflict(self):
        self.a[410:443, 1090:1150] = (0, 0, 202)
        self.a[410:443, 1410:1470] = (0, 0, 202)
        read_center(self.a, self.b)
        self.assertIn('自风待校对', self.b.warnings)

    def test_tracker_holds_confirmed_winds(self):
        tr = Tracker()
        self.b.round = 1
        tr.update(self.b)
        board = tr.update(Board(hand=self.b.hand, kyoku=1, left=43, indicators=['3z'],
                                notes=['自风待校对', '场风待校对']))
        self.assertEqual((board.seat, board.round), (2, 1))
        nxt = tr.update(Board(hand=self.b.hand, kyoku=2, left=69, indicators=['4z']))
        self.assertEqual((nxt.seat, nxt.round), (0, 0))

    def test_river_change_revalidates_a_visual_call(self):
        tr = Tracker()
        hand = parse('2235m334556p567s')
        tr.update(Board(hand=hand, kyoku=1, left=58, indicators=['7z']))
        b = Board(hand=hand, kyoku=1, left=57, indicators=['7z'], prompts=['碰'])
        b.rivers[2] = ['2m']
        b._prompt = True
        b._raw_buttons = {'跳过': (1715, 1050), '碰': (1347, 1050)}
        rows = [('hand', (346+120*i, 1176, 116, 182), tile, .98)
                for i, tile in enumerate(hand)]
        attach(self.a, self.a, 0, b, rows)
        self.assertEqual(set(b._buttons), {'跳过'})
        tr.update(b)
        self.assertEqual(b.incoming, 2)
        self.assertEqual(set(b._buttons), {'跳过', '碰'})
        from copy import deepcopy
        b2 = deepcopy(b)
        b2.incoming = -1
        b2._buttons = {'跳过': (1715, 1050)}
        tr.update(b2)
        self.assertEqual(b2.incoming, 2)
        self.assertEqual(set(b2._buttons), {'跳过', '碰'})


@unittest.skipUnless(os.environ.get('RIICHI_REPLAY_DIR'), 'Optional local board captures')
class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(os.environ['RIICHI_REPLAY_DIR'])
        cls.model = Model()

    def frame(self, name):
        return cv2.imdecode(np.fromfile(self.root/name, dtype=np.uint8), cv2.IMREAD_COLOR)

    def test_real_table_actions(self):
        for name, expected, seat, wind in (
            ('boards/12.png', {'吃', '碰', '跳过'}, 2, 0),
            ('boards/14.png', {'吃', '跳过'}, 2, 0),
            ('meldstudy/07.png', {'自摸', '跳过'}, 1, 0),
            ('meldstudy/v05.png', {'碰', '跳过'}, 2, 1),
            ('meldstudy/v06.png', set(), 2, 1),
        ):
            with self.subTest(name=name):
                b = self.model.read(self.frame(name))
                self.assertEqual(set(b._buttons), expected)
                self.assertEqual((b.seat, b.round), (seat, wind))
                self.assertEqual(len(b._hand_points), len(b.hand))

    def test_riichi_highlight(self):
        before = self.model.read(self.frame('boards/22.png'))
        self.assertEqual(set(before._buttons), {'立直', '跳过'})
        selected = self.frame('boards/25.png')
        for tile in ('4p', '6p'):
            self.assertIsNotNone(riichi_point(selected, before, tile, self.model))
        self.assertIsNone(riichi_point(selected, before, '2m', self.model))
        self.assertIsNone(riichi_point(self.frame('boards/26.png'), before, '6p', self.model))

    def test_prompt_fallbacks(self):
        self.assertEqual(prompt_fallback(self.frame('boards/12.png')), ('跳过', (1715, 1050)))
        self.assertEqual(prompt_fallback(self.frame('meldstudy/07.png')), ('自摸', (1347, 1050)))
        self.assertEqual(prompt_fallback(self.frame('boards/25.png')), ('', None))


if __name__ == '__main__':
    unittest.main(verbosity=2)
