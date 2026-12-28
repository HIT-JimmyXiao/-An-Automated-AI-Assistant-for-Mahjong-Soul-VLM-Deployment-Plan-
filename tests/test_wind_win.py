"""Regression cases for the North-seat opening and the WebGL win prompt."""
from pathlib import Path
import json
import os
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch,Mock
import numpy as np
import cv2
from engine import Board,parse,analyze,counts
from autoplay import Session,plan
from expectation import _wind_ties,wind_preference
from reference import detail

class WindTests(unittest.TestCase):
    def test_north_seat_east_round(self):
        b=Board(hand=parse('6m3457p30668s1234z'),seat=3,round=0,kyoku=2,left=62,
                indicators=['4s'],scores=[25000]*4)
        for n in (0,1,2):
            b.rivers=[[],['2z'] if n else [],['8m'] if n else [],['2z'] if n==2 else []]
            r=analyze(b)
            self.assertIn(r['best']['discard'],('2z','3z') if not n else ('2z',))
            scores={c['discard']:c for c in r['options']}
            for t in ('1z','4z'):
                self.assertGreater(r['best']['utility'],scores[t]['utility'])
                self.assertIn('风',detail(scores[t]))
                for c in scores.values():
                    self.assertAlmostEqual(c['attack'],.88*c['long_ev']+.12*c['ev']+
                                           c['win_preference']+c['shape_adjustment'])

    def test_first_draw_does_not_split_a_wind_tie_blindly(self):
        h=counts(parse('1234z'));stock=[3]*34
        mask=15<<27
        self.assertEqual(_wind_ties(mask,h,stock,4,[1,0,0,1],0),6<<27)
        self.assertEqual(_wind_ties(mask,h,stock,4,[2,0,0,0],0),14<<27)
        self.assertEqual(_wind_ties(mask,h,stock,4,[1,0,0,1],6<<27),mask)
        stock[30]=1
        self.assertEqual(_wind_ties(mask,h,stock,4,[1,0,0,1],0),14<<27)

    def test_exceptions_and_payout_independence(self):
        def run(*,hand='24z',north_left=3,weight=.01,loss=0,extra=0,special='',sh=3,lead=5):
            b=Board(hand=parse(hand),seat=3)
            stock=[3]*34;stock[30]=north_left
            opts=[dict(discard=t,label=t,loss=loss if t=='2z' else 0,shanten=sh,risk_weight=weight,
                       utility=10+(lead if t=='4z' else 0),ukeire=20+(extra if t=='4z' else 0),
                       ev=0.,long_ev=70.,attack=10.,win2=0.,expected_shanten=2.5,
                       routes=[special],shape_adjustment=0.) for t in ('2z','4z')]
            wind_preference([(b,c) for c in opts],stock)
            self.assertEqual(opts[1]['long_ev'],70.)
            return opts[1].get('wind_adjustment',0.)
        self.assertLess(run(),0)
        for args in [dict(hand='224z'),dict(hand='244z'),dict(loss=1),dict(north_left=1),
                     dict(weight=.72),dict(weight=.55),dict(extra=1),dict(lead=150),
                     dict(special='七对'),dict(special='国士无双'),dict(sh=0)]:
            self.assertEqual(run(**args),0,args)

    @unittest.skipUnless(os.getenv('RIICHI_NORTH_CAPTURE'),'Optional North seat full screenshot')
    def test_real_screen_seat_rivers_and_stock(self):
        from vision import Model
        img=cv2.imdecode(np.fromfile(os.environ['RIICHI_NORTH_CAPTURE'],np.uint8),1)
        b=Model().read(img[23:],web=True)
        self.assertEqual(b.seat,3)
        self.assertIn(b.round,range(4))
        self.assertIn(b.kyoku,range(1,5))
        self.assertTrue(b.rivers[0])
        self.assertTrue(any(b.rivers[1:]))
        self.assertEqual([t['river'] for t in b.stock()],list(counts(sum(b.rivers,[]))))
        self.assertTrue(all(0 <= t['left'] <= 4 for t in b.stock()))
        # Optional fixture-specific labels, kept outside the repository.
        # Example JSON: {"round":0,"kyoku":2,"rivers":["1p","2s","3m","4z"]}
        if os.getenv('RIICHI_NORTH_EXPECTED'):
            expected=json.loads(os.environ['RIICHI_NORTH_EXPECTED'])
            self.assertEqual((b.round,b.kyoku),(expected['round'],expected['kyoku']))
            self.assertEqual(b.rivers,[parse(code) for code in expected['rivers']])

