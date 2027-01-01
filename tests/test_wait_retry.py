"""Wait preview obscuring late discards during an ordinary, two-press cut."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from autoplay import Session
from engine import Board, parse, title
from melds import Tracker
from table_targets import attach, verify_discard, _wait_panel


def canvas():
    img = np.zeros((1369,2560,3),np.uint8)
    img[632:645,1230:1330] = (80,172,223)
    img[843:1082,1060:1508] = (52,29,22)
    img[843:854,1085:1480] = img[1077:1082,1085:1480] = (120,184,228)
    for x in (1155,1306):
        img[880:1016,x:x+98] = 221
    return img


def frame(src, target, *, lifted=False):
    # Both tenpai shapes wait on 6m/9m and include a previously discarded 9m.
    hand = '6678m789p3455999s' if target=='5s' else '6678m789p345999s6p'
    count = 13 if target=='5s' else 14
    rivers = [parse('1234z9m123p1267s25s')[:count],
              parse('12345m678p1234z'),parse('1234567p12345s'),parse('12345m678s567z')]
    left = 69-sum(map(len,rivers))
    if lifted:
        rivers[0] = rivers[0][:12]
    b = Board(hand=parse(hand),left=left,kyoku=4,indicators=['4m'],rivers=rivers)
    b._visual = True
    b._prompt = False
    b._raw_buttons = {}
    i = max(j for j,t in enumerate(b.hand) if t==target)
    boxes = [('hand',(345+120*j+(38 if j==13 else 0),
                      1176-(60 if lifted and i==j else 0),118,182),t,.99)
             for j,t in enumerate(b.hand)]
    boxes += [(0,(1038-6*(j//6)+80*(j%6),690+80*(j//6),78,82),t,.99)
              for j,t in enumerate(b.rivers[0])]
    attach(src,src,0,b,boxes)
    assert b._own_turn and len(b._hand_points)==14
    return b,i


def key(b, target):
    return (b.round,b.kyoku,b.seat,b.honba,b.left,tuple(b.hand),-1,
            tuple(map(tuple,b.rivers)),tuple(b.riichi),(),'切'+title(target))


class WaitRetry(unittest.TestCase):
    def test_faded_center_requires_two_reads_matching_call(self):
        import vision
        img=canvas()
        old=Board(kyoku=4,left=15,seat=1,banned=[3])
        for first,second,expected in [(15,15,15),(15,14,-1),(16,16,-1)]:
            with self.subTest(first=first,second=second):
                digits=iter([first,second])
                def read(a,b,**kw):
                    b.left,b.kyoku,b.seat=next(digits),4,1
                b=Board(kyoku=0,left=-1,seat=1)
                b.warnings.append('场风待校对')
                with patch.object(vision,'read_center',side_effect=read):
                    vision._recheck_call_center(img,b,old)
                self.assertEqual(b.left,expected)
                self.assertEqual(bool(b.warnings),expected==-1)

    def test_compact_river_recheck_cannot_override_strong_or_split_evidence(self):
        from vision import _recheck_opponent_faces
        img=canvas()
        old=Board()
        old.rivers[3]=['7s']
        old._retry_slot=7
        boxes=[(3,(1,0),(850,370,90,41),1,False)]
        for p,votes,result in [(.36,[('7s',.51),('7s',.56)],'7s'),
                               (.36,[('7s',.51),('9s',.56)],'9s'),
                               (.95,[('7s',.90),('7s',.90)],'9s')]:
            out=[('9s',p)]
            _recheck_opponent_faces(img,boxes,out,old,Mock(return_value=votes))
            self.assertEqual(out[0][0],result)

    def test_post_chi_two_waits_preserve_only_the_raised_duplicate(self):
        from vision import _retry_call_wait
        from engine import INDEX
        img=canvas()
        img[1077:1082,1085:1241]=img[1077:1082,1321:1480]=(52,29,22)
        for width in (1280,1640,2560):
            self.assertIsNotNone(_wait_panel(cv2.resize(img,(width,round(width*1369/2560)))))
        hand=parse('1134m4566s')
        old=Board(hand=hand,kyoku=4,seat=1,left=15,indicators=['9p'],
                  banned=[INDEX['7m'],INDEX['4m']])
        old.rivers=[parse(x) for x in ('1s26z38p8s6z9m2s1s5z8m21z','7m627s3p8s6p67m47p654m',
                                      '36z7m41z3p325z2m72s9s','4z98m6p9m4s7s2z78s4s9m1p')]
        old.melds[0]=[parse('777z'),parse('567m')]
        old._visual=True
        old._prompt=False
        old._raw_buttons={}
        old._loose=[[],[],[],[]]
        def boxes(b,slot):
            return [('hand',(346+120*i,1176-60*(i==slot),116,182),t,.99)
                    for i,t in enumerate(hand)]+[
                    (0,(1038-6*(j//6)+80*(j%6),690+80*(j//6),78,82),t,.99)
                    for j,t in enumerate(b.rivers[0])]
        attach(img,img,0,old,boxes(old,-1))
        current=deepcopy(old)
        current.rivers[0]=current.rivers[0][:12]
        current.banned=[]
        def retry(b,slot=7):
            return _retry_call_wait(img,img,0,b,old,boxes(b,slot))
        self.assertFalse(retry(deepcopy(current)))
        old._retry_slot=7
        session=Session('四人东',Mock())
        session.last=key(old,'6s')
        session.post_call=deepcopy(old)
        session.call_until=float('inf')
        session._discard_board=old
        self.assertIs(session.call_context(),session.post_call)
        session.awaiting=('切6索',)
        self.assertIs(session.call_context(),old)
        session.stop()
        self.assertIsNone(session.call_context())
        for slot in (-1,3,6):self.assertFalse(retry(deepcopy(current),slot))
        changed=deepcopy(current)
        changed.left-=1
        self.assertFalse(retry(changed))
        self.assertTrue(retry(current))
        self.assertEqual(current.rivers,old.rivers)
        self.assertEqual(len(current._river_slots),12)
        current.banned=old.banned
        model=Mock()
        model.read.return_value=current
        for index in (6,7):
            self.assertEqual(verify_discard(img,key(old,'6s'),current._hand_points[index],
                                          model,old,post_call=old),index==7)

    def test_full_rail_pair_at_scaled_sizes_only(self):
        a = canvas()
        for w in (1280,1640,2560):
            self.assertIsNotNone(_wait_panel(cv2.resize(a,(w,round(w*1369/2560)))))
        for y in (843,855,880,1069,1077):
            bad = a.copy()
            bad[y:y+(136 if y==880 else 11)] = 0
            self.assertIsNone(_wait_panel(bad))

    def test_refuse_unexplained_missing_or_changed_tiles(self):
        img = canvas()
        for change in ('panel','no_intent','no_lift','other_lift','side','visible','extra',
                       'other_turn','new_prompt','new_hand','no_tenpai','wrong_wall','outside'):
            with self.subTest(change=change):
                before,i = frame(img,'9p')
                now,_ = frame(img,'9p',lifted=True)
                view = img
                if change=='panel':view=np.zeros_like(img)
                if change=='no_lift':now._hand_points[i]=before._hand_points[i]
                if change=='other_lift':now._hand_points[0]=(404,1207)
                if change=='side':now.rivers[1].reverse()
                if change=='visible':
                    now.rivers[0][0]='6z'
                    now._river_slots=((1077,731,'6z'),)+now._river_slots[1:]
                if change=='extra':now.rivers[0].append('6z')
                if change=='other_turn':now._own_turn=False
                if change=='new_prompt':now._raw_buttons={'自摸':(1347,1050)}
                if change=='new_hand':now.hand[0]='8s'
                if change=='no_tenpai':before.hand[3]=now.hand[3]='6z'
                if change=='wrong_wall':before.left=now.left=before.left-1
                if change=='outside':
                    before._river_slots=before._river_slots[:-1]+((1580,891,'5s'),)
                model=Mock()
                model.read.return_value=now
                self.assertFalse(verify_discard(view,key(before,'9p'),now._hand_points[i],
                                               model,None if change=='no_intent' else before))

    def test_repeated_tenpai_cut_and_confirmed_river(self):
        for target in ('5s','9p'):
            with self.subTest(target=target):
                self.play(target)

    def play(self, target):
        img=canvas()
        before,i=frame(img,target)
        lifted,_=frame(img,target,lifted=True)
        tracker=Tracker()
        clock=10.
        session=Session('四人东',Mock())
        session.verified_at=clock
        grab=SimpleNamespace(hwnd=19,rect=(0,0,2560,1369),frame=lambda:img)
        model=Mock()
        model.read.return_value=lifted
        option=dict(action='切牌',discard=target,label='切'+title(target))
        report=dict(options=[option])
        def step(b):
            nonlocal clock
            clock+=.45
            session.table(grab,img,tracker.update(deepcopy(b)),report,model)
        with patch('autoplay.client_id',return_value=(19,20,3)), \
             patch('autoplay.monotonic',side_effect=lambda:clock), \
             patch.object(type(session.lobby),'confirmed',True), \
             patch('autoplay.send_local',return_value=True) as post:
            session.skip_visible=True
            for _ in range(4):step(before)
            self.assertEqual(post.call_count,1)
            report['options'].insert(0,dict(action='切牌',discard='8m',label='切8万'))
            # New independent capture at dispatch can veto both tracked reads.
            model.read.return_value=deepcopy(lifted)
            model.read.return_value._own_turn=False
            step(lifted)
            step(lifted)
            self.assertEqual(post.call_count,1)
            model.read.return_value=lifted
            for _ in range(9):step(lifted)
            taps=post.call_args_list
            self.assertGreaterEqual(len(taps),4)
            self.assertEqual(taps[0].args[1],before._hand_points[i])
            self.assertEqual(taps[1].args[1],lifted._hand_points[i])
            for tap in taps:
                self.assertLessEqual(abs(tap.args[1][0]-before._hand_points[i][0]),10)
            self.assertEqual(session.confirmations,0)
            self.assertEqual(session.log.sent.call_args.args[0].rivers,before.rivers)
            self.assertFalse(session.log.sent.call_args.args[0].notes)
            after=deepcopy(before)
            after._own_turn=False
            after.hand.pop(i)
            after.rivers[0].append(target)
            step(after)
            session.log.observed.assert_not_called()
            step(after)
            step(after)
            session.log.observed.assert_called_once()
            self.assertEqual(session.log.observed.call_args.args[1].rivers[0][-1],target)
            self.assertEqual(post.call_count,len(taps))


if __name__ == '__main__':
    unittest.main()
