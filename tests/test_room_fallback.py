"""Replay a denied Silver match without sending any real input."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
import numpy as np
import funds_notice
from autoplay import Session
from lobby import Lobby, _Word
from room_fallback import BACK, EXIT, CANCEL

class FundsRoute(TestCase):
    def setUp(self):
        self.img=np.zeros((720,1280,3),np.uint8)
        self.grab=SimpleNamespace(hwnd=10,rect=(0,0,1280,720),frame=self.img.copy)
        self.now=12.
        self.s=Session('四人南',Mock())
        self.source=self.s.lobby
        self.notice=(funds_notice.FUNDS,(640,460))
        self.clock=self.mock('autoplay.monotonic',side_effect=lambda:self.now)
        self.mock('autoplay.client_id',return_value=(10,12,45.))
        self.send=self.mock('autoplay.send_local',return_value=True)
        self.mock('recovery.modal_shape',return_value=False)
        self.mock('table_targets.prompt_fallback',return_value=('',None))
        self.detect=self.mock('funds_notice.detect',return_value=self.notice)
        self.back=self.mock('funds_notice.back_from_silver',return_value=None)
        self.rematch=self.mock('lobby.Lobby._rematch',return_value=None)
        self.gold=self.mock('room_fallback._locate_gold',return_value=None)
        self.words=self.mock('lobby.Lobby._words',return_value=[])

    def mock(self,name,**kwargs):
        m=patch(name,**kwargs)
        self.addCleanup(m.stop)
        return m.start()

    def arm(self):
        self.s.room_switch.sent(self.source,'确认匹配 · 银之间四人南',self.now)

    def check(self,seconds=.45):
        self.now+=seconds
        return self.s.recover(self.grab,self.img)

    def switch(self):
        self.arm()
        self.assertTrue(self.check())
        self.send.assert_not_called()
        self.assertTrue(self.check())
        self.assertEqual(self.s.lobby.expected,'铜之间四人南')
        self.assertFalse(self.s.lobby.confirmed)
        self.detect.return_value=None
        self.now+=2

    def test_no_cross_room_switch_on_unrelated_expired_or_stopped_session(self):
        self.assertFalse(self.check())
        self.arm()
        self.assertFalse(self.check(61.))
        self.arm()
        self.s.set_finish_after(True)
        self.assertFalse(self.check())
        self.s.stop()
        self.assertTrue(self.check())
        self.detect.assert_not_called()
        self.send.assert_not_called()

    def test_new_dialog_or_finish_toggle_cancels_dispatch(self):
        self.arm()
        self.detect.side_effect=[self.notice,self.notice,None]
        self.check()
        self.check()
        self.assertFalse(self.s.room_switch.switched)
        self.detect.side_effect=None
        self.check()
        def stop():
            self.s.set_finish_after(True)
            return self.img.copy()
        self.grab.frame=stop
        self.check()
        self.send.assert_not_called()
        self.assertEqual(self.s.lobby.expected,'银之间四人南')

    def test_toast_switches_without_click_then_back_and_choose_bronze(self):
        self.detect.return_value=(funds_notice.FUNDS,None)
        self.switch()
        self.send.assert_not_called()
        self.back.return_value=(860,171)
        self.check()
        self.check()
        self.assertEqual(self.s.menu_step,BACK)
        self.back.return_value=None
        for column in (['段位场','铜之间','银之间','金之间'],['铜之间','四人东','四人南','三人东']):
            self.words.return_value=[_Word(n,1.,930,145+i*125,True) for i,n in enumerate(column)]
            for _ in range(2):
                self.now+=2.
                self.s.menu(self.grab,self.img)
        self.assertEqual([c.args[1] for c in self.send.call_args_list],[(860,171),(930,270),(930,395)])
        self.assertEqual(self.s.menu_step,'铜之间 · 四人南')
        self.assertIsNone(self.s.room_switch.source)
        self.assertTrue(self.s.room_switch.switched)

    def test_dismissal_rechecked_even_if_common_modal_and_back_from_results(self):
        with patch('recovery.modal_shape',return_value=True):
            self.switch()
        self.send.assert_called_once_with(10,(640,460),(1280,720))
        self.gold.return_value=(1120,655)
        words=[_Word(n,1.,960,655,True) for n in ('银之间四人南','终局','再来一场')]
        with patch.object(self.source,'_finish_page',return_value=words):
            self.check()
            self.check()
        self.assertEqual(self.s.menu_step,EXIT)
        self.assertEqual(self.send.call_args.args[1],(1120,655))

    def test_rematch_must_identify_cancel_button(self):
        self.switch()
        self.rematch.return_value=_Word('确认',1.,525,500,True)
        self.check()
        self.assertEqual(self.send.call_count,1)
        self.img[489:567,696:805]=(140,83,50)
        self.check()
        self.check()
        self.assertEqual(self.s.menu_step,CANCEL)
        self.assertEqual(self.send.call_args.args[1],(757,530))

    def test_manual_bronze_never_arms_silver_failure(self):
        self.s.room_switch.sent(Lobby(room='铜之间'),'选择铜之间',self.now)
        self.assertIsNone(self.s.room_switch.source)