class WinDispatchTests(unittest.TestCase):
    def setUp(self):
        self.img=np.zeros((500,940,3),np.uint8)
        self.grab=SimpleNamespace(hwnd=11,rect=(0,0,940,500),frame=lambda:self.img.copy())
        self.log=Mock()
        self.s=Session('四人东',self.log)
        for name,p in [('client',patch('autoplay.client_id',return_value=(11,42,3))),
                       ('send',patch('autoplay.send_local',return_value=True)),
                       ('clock',patch('autoplay.monotonic',return_value=10.)),
                       ('confirmed',patch.object(type(self.s.lobby),'confirmed',True))]:
            setattr(self,name,p.start());self.addCleanup(p.stop)
        self.s.verified_at=9.

    def test_visible_win_takes_priority_over_missing_metadata(self):
        b=Board(warnings=['牌面遮挡'])
        b._raw_buttons=b._candidate_points={'荣和':(300,200),'跳过':(450,200)}
        self.assertEqual(plan(b,dict(error='无法读牌'))[:2],('荣和',(300,200)))

    def test_red_win_appearing_during_skip_cancels_it(self):
        self.s.bind(self.grab)
        with patch('table_targets.prompt_fallback',return_value=('荣和',(300,200))):
            self.assertFalse(self.s.send(self.grab,self.img,(450,200),'跳过',('提示','跳过')))
        self.send.assert_not_called()

    def test_discard_log_waits_for_the_river_animation(self):
        b=Board(hand=parse('123567m234p789s22z'),seat=1,round=1,kyoku=2,left=60)
        self.s.awaiting=('切南',9.,tuple(b.hand),(),(),None,None)
        b.hand.remove('2z')
        self.s.receipt(b)
        self.assertEqual(self.s.confirmations,1)
        self.log.observed.assert_not_called()
        b.rivers[0]=['4z']
        self.s.receipt(b)
        b.rivers[0]=['2z']
        self.s.receipt(b)
        self.log.observed.assert_not_called()
        self.s.receipt(b)
        self.log.observed.assert_called_once_with('切南',b)

    def test_missing_river_does_not_turn_into_a_guessed_discard(self):
        b=Board(hand=parse('123567m234p789s22z'),seat=1,round=1,kyoku=2,left=60)
        self.s.awaiting=('切南',9.,tuple(b.hand),(),(),None,None)
        b.hand.remove('2z')
        self.s.receipt(b)
        self.clock.return_value=13.
        self.s.receipt(b)
        self.log.observed.assert_called_once_with('切南',None)

    def test_unconfirmed_or_changed_prompt_cannot_win(self):
        with patch('table_targets.prompt_fallback',side_effect=[('自摸',(300,200)),('自摸',(300,200)),('跳过',(450,200))]):
            self.s.fast_win(self.grab,self.img)
            self.send.assert_not_called()
            self.s.fast_win(self.grab,self.img)
            self.send.assert_not_called()
        self.s.verified_at=-100
        self.assertFalse(self.s.fast_win(self.grab,self.img))

    @unittest.skipUnless(os.getenv('RIICHI_RED_CAPTURE'),'Optional red dragon screenshot')
    def test_real_red_dragon_retry_stops_on_new_prompt_or_turn(self):
        from vision import Model
        raw=cv2.imdecode(np.fromfile(os.environ['RIICHI_RED_CAPTURE'],np.uint8),1)
        self.img=raw[31:891,1:1642]
        self.grab.rect=(0,0,1641,860)
        model=Model()
        b=model.read(self.img,web=True)
        r=analyze(b)
        self.assertEqual(r['best']['discard'],'7z')
        self.assertEqual(b._hand_points[12],(1177,796))
        def step(t):
            self.clock.return_value=t
            self.s.table(self.grab,self.img,b,r,model)
        for i in range(13):step(10.+i*.2)
        self.assertEqual(self.send.call_count,4)
        self.assertEqual(self.s.retries,3)
        for c in self.send.call_args_list:
            x,y=c.args[1]
            self.assertTrue(1141<x<1213 and 739<y<853)
        from copy import deepcopy
        for i,attr in enumerate(('_own_turn','_prompt','hand','left','rivers')):
            nxt=deepcopy(b)
            if attr=='_own_turn':nxt._own_turn=False
            if attr=='_prompt':nxt._prompt=True
            if attr=='hand':nxt.hand[-2]='2s'
            if attr=='left':nxt.left-=1
            if attr=='rivers':nxt.rivers[0].append('7z')
            with patch.object(model,'read',return_value=nxt):
                step(14.+i)
                step(14.2+i)
            self.assertEqual(self.send.call_count,4,attr)
        step(19.)
        step(19.2)
        self.assertEqual(self.send.call_count,5)
        self.assertEqual(self.log.sent.call_args.args[3],self.send.call_args.args[1])
        self.s.stop()
        step(21.)
        step(21.2)
        self.assertEqual(self.send.call_count,5)

    def test_fast_win_even_during_skip_delay_and_riichi(self):
        self.s.settle_until=20.
        self.s.pending=('stale',)
        with patch('table_targets.prompt_fallback',return_value=('自摸',(300,200))):
            self.s.fast_win(self.grab,self.img)
            self.clock.return_value=10.1
            self.s.fast_win(self.grab,self.img)
            self.s.fast_win(self.grab,self.img)
        self.assertIsNone(self.s.pending)
        self.send.assert_called_once_with(11,(300,200),(940,500))
        self.log.sent.assert_called_once_with(None,None,'自摸',(300,200),0)

    @unittest.skipUnless(os.getenv('RIICHI_WIN_CROP'),'Optional real win crop')
    def test_real_win_to_dispatch(self):
        raw=cv2.imdecode(np.fromfile(os.environ['RIICHI_WIN_CROP'],np.uint8),1)
        self.img=np.zeros((1369,2560,3),np.uint8)
        self.img[469:,46:46+raw.shape[1]]=raw[:900]
        self.grab.rect=(0,0,2560,1369)
        self.assertTrue(self.s.fast_win(self.grab,self.img))
        self.send.assert_not_called()
        self.assertTrue(self.s.fast_win(self.grab,self.img))
        self.send.assert_called_once_with(11,(1347,1050),(2560,1369))
        self.assertEqual(self.s.status,'已发送 · 荣和')
        self.s.stop()
        self.assertFalse(self.s.fast_win(self.grab,self.img))

if __name__=='__main__':unittest.main()
