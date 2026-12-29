"""Regression tests for the two East 4 offers and the background transition."""
from pathlib import Path
from unittest.mock import patch
import json
import os
import sys
import unittest

import cv2
import numpy as np
from engine import Board,analyze
from vision import Model
import table_link

class SnapTests(unittest.TestCase):
    def test_only_correct_minimized_host_can_be_parked(self):
        target=(11,42,3.0)
        with patch.object(table_link,'table_id',return_value=target), \
             patch.object(table_link.C.windll.user32,'IsIconic',return_value=True) as iconic, \
             patch.object(table_link,'park',return_value=True) as park:
            self.assertFalse(table_link.keep_rendering((12,42,3.0)))
            iconic.return_value=False
            self.assertFalse(table_link.keep_rendering(target))
            park.assert_not_called()
            iconic.return_value=True
            self.assertTrue(table_link.keep_rendering(target))
            park.assert_called_once_with(True,expected=target)

    @unittest.skipUnless(os.getenv('RIICHI_KAN_CROP'),'Optional actual windowed screenshot')
    def test_stacked_south_kan(self):
        src=cv2.imdecode(np.fromfile(os.environ['RIICHI_KAN_CROP'],np.uint8),1)
        model=Model()
        client=src[31:750,1:-1]
        for frame in (client,cv2.resize(client,(1278,720)),cv2.resize(client,(1280,720))):
            b=model.read(frame,web=True)
            self.assertEqual(b.melds[3],[['2z']*4])
            self.assertEqual(b.indicators,['4z','8p'])
            self.assertEqual(b.stock()[28]['left'],0)
            self.assertFalse(b.check())

    def test_riichi_offers_and_kan_correction(self):
        for stamp,recorded,wait,raw,scores in [
            ('pass','切1万',{'2m':4},1917.891,(4136.3653,4167.4952)),
            ('declare','立直 → 切7万',{'5p':3,'8p':3},1552.4211,(5538.8282,5594.6954))]:
            p=Path(__file__).resolve().parents[1]/'live'/'verify'/('riichi_'+stamp+'.json')
            if not p.exists():self.skipTest('Optional recorded East 4 offers')
            row=next(e for e in json.loads(p.read_text(encoding='utf8')) if e.get('board'))
            # Keep the original log intact. Both offers predate tempo and ura.
            self.assertEqual(row['best'],recorded)
            self.assertAlmostEqual(row['options'][0]['utility'],raw,places=3)
            b=Board(**row['board'])
            self.assertIn('立直',b.prompts)
            for adjust,score in enumerate(scores):
                if adjust:b.melds[3][0].append('2z')
                with patch('gpu_tree.simulate',return_value={}):
                    r=analyze(b)
                riichi=r['best']
                self.assertEqual(riichi['label'],'立直 → 切7万')
                self.assertGreater(riichi['riichi_bonus'],0.)
                self.assertGreater(riichi['ura_ev'],0.)
                self.assertEqual({w['tile']:w['n'] for w in riichi['waits']},wait)
                self.assertAlmostEqual(riichi['utility'],score,places=3)

if __name__=='__main__':unittest.main()
