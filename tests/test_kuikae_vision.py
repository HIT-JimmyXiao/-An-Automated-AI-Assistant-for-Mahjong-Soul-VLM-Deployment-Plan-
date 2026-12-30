"""Post-call dim slots must be seen and independently classified."""
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from actions import reactions
from engine import Board, INDEX, TILES, parse
from vision import Model, WaitForTable, regions


def called(op='吃', offer='6s', hand='24m688p5667s5z'):
    b = Board(hand=parse(hand), left=42, kyoku=4, seat=3, indicators=['4m'])
    b.melds[0] = [parse('555m')]
    b.incoming = 3
    b.rivers[3].append(offer)
    return next(c for act,c,g,_ in reactions(b) if act==op)


def scene(b, *, hide=(), change=None, raised=-1, dim=True):
    img = np.zeros((1369,2560,3),np.uint8)
    img[632:645,1230:1330] = (80,172,223)

    # A central marker encodes the face so the test can use real
    # segmentation and a deterministic classifier without model files.
    def tile(t,x,y,w,h,shaded=False):
        a = img[y:y+h,x:x+w]
        a[:] = 134 if shaded else 223
        a[h//3:2*h//3,w//3:2*w//3] = round((6+6*INDEX[t])*(134/223 if shaded else 1.))
    tile(b.indicators[0],140,50,64,92)
    for i,t in enumerate(b.hand):
        if i not in hide:
            tile((change or {}).get(i,t),346+120*i,1176-60*(i==raised),
                 116,182,dim and INDEX[t] in b.banned)
    for i,t in enumerate(sum(b.melds[0],[])):
        tile(t,2320-96*i,1200,88,102)
    return img


class KuikaeVision(unittest.TestCase):
    def setUp(self):
        def center(a,b):
            b.left,b.kyoku,b.seat = 42,4,3
        p = patch('vision.read_center',side_effect=center)
        p.start()
        self.addCleanup(p.stop)
        self.model = Model.__new__(Model)
        self.model.predict = self.classify

    def classify(self,patches):
        return [(TILES[round(float(a[a.shape[0]//2,a.shape[1]//2,0])/6)-1],.99)
                for a in patches]

    def test_two_dark_tiles_after_middle_chi(self):
        b = called()
        img = scene(b)
        self.assertEqual(sum(r[0]=='hand' for r in regions(img,0)),6)
        with self.assertRaises(WaitForTable):
            self.model.read(img,web=True)
        for w in (2560,1640,1280):
            with self.subTest(width=w):
                src = cv2.resize(img,(w,round(w*1369/2560)))
                current = self.model.read(src,web=True,post_call=b)
                self.assertEqual(current.hand,parse('24m688p66s5z'))
                self.assertEqual(current._blocked_slots,{5,6})
                self.assertEqual(current.banned,[INDEX['6s']])
                self.assertEqual(len(current._hand_points),8)
                self.assertAlmostEqual(current._hand_points[7][0],1244*w/2560,delta=2)

    def test_pon_and_cross_exchange_with_raised_discard(self):
        for b in (called('碰','2m','2224m688p57s5z'),
                  called('吃','4m','1238m688p57s5z')):
            with self.subTest(hand=b.hand):
                current = self.model.read(scene(b,raised=7),post_call=b)
                self.assertEqual(current._blocked_slots,{0})
                self.assertEqual(current.hand,b.hand)
                self.assertEqual(len(current._hand_points),8)
                self.assertLess(current._hand_points[-1][1],1220)
                self.assertEqual(current.banned,b.banned)

    def test_unrelated_frames_cannot_fill_gaps(self):
        for error in ('missing','wrong_dim','wrong_bright','wrong_meld','turn',
                      'wall','changed_river','confidence','opponent'):
            with self.subTest(error=error):
                b = called()
                img = scene(b)
                if error=='missing':img = scene(b,hide=[6])
                if error=='wrong_dim':img = scene(b,change={5:'4s'})
                if error=='wrong_bright':img = scene(b,change={0:'1m'})
                if error=='wrong_meld':b.melds[0][0]=parse('111m')
                if error=='turn':img[632:645,1230:1330]=0
                if error=='wall':b.left=41
                if error=='changed_river':b.rivers[0].append('1m')
                if error=='opponent':b.rivers[2].append('1m')
                def classify(patches):
                    return [(t,.70 if t=='6s' and error=='confidence' else p)
                            for t,p in self.classify(patches)]
                self.model.predict=classify
                with self.assertRaises(WaitForTable):
                    self.model.read(img,post_call=b)

    def test_all_bright_still_obeys_post_call_ban(self):
        b = called()
        img = scene(b,dim=False)
        self.assertEqual(self.model.read(img).banned,[])
        self.assertEqual(self.model.read(img,post_call=b)._blocked_slots,{5,6})


if __name__ == '__main__':
    unittest.main()
