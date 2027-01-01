"""Offline ranked menu, scroll, table and rematch checks at every higher tier."""
import unittest
from unittest.mock import Mock, patch

import numpy as np

import lobby
from test_lobby import glyph_page, word
from test_room_selection import replay, question

HIGHER = ('金之间', '玉之间', '王座之间')
TOP = glyph_page(lobby._RANKED)


def scrolled():
    # Only Gold is an anchor here. Color-neutral placeholder rows stand
    # for the two OCR inputs, whose contents are tested separately.
    page = TOP.copy()
    page[212:] = 0
    for y in (307, 411, 515):
        block = page[y-32:y+32, 819:1011]
        block[:] = TOP[430:494, 819:1011]
        if y != 307:
            block[:, :, :2] = block[:, :, 2:3]
    return page


def submenu(room):
    page = glyph_page(lobby._SILVER)
    tail = page[153:189, 906:974].copy()
    page[153:189, 870:992] = 0
    x = 906 + (16 if room == '王座之间' else 0)
    page[153:189, x:x+68] = tail
    page[154:188:4, x-33:x-3] = (58, 161, 216)
    return page


def engine(room):
    def rec(crops):
        if len(crops) == 4:
            text = room
        else:
            text = '玉之间' if crops[0].shape[1] == 196 else '王座之间'
        return [(text, .99)] * len(crops), None
    mock = Mock()
    mock.text_rec.side_effect = rec
    return mock


class HigherRoomTests(unittest.TestCase):
    def twice(self, policy, page):
        self.assertIsNone(policy.observe(page)[1])
        return policy.observe(page)

    def test_ranked_menu_to_four_player_east(self):
        for room, y in zip(HIGHER, (462, 411, 515)):
            with self.subTest(room=room):
                with self.assertRaises(ValueError):
                    lobby.Lobby('四人南', room)
                policy = lobby.Lobby(room=room)
                policy._ocr = engine(room)
                page = TOP
                with patch.object(policy, '_ocr_words', return_value=[]) as words:
                    if room != '金之间':
                        action = self.twice(policy, page)
                        self.assertEqual(action, ('向下滚动房间列表', (842, 446)))
                        self.assertTrue(policy.recheck_queue(page, *action))
                        words.return_value = [word('匹配中')]
                        self.assertFalse(policy.recheck_queue(page, *action))
                        words.return_value = []
                        page = scrolled()
                        self.assertFalse(policy.recheck_queue(page, *action))
                    choice = self.twice(policy, page)
                    self.assertEqual(choice, ('选择' + room, (915, y)))
                    self.assertTrue(policy.recheck_queue(page, *choice))
                    menu = submenu(room)
                    self.assertEqual(policy.mode_heading(menu).text, room)
                    self.assertFalse(policy.recheck_queue(menu, *choice))
                    mode = self.twice(policy, menu)
                    self.assertEqual(mode, (room + ' · 四人东', (915, 254)))
                    self.assertTrue(policy.recheck_queue(menu, *mode))
                    self.assertFalse(policy.recheck_queue(glyph_page(lobby._SILVER), *mode))
                    words.return_value = [word('取消匹配')]
                    self.assertFalse(policy.recheck_queue(menu, *mode))

    def test_clipped_rows_and_conflicting_readings_do_not_authorize_clicks(self):
        policy = lobby.Lobby(room='玉之间')
        policy._ocr = engine(policy.room)
        clipped = TOP.copy()
        clipped[534:571, 819:1011] = TOP[430:467, 819:1011]
        self.assertNotIn(policy.room, [w.text for w in policy.ranked_rows(clipped)])
        policy._stage = 'ranked'
        words = [word('段位場'), word('金之間', y=462), word('玉之間', y=560)]
        self.assertIsNone(policy._decide(words, 1280, 684)[1])
        conflicted = [('玉之間', .99), ('金之間', .99), ('玉之間', .99)]
        policy._ocr.text_rec.side_effect = None
        policy._ocr.text_rec.return_value = conflicted, None
        self.assertFalse(policy.ranked_rows(scrolled()))
        policy._ocr.text_rec.return_value = conflicted + [('王座之間', .99)], None
        self.assertIsNone(policy.mode_heading(submenu(policy.room)))

    def test_scroll_back_to_lower_room(self):
        for room in ('银之间', '铜之间'):
            policy = lobby.Lobby(room=room)
            policy._ocr = engine(room)
            self.assertEqual(self.twice(policy, scrolled()), ('向上滚动房间列表', (842, 286)))
            self.assertEqual(self.twice(policy, TOP)[0], '选择' + room)

    def test_disabled_modes_do_not_hide_header_or_trigger_selection(self):
        for room in HIGHER:
            policy = lobby.Lobby(room=room)
            policy._ocr = engine(room)
            page = submenu(room)
            page[220:390] = 0
            self.assertEqual(policy.mode_heading(page).text, room)
            with patch.object(policy, '_ocr_words', return_value=[]):
                self.assertIsNone(self.twice(policy, page)[1])

    def test_locked_three_player_row_does_not_block_four_player_east(self):
        policy = lobby.Lobby(room='金之间')
        policy._ocr = Mock()
        policy._ocr.text_rec.side_effect = lambda crops: (
            [('金之間' if len(crops) == 4 else '段位不符', .99)] * len(crops), None)
        page = submenu(policy.room)
        page[430:494] = 0
        self.assertFalse(lobby._room_layout(page, policy._engine))
        page[451:475, 872:958] = (50, 125, 220)
        self.assertEqual(self.twice(policy, page), ('金之间 · 四人东', (915, 254)))
        page[242:266, 872:958] = (50, 125, 220)
        self.assertFalse(lobby._room_layout(page, policy._engine))

    def test_table_needs_consistent_complete_room_and_mode(self):
        table = np.zeros_like(TOP)
        table[115:150, 45:230] = (55, 160, 230)
        for room in HIGHER:
            policy = lobby.Lobby(room=room)
            policy._ocr = Mock()
            good = (room.replace('间', '間') + '・四人東', .97)
            policy._ocr.text_rec.return_value = [good, good, ('', .2)], None
            self.assertTrue(policy.note_table(table))
            for wrong in ('银之间四人东', room + '三人东', room + '四人南'):
                policy._ocr.text_rec.return_value = [good, good, (wrong, .99)], None
                self.assertFalse(policy.note_table(table))
            policy._ocr.text_rec.return_value = [good, ('之间四人东', .98), ('', .1)], None
            self.assertFalse(policy.note_table(table))

    def test_replay_and_rematch_are_room_specific(self):
        for room in HIGHER:
            policy = lobby.Lobby(room=room)
            with patch.object(policy, '_words', return_value=replay(policy.expected)):
                self.assertEqual(self.twice(policy, TOP)[0], policy.expected + ' · 再来一场')
            with patch('lobby._locate_gold', return_value=(525, 501)), \
                    patch.object(policy, '_fixed_words') as lines:
                for name in ('银之间四人东', room + '三人东', room + '四人南', '之间四人东'):
                    lines.return_value = question(name)
                    self.assertIsNone(policy._rematch(TOP))
                lines.return_value = question(policy.expected)
                self.assertEqual(self.twice(policy, TOP), ('确认匹配 · ' + policy.expected, (525, 501)))


if __name__ == '__main__':
    unittest.main()
