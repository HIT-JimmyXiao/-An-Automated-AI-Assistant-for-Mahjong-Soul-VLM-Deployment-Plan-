"""Offline lobby decision tests. No client, input, external service or OCR required."""
import unittest
from base64 import b64decode
from pathlib import Path
from unittest.mock import patch
import cv2
import numpy as np
from lobby import Lobby, _Word, _norm, _layout, _HOME_SHAPES, _RANKED, _SILVER, _glyph, _bronze_heading


IMAGE = np.zeros((720,1280,3), np.uint8)


def glyph_page(shapes):
    sample = np.zeros((684,1280,3),np.uint8)
    for i,(_,color,code) in enumerate(shapes):
        x,y,w,h = (915,150+104*i,192,64) if i else (922,171,104,36)
        glyph = _glyph(code,16 if i else 18)
        mask = cv2.resize(glyph,(w,h),interpolation=cv2.INTER_NEAREST)
        value = {'gold':(58,161,216),'copper':(64,78,171),'gray':(178,186,183)}[color]
        sample[y-h//2:y+h//2,x-w//2:x+w//2][mask>0] = value
    return sample


def word(text, x=900, y=200, confidence=.98):
    return _Word(_norm(text), confidence, x, y)


HOME = [word('段位場'), word('友人場', y=320), word('比賽場', y=440)]
RANKED = [word('銅之間'), word('銀之間', y=320), word('金之間', y=440)]
MODES = [word('銀之間'), word('四人東', y=320), word('四人南',y=440), word('三人東',y=560)]
END = [word('銀之間・四人東', 90, 130), word('最終順位'), word('再來一場', 970, 610),
       word('返回大廳', 360, 610)]


class LobbyTests(unittest.TestCase):
    def setUp(self):
        self.l = Lobby()

    def see(self, lines):
        with patch.object(self.l, '_words', return_value=lines):
            return self.l.observe(IMAGE)[1]

    def twice(self, lines):
        self.assertIsNone(self.see(lines))
        return self.see(lines)

    def title(self, text='银之间·四人东', confidence=.98):
        with patch.object(self.l, '_title', return_value=(_norm(text), confidence)):
            return self.l.note_table(IMAGE)

    def test_sequence_and_replay(self):
        self.assertIsNone(self.twice(RANKED))
        self.assertIsNone(self.twice(MODES))
        self.assertEqual(self.twice(HOME), (900,200))
        self.assertIsNone(self.twice(MODES))
        self.assertEqual(self.twice(RANKED), (900,320))
        self.assertEqual(self.twice(MODES), (900,320))
        self.assertFalse(self.l.confirmed)
        self.assertIsNone(self.twice(END))
        self.assertTrue(self.title())
        self.assertEqual(self.twice(END), (970,610))
        self.assertFalse(self.l.confirmed)
        self.assertIsNone(self.twice(END))

    def test_verified_results_through_requeue(self):
        folder=Path(__file__).resolve().parents[1]/'live'/'verify'
        paths=[folder/('final'+n+'.png') for n in
               ('_standings','_rank','_reward','_rematch')]
        if not all(p.exists() for p in paths):self.skipTest('需要四张本机结算画面')
        import sys
        frames=[cv2.imdecode(np.fromfile(p,dtype=np.uint8),1) for p in paths]
        expected=[('最终顺位 · 确认',(2276,1255)),('段位分 · 确认',(2276,1255)),
                  ('银之间四人东 · 再来一场',(1914,1251)),('确认匹配 · 银之间四人东',(1053,1007))]
        for image,(name,point) in zip(frames,expected):
            self.assertIsNone(self.l.observe(image)[1])
            label,matched=self.l.observe(image)
            self.assertEqual(label,name)
            self.assertTrue(matched and max(abs(a-b) for a,b in zip(matched,point))<=10)
        self.assertIsNone(self.l.observe(frames[-1])[1])
        self.assertFalse(self.l.confirmed)
        other=Lobby('四人南')
        other._ocr=self.l._ocr
        self.assertFalse(other._finish_page(frames[0]))
        self.assertFalse(other._finish_page(frames[1]))
        self.assertIsNone(other._rematch(frames[3]))
        blocked=frames[-1].copy()
        blocked[608:683,950:1560]=0
        self.assertIsNone(self.l._rematch(blocked))

    def test_half_screen_results_through_requeue(self):
        folder=Path(__file__).resolve().parents[1]/'live'/'verify'
        paths=[folder/'standings_small.png']+[folder/('final'+n+'.png') for n in
               ('_rank','_reward','_rematch')]
        if not all(p.exists() for p in paths):self.skipTest('需要本机半屏终局画面')
        import sys
        self.l._engine()
        for p,expected in zip(paths,('最终顺位','段位分','再来一场','确认匹配')):
            frame=cv2.imdecode(np.fromfile(p,np.uint8),1)
            width=round(1278/720*frame.shape[0])
            x=(frame.shape[1]-width)//2
            img=cv2.resize(frame[:,x:x+width],(1278,720),interpolation=cv2.INTER_AREA)
            self.assertIsNone(self.l.observe(img)[1])
            name,point=self.l.observe(img)
            self.assertIn(expected,name)
            self.assertIsNotNone(point)
            if expected=='最终顺位':
                self.assertLessEqual(abs(point[0]-1160),4)
                self.assertLessEqual(abs(point[1]+320-980),3)
                other=Lobby('四人南')
                other._ocr=self.l._ocr
                self.assertFalse(other._finish_page(img))
        self.assertIsNone(other._rematch(img))

    def test_match_dialog_requires_exact_mode_and_question(self):
        correct=['再來一場','要再進行一場','段位場·銀之間·四人東','的匹配對局嗎？','取消']
        with patch('lobby._gold_label',return_value=(525,500)):
            def target(values):
                with patch.object(self.l,'_fixed_words',return_value=[(s,.97) for s in values]):
                    return self.l._rematch(IMAGE)
            self.assertTrue(target(correct))
            for index,bad in [(0,'確認'),(1,'是否購買'),(2,'段位場·金之間·四人東'),
                              (2,'段位場·銀之間·三人東'),(2,'段位場·銀之間·四人南'),
                              (3,'請確認支付'),(4,'購買')]:
                values=correct.copy()
                values[index]=bad
                self.assertIsNone(target(values))

    def test_handwritten_labels_need_three_consistent_matches(self):
        # The fixture contains contours only and no user or account image.
        sample = np.zeros((171,320),np.uint8)
        for name,x,y,code in _HOME_SHAPES:
            row,col = y//4-10, x//4-28
            sample[row:row+20,col:col+56] = np.unpackbits(
                np.frombuffer(b64decode(code),np.uint8)).reshape(20,56)*255
        for size in ((1280,684),(1920,1080),(2560,1440),(960,540)):
            img = cv2.resize(sample,size,interpolation=cv2.INTER_NEAREST)
            img = cv2.cvtColor(img,cv2.COLOR_GRAY2BGR)
            labels = _layout(img)
            self.assertEqual([v.text for v in labels], ['段位场','比赛场','友人场'])
            self.assertAlmostEqual(labels[0].x / size[0], .7, delta=.01)
            self.assertFalse(_layout(img//2))
            img[size[1]//2:] = 0
            self.assertFalse(_layout(img))

    def test_south_and_ambiguous_rooms(self):
        self.l = Lobby('四人南')
        self.assertEqual(self.twice(HOME), (900,200))
        self.assertEqual(self.twice(RANKED), (900,320))
        for words in (MODES[1:], [word('金之间')] + MODES, MODES + [word('四人南',700,460)]):
            self.assertIsNone(self.twice(words))
        self.assertEqual(self.twice(MODES), (900,440))
        self.assertFalse(self.title())
        self.assertTrue(self.title('銀之間 · 四人南'))
        with self.assertRaises(ValueError):
            Lobby('三人南')

    def test_direct_entry_requires_the_full_header_and_sibling_rows(self):
        for shapes,mode,point in ((_RANKED,'四人东',(915,358)), (_SILVER,'四人东',(915,254)),
                                  (_SILVER,'四人南',(915,358))):
            frame = glyph_page(shapes)
            l = Lobby(mode)
            self.assertTrue(_layout(frame))
            self.assertIsNone(l.observe(frame)[1])
            self.assertEqual(l.observe(frame)[1],point)
        bad = frame.copy()
        bad[153:189,887:906] = 0  # Keep 金 radical and 之間 but remove the rest of 銀.
        self.assertFalse(_layout(bad))
        bad = frame.copy()
        bad[222:286],bad[326:390] = frame[326:390],frame[222:286]
        self.assertFalse(_layout(bad))
        bad = frame.copy()
        bad[222:286] = frame[430:494]
        self.assertFalse(_layout(bad))
        self.assertFalse(_layout(frame//2))

    def test_localized_web_crops_if_available(self):
        folder = Path(__file__).resolve().parents[1] / 'live' / 'verify'
        for filename,action in [('webhome.png','段位场'),('webrooms.png','银之间'),('webmodes.png','四人东')]:
            path = folder / filename
            if not path.is_file():
                self.skipTest('Optional menu crops unavailable')
            crop = cv2.imdecode(np.fromfile(path,np.uint8),1)
            frame = cv2.copyMakeBorder(crop,0,0,620,0,cv2.BORDER_CONSTANT)
            for size in ((1280,684),(2560,1369),(1920,1080),(960,540)):
                sample = cv2.resize(frame,size)
                labels = _layout(sample)
                self.assertTrue(labels)
                l = Lobby()
                self.assertIsNone(l.observe(sample)[1])
                label,point = l.observe(sample)
                self.assertIn(action,label)
                self.assertIsNotNone(point)

    def test_bronze_menu_never_selects_silver_in_the_same_slot(self):
        frame=glyph_page(_SILVER)
        frame[153:189,870:974]=0
        frame[153:189,870:974][_bronze_heading()>95]=(58,161,216)
        self.assertEqual([v.text for v in _layout(frame)],['铜之间','四人东','四人南','三人东'])
        for room in ('铜之间','银之间'):
            lobby=Lobby(room=room)
            self.assertIsNone(lobby.observe(frame)[1])
            self.assertEqual(lobby.observe(frame)[1],(915,254) if room=='铜之间' else None)

    def test_bronze_mode_header_preserves_bearing_at_multiple_sizes(self):
        from room_title import _GLYPHS
        frame=glyph_page(_SILVER)
        ref=cv2.resize((_GLYPHS['铜']*85).astype(np.uint8),(40,40),interpolation=cv2.INTER_CUBIC)
        for offset in (0,1):
            patch=frame[153:189,870:906]
            patch[:]=0
            patch[ref[offset:offset+36,offset:offset+36]>112]=(58,161,216)
            for size in ((1280,684),(2560,1369),(2536,1344),(1920,1080),(960,540)):
                page=cv2.resize(frame,size)
                words=_layout(page)
                self.assertEqual([v.text for v in words],['铜之间','四人东','四人南','三人东'])
                self.assertIsNone(Lobby()._decide(words,*size)[1])
                for index,mode in enumerate(('四人东','四人南'),1):
                    l=Lobby(mode,'铜之间')
                    self.assertIsNone(l.observe(page)[1])
                    self.assertEqual(l.observe(page),('铜之间 · '+mode,(words[index].x,words[index].y)))
        frame[153:189,887:906]=0
        self.assertFalse(_layout(frame))

    def test_join_midgame_and_return_safely(self):
        self.assertTrue(self.title())
        self.assertIsNone(self.twice([word('再来一场', 970,610)]))
        self.assertEqual(self.twice([word('對局結束'),word('返回大厅',360,610)]), (360,610))
        self.assertFalse(self.l.confirmed)
        self.assertEqual(self.twice(HOME), (900,200))

    def test_untrusted_source_never_replays(self):
        self.assertIsNone(self.twice(END))
        for title in ['银之间三人东', '玉之间四人东', '友人场·四人东', '']:
            self.assertFalse(self.title(title))
            self.assertIsNone(self.twice(END))
        self.assertFalse(self.title(confidence=.86))
        self.assertTrue(self.title())
        self.assertIsNone(self.twice(END + [word('金之间·四人东')]))
        self.assertFalse(self.l.confirmed)

    def test_confirmation_is_per_button_and_frame(self):
        self.assertIsNone(self.see(HOME))
        self.assertIsNone(self.see([word('段位场',720,200),word('友人场')]))
        self.assertIsNone(self.see(HOME))
        self.assertIsNone(self.see([]))
        self.assertIsNone(self.see(HOME))
        self.assertEqual(self.see(HOME), (900,200))
        self.assertIsNone(self.twice(HOME))

    def test_rejected_delivery_rechecks_two_frames(self):
        self.assertEqual(self.twice(HOME), (900,200))
        self.l.not_sent()
        self.assertIsNone(self.twice(RANKED))
        self.assertTrue(self.title())
        self.assertEqual(self.twice(END), (970,610))
        self.l.not_sent()
        self.assertTrue(self.l.confirmed)
        self.assertEqual(self.twice(END), (970,610))

    def test_low_confidence_obstruction_and_payment(self):
        for words in (HOME + [word('確認購買')], HOME + [word('是否花費銅幣')],
                      HOME + [word('确定')], [word('段位场',800,201),word('友人场',960,200)],
                      HOME + [word('取消匹配')], HOME[:1], HOME + [word('段位场')],
                      [word('段位场', confidence=.79), word('友人场')],
                      [word('段位场', x=210), word('比赛场')]):
            self.assertIsNone(self.twice(words))
        self.assertTrue(self.title())
        self.assertIsNone(self.twice(END + [word('支付')]))
        self.assertFalse(self.l.confirmed)
        self.assertIsNone(self.l.observe(None)[1])
        with patch.object(self.l, '_words', side_effect=RuntimeError):
            self.assertIsNone(self.l.observe(IMAGE)[1])

    def test_stale_page(self):
        with patch('lobby.monotonic',return_value=30):
            self.assertEqual(self.twice(HOME), (900,200))
        with patch('lobby.monotonic',return_value=90):
            self.assertIsNone(self.twice(RANKED))
            self.assertTrue(self.title())
        with patch('lobby.monotonic',return_value=280):
            self.assertFalse(self.l.confirmed)
            self.assertNotEqual(self.twice(END), (970,610))


if __name__ == '__main__':
    unittest.main(verbosity=2)
