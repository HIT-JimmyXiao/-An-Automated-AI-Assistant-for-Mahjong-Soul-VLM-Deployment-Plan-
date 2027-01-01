"""Offline checks of coin-shortage decisions, geometry and safe exits."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

import funds_notice as funds
from test_idle_notice import GOLD, NAVY, notice


def words(*labels):
    return [SimpleNamespace(text=t) for t in labels]


def question(small=False):
    img = np.zeros((1369, 2560, 3), np.uint8)
    left, top, right, bottom, y = ((770,383,1797,985,876) if small else
                                  (580,250,1975,1120,1007))
    cv2.rectangle(img, (left,top), (right,bottom), NAVY, -1)
    cv2.rectangle(img, (left,top), (right,bottom), GOLD, 8)
    for x in range(1090,1470,44):
        cv2.rectangle(img, (x,620), (x+34,657), (240,240,240), 3)
    cv2.rectangle(img, (885,y-38), (1221,y+38), GOLD, -1)
    cv2.rectangle(img, (1335,y-38), (1671,y+38), (132,78,49), -1)
    return img


class FundsTests(unittest.TestCase):
    def setUp(self):
        self.ocr = Mock()
        self.lobby = SimpleNamespace(room='银之间',mode='四人东',_fixed_words=self.ocr)

    def detect(self, img):
        return funds.detect(img,self.lobby)

    def test_passive_message_only_and_confirmation_glyph(self):
        img = notice(((642,4),))
        for msg in ('铜币不足','您的銅幣餘額不足！','入場費不足，無法進行匹配。',
                    '您持有的金幣不夠，請選擇其他房間。'):
            for w,h in [(2560,1369),(1280,685)]:
                with self.subTest(msg=msg,w=w):
                    self.ocr.return_value = [(msg,.98)]
                    sample = cv2.resize(img,(w,h),interpolation=cv2.INTER_AREA)
                    self.assertEqual(self.detect(sample), (funds.FUNDS,(w//2,round(876*h/1369))))
        img[847:905,1228:1332] = GOLD
        self.assertIsNone(self.detect(img))

    def test_uncertain_unrelated_or_transactional_single_button_is_never_clicked(self):
        img = notice(((642,10),))
        for text in ('金币', '段位不足', '铜之间铜币不足', '余额不足','勾玉不足',
                     '铜币不足要购买吗？','铜币不足，确认扣除', '铜币不足，充值',
                     '請購買銅幣','銅幣不足，是否要兌換？','確認','铜币不足，是否使用道具？'):
            self.ocr.return_value = [(text,.999)]
            self.assertIsNone(self.detect(img),text)
        for response in (None, [], [('铜币不足',.88)], [('铜币不足',float('nan'))],
                         [('铜币不足',.97),('充值',.99)]):
            self.ocr.return_value = response
            self.assertIsNone(self.detect(img))
        self.ocr.side_effect = RuntimeError()
        self.assertIsNone(self.detect(img))

    def test_ocr_omits_traditional_currency_only_restore_two_matching_glyphs(self):
        from PIL import ImageFont
        try:
            font = ImageFont.truetype('msjhbd.ttc',44)
        except OSError:
            self.skipTest('Traditional Chinese test typeface unavailable')
        for message,accepted in [('銅幣不足',True),('金幣不足',True),('段位不足',False),
                                 ('銀幣不足',False),('道具不足',False),('不足',False),
                                 ('嗨呀，銅幣不足無法入場，請去更簡單的場次',True),
                                 ('嗨呀，段位不足無法入場，請去更簡單的場次',False)]:
            img = notice(())
            mask = font.getmask(message,mode='L')
            w,h = mask.size
            ink = np.asarray(mask,dtype=np.uint8).reshape(h,w)
            x,y = 1280-w//2,640-h//2
            img[y:y+h,x:x+w][ink>90] = 240
            result='嗨呀不足無法入場請去更簡單的場次' if message.startswith('嗨呀') else '不足'
            self.ocr.return_value = [(result,.995)]
            for size in ((2560,1369),(1280,684)):
                with self.subTest(text=message,size=size):
                    sample = cv2.resize(img,size,interpolation=cv2.INTER_AREA)
                    self.assertEqual(bool(self.detect(sample)),accepted)
        self.ocr.return_value = [('不足',.999)]
        self.assertIsNone(self.detect(notice(((642,2),))))

    def test_only_a_verified_negative_control_on_a_two_button_offer(self):
        for small,y in [(True,876),(False,1007)]:
            for w,h in [(2560,1369),(1280,685),(1920,1080)]:
                with self.subTest(small=small,w=w):
                    img = question(small)
                    if (w,h)==(1920,1080):
                        img = img[:,63:-63]
                    img = cv2.resize(img,(w,h),interpolation=cv2.INTER_AREA)
                    self.ocr.side_effect = [[('銅幣不足，是否前往商店購買？',.99)],[('取消',.98)]]
                    self.assertEqual(self.detect(img), (funds.FUNDS,(
                        round(w/2+223*h/1369),round(y*h/1369))))
        for label,score in (('确认',.99),('购买',.99),('取消',.86),('取消兑换',.99)):
            self.ocr.side_effect = [[('銅幣不足，是否進行兌換？',.99)],[(label,score)]]
            self.assertIsNone(self.detect(question()))

    def test_higher_rooms_treat_notices_as_single_rejections(self):
        for room,text in (('王座之间','銅幣不足'),('玉之间','段位不符'),('金之间','房間已滿')):
            self.lobby.room=room
            self.ocr.side_effect=[[(text,.99)],[('取消',.99)]]
            self.assertEqual(funds.entry_notice(question(),self.lobby),(funds.DENIED,(1503,1007)))
            self.ocr.side_effect=[[(text,.99)],[('購買',.99)]]
            self.assertIsNone(funds.entry_notice(question(),self.lobby))

    def test_rank_lock_needs_selected_row_room_and_two_agreeing_reads(self):
        img=np.zeros((1369,2560,3),np.uint8)
        img[314:354,1570:1594]=GOLD
        img[314:354,1616:1700]=GOLD
        img[491:526,1770:1930]=(35,90,220)
        self.lobby.room='玉之间'
        title=SimpleNamespace(text='玉之间',x=1864,y=342,anchored=True)
        self.lobby.mode_heading=Mock(return_value=title)
        self.ocr.side_effect=[[('段位不符',.99)]*2,[('返回',.99)]]
        self.assertEqual(funds.mode_back(img,self.lobby,locked=True),(1660,340))
        self.ocr.side_effect=[[('段位不符',.99),('段位不符',.89)]]
        self.assertIsNone(funds.mode_back(img,self.lobby,locked=True))
        self.lobby.mode='四人南'
        self.assertIsNone(funds.mode_back(img,self.lobby,locked=True))
        self.lobby.mode='四人东'
        title.text='金之间'
        self.assertIsNone(funds.mode_back(img,self.lobby,locked=True))

    def test_gray_close_icon_is_independent_of_the_purchase_button(self):
        img = question()
        img[950:1050,1300:1700] = NAVY
        self.ocr.return_value = [('銅幣不足，請前往充值。',.98)]
        self.assertIsNone(self.detect(img))
        for direction in (-1,1):
            cv2.line(img,(1868,306-direction*22),(1912,306+direction*22),(121,111,101),11)
        self.assertEqual(self.detect(img),(funds.FUNDS,(1890,306)))
        img[275:338,1858:1922] = (121,111,101)
        self.assertIsNone(self.detect(img))

    def test_wrong_context_or_flat_images_skip_ocr(self):
        for img in (None, np.zeros((684,1280,3),np.uint8), notice()[:200]):
            self.assertIsNone(self.detect(img))
        for room,mode in [('银之间','三人东'),('铜之间','四人东'),('金之间','四人南')]:
            self.lobby.room,self.lobby.mode=room,mode
            self.assertIsNone(self.detect(question()))
        self.ocr.assert_not_called()

    def test_toast_requires_room_layout_and_gives_no_click(self):
        img = np.zeros((1369,2560,3),np.uint8)
        for x in range(1192,1368,44):
            cv2.rectangle(img,(x,664),(x+36,704),(245,245,245),3)
        with patch('funds_notice._room_layout') as layout:
            layout.return_value = words('铜之间','四人东','四人南','三人东')
            self.assertIsNone(self.detect(img))
            self.ocr.assert_not_called()
            layout.return_value = words('银之间','四人东','四人南','三人东')
            self.ocr.return_value = [('銅幣不足',.99)]
            self.assertEqual(self.detect(img),(funds.FUNDS,None))
            self.ocr.return_value = [('銅幣不足，確認兌換',.99)]
            self.assertIsNone(self.detect(img))

    def test_only_verified_silver_submenu_back_after_switch(self):
        img = np.zeros((1369,2560,3),np.uint8)
        img[314:354,1570:1594] = GOLD
        img[314:354,1616:1700] = GOLD
        self.ocr.return_value = [('返回',.995)]
        self.assertIsNone(funds.back_from_silver(img,self.lobby))
        self.lobby.room='铜之间'
        with patch('funds_notice._room_layout') as layout:
            menu = words('银之间','四人东','四人南','三人东')
            menu[0].x,menu[0].y = 1864,342
            layout.return_value = menu
            self.assertEqual(funds.back_from_silver(img,self.lobby),(1660,340))
            self.ocr.return_value = [('充值',.99)]
            self.assertIsNone(funds.back_from_silver(img,self.lobby))
            self.ocr.return_value = [('返回',.995)]
            menu[0].text = '铜之间'
            self.assertIsNone(funds.back_from_silver(img,self.lobby))


if __name__ == '__main__':
    unittest.main()
