"""An old hover, opponent red-five flicker, and a post-chi blocked pair."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from autoplay import Session, plan
from engine import Board, parse, INDEX
from table_targets import attach, verify_discard
from test_wait_retry import canvas, frame, key
import test_kuikae_vision as fixture
from vision import Model



class HoverTests(TestCase):
    def test_three_wait_open_hand_and_old_draw_returning(self):
        img=canvas()
        img[843:1082,980:1580]=(52,29,22)
        img[843:854,1005:1555]=img[1077:1082,1005:1555]=(120,184,228)
        for x in (1075,1227,1379):
            img[880:1016,x:x+98]=221
        b=Board(hand=parse('05m406676p'),left=17,kyoku=2,seat=1,indicators=['4m'])
        b.melds[0]=[parse('888s'),parse('222m')]
        b.rivers=[parse('19m123789p112s123z'),parse('1346789m129p45s'),
                  parse('1234567z347m123s'),parse('3456789m234p123s')]
        self.assertFalse(b.check())
        self.assertEqual(sum(map(len,b.rivers)),52)
        b._prompt=False
        b._raw_buttons={}
        b._visual=True
        def read(raised,covered):
            now=deepcopy(b)
            if covered:now.rivers[0]=now.rivers[0][:12]
            details=[('hand',(346+120*j+(38 if j==7 else 0),1176-60*(j==raised),116,182),t,.99)
                     for j,t in enumerate(b.hand)]
            details.extend((0,(1038-6*(j//6)+80*(j%6),690+80*(j//6),78,82),t,.99)
                           for j,t in enumerate(now.rivers[0]))
            attach(img,img,0,now,details)
            return now
        model=Mock()
        before=read(7,False)
        current=read(6,True)
        model.read.return_value=current
        self.assertTrue(verify_discard(img,key(before,'7p'),current._hand_points[6],model,before))
        model.read.return_value=read(7,True)
        self.assertFalse(verify_discard(img,key(before,'7p'),before._hand_points[6],model,before))

    def test_leftmost_including_already_selected(self):
        img=canvas()
        before,_=frame(img,'9p')
        current,_=frame(img,'9p',lifted=True)
        for b in (before,current):
            b.hand=parse('1m234m345p678p23s55z')
            b._hand_points=[(x,1267) for x,y in b._hand_points]
        model=Mock()
        model.read.return_value=current
        current._hand_points[0]=(404,1206)
        for prior in (0,5,13):
            before._hand_points=[(x,1206 if i==prior else 1267)
                                 for i,(x,y) in enumerate(before._hand_points)]
            self.assertTrue(verify_discard(img,key(before,'1m'),(404,1206),model,before))
        current._hand_points[1]=(524,1206)
        self.assertFalse(verify_discard(img,key(before,'1m'),(404,1206),model,before))


class DispatchTests(TestCase):
    def setUp(self):
        self.session=Session('四人东',Mock())
        self.clock=10.
        self.session.verified_at=self.clock
        self.img=canvas()
        self.grab=SimpleNamespace(hwnd=19,rect=(0,0,2560,1369),offset=(87,4),frame=lambda:self.img)
        self.model=Mock()
        for p in (patch('autoplay.client_id',return_value=(19,20,3)),
                  patch('autoplay.monotonic',side_effect=lambda:self.clock),
                  patch.object(type(self.session.lobby),'confirmed',True),
                  patch('table_targets.prompt_fallback',return_value=('',None)),
                  patch('autoplay.send_local',return_value=True)):
            self.post=p.start()
            self.addCleanup(p.stop)

    def steps(self,b,*options):
        for _ in range(2):
            self.clock+=.48
            self.session.table(self.grab,self.img,deepcopy(b),dict(options=options),self.model)

    def test_red_five_flicker_preserves_original_leftmost_and_fresh_recheck(self):
        b,_=frame(self.img,'5s')
        b.hand[0]='8s'
        b.rivers[2][-1]='5p'
        left=dict(label='切8索',discard='8s',action='切牌')
        other=dict(label='切7筒',discard='7p',action='切牌')
        self.steps(b,left,other)
        self.assertEqual(self.post.call_count,1)
        self.assertEqual(self.session.log.sent.call_args.kwargs['slot'],0)
        b._hand_points[0]=(404,1206)
        b.rivers[2][-1]='0p'
        self.model.read.return_value=deepcopy(b)
        self.model.read.return_value._own_turn=False
        self.steps(b,other,left)
        self.assertEqual(self.post.call_count,1)
        self.model.read.return_value=b
        self.steps(b,other,left)
        self.assertEqual(self.post.call_count,2)
        self.assertEqual(self.session.retries,1)
        self.assertEqual(self.post.call_args.args[1],(491,1210))

    def test_own_river_highlight_cannot_switch_target_back_and_forth(self):
        b=Board(hand=parse('6m12557s2344566z5p'),left=64,kyoku=4,seat=0,
                indicators=['9m'],rivers=[['0p'],['3z'],['1s','9m'],['1z']])
        b.melds[2]=[parse('222z')]
        b._own_turn=True
        b._raw_buttons=b._buttons={}
        b._prompt=False
        b._hand_points=[(404+120*i,1267) for i in range(13)]+[(2005,1267)]
        five=dict(label='切5筒',action='切牌',discard='5p')
        south=dict(label='切南',action='切牌',discard='2z')
        self.steps(b,five,south)
        b._hand_points[13]=(2005,1207)
        for i in range(6):
            self.clock+=.5
            b.rivers[0]=['5p' if i%2==0 else '0p']
            self.model.read.return_value=deepcopy(b)
            self.steps(b,*([south,five] if i%2==0 else [five,south]))
        self.assertEqual(self.post.call_count,7)
        self.assertEqual(self.session.retries,6)
        for click in self.post.call_args_list:
            self.assertLessEqual(abs(click.args[1][0]-(2005+87)),10)
        b.hand.pop()
        b._own_turn=False
        b.rivers[0]=['5p','5p']
        self.clock+=.5
        self.session.receipt(b)
        b.rivers[0]=['0p','0p']
        self.session.receipt(b)
        self.session.log.observed.assert_not_called()
        b.rivers[0]=['0p','5p']
        self.session.receipt(b)
        self.session.log.observed.assert_not_called()
        b.rivers[0]=['5p','5p']
        self.session.receipt(b)
        self.session.log.observed.assert_called_once_with('切5筒',b)

    def test_after_kan_skip_confirm_only_a_verified_raised_west(self):
        b=Board(hand=parse('12557779s34466z7s'),left=29,kyoku=4,seat=0,indicators=['9m'])
        b._own_turn=True
        b._raw_buttons=b._buttons={}
        b._prompt=False
        b._hand_points=[(404+120*i,1267) for i in range(13)]+[(2005,1267)]
        cut=dict(label='切西',action='切牌',discard='3z')
        self.session.skip_visible=True
        self.steps(b,cut)
        self.assertFalse(self.post.called)
        self.steps(b,cut)
        self.assertEqual(self.post.call_count,1)
        b._hand_points[8]=(1364,1207)
        self.model.read.return_value=deepcopy(b)
        self.model.read.return_value._own_turn=False
        self.clock+=.41
        self.session.table(self.grab,self.img,b,dict(options=[cut]),self.model)
        self.assertEqual(self.post.call_count,1)
        self.model.read.assert_called_once()
        self.model.read.return_value=b
        self.clock+=.31
        self.session.table(self.grab,self.img,b,dict(options=[cut]),self.model)
        self.assertEqual(self.post.call_count,2)
        self.assertEqual(self.post.call_args.args[1],(1364+87,1207+4))
        self.assertEqual(self.model.read.call_count,2)

    def test_first_clean_river_late_still_needs_two_frames(self):
        b,_=frame(self.img,'5s')
        label='立直切5索'
        self.session.awaiting=(label,9.,tuple(b.hand),tuple(b.rivers[0]),(),None,None)
        b.hand.remove('5s')
        self.session.receipt(b)
        self.clock+=5.15
        b.rivers[0].append('5s')
        self.session.receipt(b)
        self.session.log.observed.assert_not_called()
        self.clock+=.3
        self.session.receipt(b)
        self.session.log.observed.assert_called_once_with(label,b)

    def test_chi_through_dim_detection_and_rechecked_white_discard(self):
        b=Board(hand=parse('24m688p5667s5z'),left=42,kyoku=4,seat=3,
                indicators=['4m'],incoming=3,prompts=['碰','吃'])
        b.melds[0]=[parse('555m')]
        b.rivers[3]=['6s']
        b._own_turn=False
        b._raw_buttons=b._buttons={'吃':(980,1050),'跳过':(1715,1050),'碰':(1347,1050)}
        b._prompt=True
        b._hand_points=[(404+120*i,1267) for i in range(10)]
        call=dict(label='吃567索 → 切白',action='吃',discard='5z')
        self.steps(b,call)
        self.assertEqual(self.post.call_count,1)
        c=self.session.call_context()
        self.assertEqual(c.banned,[INDEX['6s']])
        self.img=fixture.scene(c)
        model=Model.__new__(Model)
        model.predict=lambda patches:fixture.KuikaeVision.classify(None,patches)
        self.model=model
        def center(a,b):
            b.left,b.kyoku,b.seat=42,4,3
        with patch('vision.read_center',side_effect=center):
            bad=dict(label='切6索',action='切牌',discard='6s')
            good=dict(label='切白',action='切牌',discard='5z')
            for raised in (-1,7):
                self.img=fixture.scene(c,raised=raised)
                now=model.read(self.img,web=True,post_call=c)
                self.assertIsNone(plan(now,dict(options=[bad]))[1])
                self.steps(now,bad,good)
        self.assertEqual(self.post.call_count,3)
        self.assertEqual([p.args[1][0] for p in self.post.call_args_list],[1067,1331,1331])
        self.assertEqual(self.session.log.sent.call_args.kwargs['slot'],7)
        self.clock+=32.
        self.assertIsNone(self.session.call_context())
