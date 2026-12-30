"""Terminal pages must stay actionable until the visual step actually changes."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

import lobby
from autoplay import Session
from test_rewards import reward_frame


class FinishRetries(TestCase):
    def setUp(self):
        self.frame=np.zeros((1369,2560,3),np.uint8)
        self.session=Session('四人东',room='铜之间')
        self.room=self.session.lobby
        self.grab=SimpleNamespace(hwnd=11,rect=(0,0,2560,1369),
                                  frame=lambda:self.frame.copy())
        self.title='銅之間·四人東'
        self.replay='再來一場'
        self.progress='710/1000'
        self.wide=[('710/1000',.997),('710/1000',.98)]
        self.clock=self.stub('autoplay.monotonic',return_value=10.)
        self.stub('lobby.monotonic',side_effect=lambda:self.clock.return_value)
        self.stub('autoplay.client_id',return_value=(11,22,3))
        self.post=self.stub('autoplay.send_local',return_value=True)
        self.stub('table_targets.prompt_fallback',return_value=('',None))
        self.stub('lobby.Lobby._engine',return_value=Mock(return_value=([], None)))
        self.stub('lobby.Lobby._fixed_words',side_effect=self.text)
        self.stub('lobby._locate_gold',side_effect=self.gold)

    def stub(self,name,**kwargs):
        p=patch(name,**kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def gold(self,img,x,y,code):
        if x==1053:return (x,y) if img[0,0,0]==2 else None
        return (x,y) if img[0,0,0]!=2 else None

    def text(self,img,boxes):
        if len(boxes)==2:return self.wide
        if len(boxes)==3:return [(t,.99) for t in (self.title,'終局','獲得')]
        if len(boxes)==5:
            return [(t,.99) for t in (self.replay,'要再進行一場','段位場·'+self.title,
                                      '的匹配對局嗎？','取消')]
        title='銀之間·四人東' if img[0,0,0]==3 else self.title
        return ([(title,.98),('終局',.97),(self.progress,.99)] +
                [('',.10)]*4+[(self.replay,.98)]*2)[:len(boxes)]

    def show(self,page):
        self.frame.fill(0)
        if page=='replay':
            self.frame[1215:1295,1780:2048]=(180,90,55)
        elif page=='question':
            self.frame[0,0,0]=2
        elif page=='reward':
            self.frame=reward_frame()

    def pair(self,at):
        for t in (at,at+.8):
            self.clock.return_value=t
            self.session.menu(self.grab,self.frame)

    def test_missed_click_at_each_stage_then_queue(self):
        for i,(stage,label,point) in enumerate([
                ('progress',lobby.POINTS_ACTION,(2276,1255)),
                ('reward',lobby.REWARD_ACTION,(1280,879)),
                ('replay','铜之间四人东 · 再来一场',(1914,1255)),
                ('question','确认匹配 · 铜之间四人东',(1053,1007))]):
            with self.subTest(stage=stage):
                self.show(stage)
                base=10.+40*i
                self.pair(base)
                self.assertEqual(self.post.call_count,3*i+1)
                self.assertEqual(self.session.last,('菜单',label))
                self.pair(base+1.7)
                self.assertEqual(self.post.call_count,3*i+1)
                self.pair(base+7)
                self.assertEqual(self.post.call_count,3*i+2)
                self.pair(base+29)
                self.assertEqual(self.post.call_count,3*i+3)
                self.post.assert_called_with(11,point,(2560,1369))
        self.assertFalse(self.room.confirmed)

    def test_new_replay_text_and_matching_question(self):
        self.replay='再來一局'
        self.show('replay')
        self.pair(10.)
        self.post.assert_called_once_with(11,(1914,1255),(2560,1369))
        self.show('question')
        self.pair(12.)
        self.assertEqual(self.post.call_count,2)
        self.post.assert_called_with(11,(1053,1007),(2560,1369))

    def test_replay_cannot_degrade_into_a_plain_confirm(self):
        self.show('replay')
        self.replay='购买道具'
        self.assertFalse(self.room._finish_page(self.frame))
        self.pair(10.)
        self.post.assert_not_called()

    def test_retry_denied_on_wrong_room_or_stop(self):
        self.show('replay')
        self.pair(10.)
        self.pair(18.)
        self.assertEqual(self.post.call_count,2)
        self.title='銀之間·四人東'
        self.pair(40.)
        self.title='銅之間·四人東'
        self.session.set_finish_after(True)
        self.pair(45.)
        self.assertTrue(self.session.finished.is_set())
        self.assertEqual(self.post.call_count,2)

    def test_progress_rechecks_even_when_button_has_not_moved(self):
        self.show('progress')
        changed=self.frame.copy()
        changed[0,0,0]=3
        self.grab.frame=lambda:changed
        self.pair(10.)
        self.post.assert_not_called()

    def test_clipped_progress_must_be_read_twice_with_cyan_digits(self):
        self.progress='710/10'
        self.assertFalse(self.room._finish_page(self.frame))
        self.frame[650:690:4,2080:2300]=(217,184,82)
        self.assertIn('段位分',[word.text for word in self.room._finish_page(self.frame)])
        for conflict in [('710/1100',.99),('710/1000',.9),('确认',.99)]:
            self.wide[-1]=conflict
            self.assertFalse(self.room._finish_page(self.frame))

    def test_transitional_ocr_validates_missing_bronze_glyph(self):
        self.progress=""
        engine=self.room._engine()
        engine.return_value=([np.float32([[49,89],[147,89],[147,105],[49,105]])],None)
        engine.text_rec.return_value=([('之間四人東',.95)],None)
        self.room._stage='table'
        self.room._verified=self.clock.return_value
        with patch.object(self.room,'_title',side_effect=[('',0.),('铜之间四人东',.97)]):
            self.assertIsNone(self.room.observe(self.frame)[1])
            self.assertTrue(self.room.confirmed)
        with patch.object(self.room,'_title',return_value=('银之间四人东',.97)):
            self.assertIsNone(self.room.observe(self.frame)[1])
            self.assertFalse(self.room.confirmed)
        self.post.assert_not_called()
