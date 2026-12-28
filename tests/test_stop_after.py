"""Offline match-end and dispatch tests. All window and input calls are mocked."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]

import cv2
import numpy as np
from autoplay import Session
from lobby import Lobby, _Word
from reference import demo


class StopAfterTests(unittest.TestCase):
    def setUp(self):
        self.img=np.zeros((500,940,3),np.uint8)
        self.grab=SimpleNamespace(hwnd=11,rect=(0,0,940,500),frame=lambda:self.img.copy())
        self.s=Session('四人东')
        self.ident=self.mock('autoplay.client_id',return_value=(11,42,3))
        self.send=self.mock('autoplay.send_local',return_value=True)
        self.clock=self.mock('autoplay.monotonic',return_value=10.)
        self.prompt=self.mock('table_targets.prompt_fallback',return_value=(None,None))
        self.home=[_Word('段位场',.99,700,125),_Word('友人场',.99,700,275)]

    def mock(self,name,**kwargs):
        p=patch(name,**kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def tick(self,dt=.8):
        self.clock.return_value+=dt

    def menu(self):
        self.s.menu(self.grab,self.img)
        self.tick()

    def toggle(self):
        self.s.set_finish_after(True)
        self.s.set_finish_after(False)

    def test_unseen_match_final_requires_two_frames_and_never_clicks(self):
        self.s.set_finish_after(True)
        self.assertFalse(self.s.lobby.confirmed)
        with patch.object(self.s.lobby,'finish_marker',return_value='终局') as read:
            self.assertTrue(self.s.fast_win(self.grab,self.img))
            self.s.menu(self.grab,self.img)
            self.assertEqual(read.call_count,1)
            self.assertFalse(self.s.stopped.is_set())
            self.tick()
            self.assertTrue(self.s.fast_win(self.grab,self.img))
        self.assertTrue(self.s.finished.is_set() and self.s.stopped.is_set())
        self.assertFalse(self.s.set_finish_after(False))
        self.menu()
        self.assertIn('本场已结束',self.s.status)
        self.send.assert_not_called()

    def test_lobby_blocks_all_suggestions_even_when_no_match_was_seen(self):
        self.s.set_finish_after(True)
        with patch('lobby._layout',return_value=self.home),patch.object(self.s.lobby,'observe') as propose:
            self.menu()
            self.assertFalse(self.s.finished.is_set())
            self.menu()
            propose.assert_not_called()
        self.assertTrue(self.s.finished.is_set())
        self.assertIn('大厅',self.s.status)
        self.send.assert_not_called()

    def test_no_match_end_on_uncertainty_expiry_or_geometry_change(self):
        self.s.set_finish_after(True)
        with patch.object(self.s.lobby,'finish_marker',side_effect=['终局',None,'终局','终局','终局','大厅','大厅']):
            self.menu()
            self.menu()
            self.menu()
            self.tick(9)
            self.menu()
            self.grab.rect=(1,0,940,500)
            self.menu()
            self.menu()
            self.assertFalse(self.s.finished.is_set())
            self.menu()
        self.assertIn('大厅',self.s.status)
        self.send.assert_not_called()

    def test_ambiguous_frames_cannot_post_a_menu_target(self):
        self.s.set_finish_after(True)
        with patch.object(self.s.lobby,'observe',return_value=('再来一场',(730,425))) as propose:
            self.menu()
            self.menu()
            propose.assert_not_called()
        self.assertFalse(self.s.send(self.grab,self.img,(730,425),'确认',('菜单','确认')))
        self.assertFalse(self.s.finished.is_set())
        self.send.assert_not_called()

    def test_pending_finish_can_be_cancelled_during_ocr(self):
        self.s.set_finish_after(True)
        def cancel(*args,**kwargs):
            self.s.set_finish_after(False)
            return '终局'
        with patch.object(self.s.lobby,'finish_marker',return_value='终局') as read:
            self.menu()
            read.side_effect=cancel
            self.menu()
            self.assertFalse(self.s.finished.is_set() or self.s.finish_after.is_set())
            self.s.set_finish_after(True)
            read.side_effect=None
            self.menu()
            self.assertFalse(self.s.finished.is_set())
            self.menu()
        self.assertTrue(self.s.finished.is_set())
        self.send.assert_not_called()

    def test_manual_stop_during_result_read_is_immediate(self):
        self.s.set_finish_after(True)
        def stop(*args,**kwargs):
            self.s.stop()
            return '终局'
        with patch.object(self.s.lobby,'finish_marker',return_value='终局') as read:
            self.menu()
            read.side_effect=stop
            self.menu()
        self.assertTrue(self.s.stopped.is_set())
        self.assertFalse(self.s.finished.is_set())
        self.assertFalse(self.s.set_finish_after(False))
        self.send.assert_not_called()

    def test_toggle_invalidates_half_confirmed_menu_then_resumes(self):
        with patch.object(self.s.lobby,'_words',return_value=self.home):
            self.menu()
            self.toggle()
            self.menu()
            self.send.assert_not_called()
            self.menu()
        self.send.assert_called_once_with(11,(700,125),(940,500))

    def test_toggle_during_recognition_cannot_dispatch_stale_target(self):
        def read(img):
            self.toggle()
            return self.home
        with patch.object(self.s.lobby,'_words',return_value=self.home) as words:
            self.menu()
            words.side_effect=read
            self.menu()
            self.assertEqual(self.s.lobby._stage,'unknown')
            self.send.assert_not_called()
            words.side_effect=None
            self.menu()
            self.send.assert_not_called()
            self.menu()
        self.assertEqual(self.send.call_count,1)

    def test_toggle_and_cancel_during_fresh_capture_revokes_queued_menu(self):
        def grab_again():
            self.toggle()
            return self.img.copy()
        self.grab.frame=grab_again
        with patch.object(self.s.lobby,'_words',return_value=self.home):
            self.menu()
            self.menu()
        self.assertEqual(self.s.lobby._stage,'unknown')
        self.send.assert_not_called()

    def test_armed_win_and_retry_do_not_run_layout_on_a_live_hand(self):
        self.s.set_finish_after(True)
        self.s.verified_at=self.s.last_board_at=self.clock()
        self.prompt.return_value=('荣和',(514,370))
        with patch.object(Lobby,'confirmed',True),patch('lobby._layout') as layout:
            for dt in (.15,.7,.15,.1):
                self.assertTrue(self.s.fast_win(self.grab,self.img))
                self.tick(dt)
            layout.assert_not_called()
        self.assertEqual(self.send.call_count,2)
        self.assertEqual(self.s.retries,1)
        self.assertFalse(self.s.finished.is_set())

    def test_armed_abortive_draw_is_a_hand_action(self):
        self.s.set_finish_after(True)
        self.s.verified_at=self.clock()
        b=demo()
        b._buttons={'流局':(400,360),'跳过':(510,360)}
        with patch.object(Lobby,'confirmed',True),patch('autoplay.plan',return_value=('九种九牌 · 流局',(400,360),None)):
            self.s.table(self.grab,self.img,b,{})
            self.tick(.15)
            self.s.table(self.grab,self.img,b,{})
        self.send.assert_called_once_with(11,(400,360),(940,500))
        self.assertFalse(self.s.finished.is_set())

    def test_prime_does_not_send_acknowledge_or_bypass_settling(self):
        self.s.set_finish_after(True)
        self.s.verified_at=self.clock()
        self.s.settle_until=self.clock()+.8
        b=demo()
        b._buttons={}
        b._own_turn=True
        b._hand_points=[(20+30*i,400) for i in range(14)]
        report={'options':[dict(action='切牌',discard='2m',label='切2万')]}
        with patch.object(Lobby,'confirmed',True),patch.object(self.s,'receipt') as receipt:
            self.s.table(self.grab,self.img,b,report,prime=True)
            self.assertIsNone(self.s.pair)
            self.tick()
            self.s.table(self.grab,self.img,b,report,prime=True)
            self.assertIsNotNone(self.s.pair)
            self.tick(.15)
            self.s.table(self.grab,self.img,b,report,prime=True)
            receipt.assert_not_called()
            self.send.assert_not_called()
            self.tick(.15)
            self.s.table(self.grab,self.img,b,report)
        self.send.assert_called_once_with(11,b._hand_points[-1],(940,500))


class MatchMarkerTests(unittest.TestCase):
    def test_marginal_progress_requires_same_confident_digits(self):
        img=np.zeros((720,1280,3),np.uint8)
        l=Lobby()
        main=[('銀之間·四人東',.94),('終局',.93),('373/600 ',.9377)]+[('',.2)]*4
        for reread,expected in [(('373/600',.99),True),(('373/800',.999),False),(('373/600',.95),False)]:
            with patch('lobby._locate_gold',return_value=(1130,660)), \
                 patch.object(l,'_fixed_words',side_effect=[main,[reread]]):
                self.assertEqual(bool(l._finish_page(img)),expected)

    def test_real_saved_finals_without_prior_room_attestation(self):
        folder=ROOT/'live'/'verify'
        paths=[folder/(name+'.png') for name in ('standings_small','rank_progress','final_reward','final_rematch')]
        if not all(p.exists() for p in paths):self.skipTest('需要本机终局样本')
        l=Lobby()
        for i,p in enumerate(paths):
            img=cv2.imdecode(np.fromfile(p,np.uint8),1)
            self.assertEqual(l.finish_marker(img),'终局',p.name)
            self.assertFalse(l.confirmed)
            self.assertEqual(l._stage,'unknown')
            if i==1:
                normal=Lobby()
                normal._ocr=l._ocr
                self.assertIsNone(normal.observe(img)[1])
                self.assertEqual(normal.observe(img),('段位分 · 确认',(2276,1255)))
            if i==2:
                wrong=Lobby('四人南')
                wrong._ocr=l._ocr
                self.assertIsNone(wrong.finish_marker(img))


if __name__=='__main__':unittest.main(verbosity=2)
