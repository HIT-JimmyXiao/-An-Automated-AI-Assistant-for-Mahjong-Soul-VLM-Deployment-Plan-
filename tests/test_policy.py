"""Regression tests for policy, GPU and dispatch. Never target the game client."""
import sys, unittest, os, ctypes as C
from pathlib import Path
from unittest.mock import patch

import numpy as np
from engine import Board, parse, parse_melds, analyze, waits, INDEX
from autoplay import plan, Session
from reference import demo
import gpu_tree


class PolicyTests(unittest.TestCase):
    def test_opening_vs_threat(self):
        from expectation import risk_weight
        b=Board(left=67)
        for left in range(70,37,-1):
            b.left=left
            self.assertEqual(risk_weight(b,[]),.01)
        weights=[risk_weight(Board(left=left),[]) for left in range(38,13,-1)]
        self.assertTrue(all(a<z for a,z in zip(weights,weights[1:])))
        self.assertEqual(weights[12],.28)
        self.assertLess(weights[1]-weights[0],weights[12]-weights[11])
        self.assertLess(weights[-1]-weights[-2],weights[12]-weights[11])
        for left in (14,8,0):
            b.left=left
            self.assertEqual(risk_weight(b,[]),.55)
        b.left=55
        self.assertEqual(risk_weight(b,[dict(why='疑染万',deal_in=.06)]),.01)
        b.riichi[1]=True
        self.assertEqual(risk_weight(b,[]),.72)

    def test_risk_visual_riichi_and_genbutsu(self):
        from expectation import risk_weight
        from engine import danger
        b=Board(left=56)
        b._visual=True
        b.riichi[1]=True
        def weight(t):
            return risk_weight(b,danger(INDEX[t],b,[v['left'] for v in b.stock()]))
        self.assertEqual(weight('5m'),.01)
        b.rivers[1]=parse('6p8s3z')
        self.assertEqual(weight('5m'),.01)
        b.sticks=1
        self.assertEqual(weight('5m'),.72)
        self.assertEqual(weight('6p'),.01)
        b.melds[1]=parse_melds('123m')
        self.assertEqual(weight('5m'),.01)

    def test_risk_weak_and_strong_flush_evidence(self):
        from expectation import risk_weight
        from engine import danger
        b=Board(left=38)
        b.melds[1]=parse_melds('123m')
        b.rivers[1]=parse('1234p6789s')
        def risk(t):
            return danger(INDEX[t],b,[v['left'] for v in b.stock()])
        self.assertIn('疑染',risk('5m')[0]['why'])
        self.assertEqual(risk_weight(b,risk('5m')),.01)
        b.melds[1]=parse_melds('123m 456m')
        self.assertEqual(risk_weight(b,risk('5m')),.72)
        self.assertEqual(risk_weight(b,risk('5p')),.01)
        b.rivers[1]=parse('17z')
        self.assertGreater(risk('5m')[0]['deal_in'],.03)
        self.assertEqual(risk_weight(b,risk('5m')),.01)
        b.left=14
        self.assertEqual(risk_weight(b,risk('5m')),.55)

    def test_risk_unknown_wall_counts_called_discards(self):
        from expectation import risk_weight
        b=Board(left=-1)
        b.rivers[2]=parse('12345678p')
        self.assertEqual(risk_weight(b,[]),.01)
        b.taken[2]=parse('456m')
        self.assertEqual(risk_weight(b,[]),.28)

    def test_finite_and_two_draw_modes(self):
        b=Board(hand=parse('123m456p789s99m134z'),left=65)
        old=analyze(b,'期望得点')
        report=analyze(b)
        self.assertTrue(all('utility' not in c for c in old['options']))
        ranked=report['options']
        # Equal to eight decimals is a tie in expectation.sortkey. The
        # two-draw tie breakers must not depend on the last float bit.
        scores=[round(c['utility'],8) for c in ranked]
        self.assertEqual(scores,sorted(scores,reverse=True))
        rows={c['discard']:c for c in ranked}
        self.assertGreater(rows['3z']['utility'],rows['1z']['utility'])
        self.assertGreater(rows['4z']['utility'],rows['1z']['utility'])
        for c in ranked:
            self.assertAlmostEqual(c['ev'],c['ev_tsumo']+c['ev_ron'])
            self.assertAlmostEqual(c['utility'],c['attack']-c['deal_loss']*c['risk_weight']-c['deposit']+c['draw_bonus'])
            self.assertTrue(0<=c['projected_win']<=1)

    def test_offer_value(self):
        b=Board(hand=parse('2334m12345s66p11z'),left=50,incoming=3)
        b.rivers[3]=['1m']
        self.assertEqual(analyze(b)['best']['action'],'跳过')
        b.rivers[3]=['1z']
        r=analyze(b)
        self.assertEqual(r['best']['action'],'碰')
        branch=next(x for x in r['branches'] if x['action']=='碰')
        self.assertEqual(r['best']['utility'],max(c['utility'] for c in branch['choices']))
        self.assertGreater(r['best']['projected_value'],1000)

    def test_after_pon_first_draw_uses_the_better_live_shape(self):
        b=Board(hand=parse('35m1366p15689s'),seat=2,kyoku=1,left=65,
                indicators=['1z'],rivers=[['3z'],['1p'],['3z'],['1p']])
        b.melds[0]=parse_melds('111z')
        choices={}
        def capture(board,states,stock):
            for _,c in states:
                choices[c['discard']]=c['_first_masks'][INDEX['3s']]
            return {'device':'CPU'}
        with patch('gpu_tree.simulate',side_effect=capture):
            r=analyze(b)
        self.assertEqual(choices['9s'],1<<INDEX['8s'])
        self.assertEqual(choices['8s'],1<<INDEX['9s'])
        for c in r['options']:
            self.assertNotIn('_first_masks',c)
            if c['discard'] in ('8s','9s'):
                self.assertEqual((c['shanten'],c['ukeire']),(2,16))

    def test_riichi_cost_and_gates(self):
        b=Board(hand=parse('123456m789p45s33z4p'),left=52,seat=1)
        options=analyze(b)['options']
        c=next(c for c in options if c['action']=='立直')
        self.assertEqual(c['discard'],'4p')
        self.assertAlmostEqual(c['deposit'],1000*(1-c['projected_win']))
        for left,score in [(3,25000),(50,900)]:
            b.left=left;b.scores=[score,25000,25000,25000]
            self.assertFalse(any(c['action']=='立直' for c in analyze(b)['options']))
        b.scores=[];b.riichi[0]=True
        c=analyze(b)['best']
        self.assertEqual(c['discard'],b.hand[-1])
        self.assertEqual(c['deposit'],0.)

    def test_decline_and_furiten(self):
        b=Board(hand=parse('22334456m234s88p'),rivers=[[],[],[],['1m']],incoming=3)
        self.assertEqual(analyze(b)['best']['action'],'荣和')
        b.rivers[0]=['1m']
        self.assertFalse(any(c['action']=='荣和' for c in analyze(b)['options']))

    def test_partial(self):
        b=Board(hand=parse('123456m6789s'),missing=1)
        c=analyze(b)['best']
        self.assertIsNone(c['ev'])
        self.assertNotIn('utility',c)

    @unittest.skipUnless(os.getenv('RIICHI_CUDA_TEST'), 'Set RIICHI_CUDA_TEST=1 for hardware tests')
    def test_gpu_reference(self):
        rng=np.random.default_rng(911)
        roots=[];expected=[]
        for size in [13,10,7,4,1]:
            for _ in range(4000):
                h=np.bincount(rng.choice(np.arange(136)//4,size=size,replace=False),minlength=34)
                roots.append(list(h)+[0]);expected.append(waits(tuple(map(int,h)))[0])
        tree=gpu_tree._gpu or gpu_tree.Tree()
        result=tree.run(np.array(roots,np.uint8),np.zeros((1,1),np.uint8),np.zeros(34,np.uint8))
        np.testing.assert_array_equal(result[:,0,0].astype(int)-1,expected)
        r=analyze(Board(hand=parse('2345p345s246m1345z'),left=65))
        self.assertEqual(r['search']['trials'],gpu_tree.TRIALS)
        self.assertTrue(all(sum(c['gpu_hist'])==gpu_tree.TRIALS for c in r['options'] if 'gpu_hist' in c))
        for c in r['options']:
            if 'gpu_hist' in c:
                self.assertFalse(any(c['gpu_hist'][1:c['shanten']]))


class DispatchTests(unittest.TestCase):
    def setUp(self):
        b=self.b=demo()
        b._buttons={};b._own_turn=True
        b._hand_points=[(20+30*i,400) for i in range(14)]
        self.r={'options':[dict(action='切牌',discard='2m',label='切2万')]}
        self.img=np.zeros((500,940,3),np.uint8)

    def test_must_be_our_turn(self):
        self.assertEqual(plan(self.b,self.r)[1],self.b._hand_points[-1])
        self.b._own_turn=False
        self.assertIsNone(plan(self.b,self.r)[1])
        self.b._own_turn=True
        self.b._hand_points=[]
        self.assertIsNone(plan(self.b,self.r)[1])

    def test_skip_waits_for_release_and_two_fresh_frames(self):
        session=Session('四人东')
        session.skip_visible=True
        self.assertFalse(session.settling(True,10))
        session.pair=('stale',(5,30),9.7)
        self.assertTrue(session.settling(False,11.2))
        self.assertIsNone(session.pair)
        self.assertTrue(session.settling(False,11.95))
        self.assertFalse(session.settling(False,12.05))

    def test_pass_to_discard_timing(self):
        from types import SimpleNamespace
        session=Session('四人东')
        session.verified_at=10.
        image=self.img
        grab=SimpleNamespace(hwnd=11,rect=(0,0,940,500),frame=lambda:image.copy())
        b=self.b
        b._prompt=True
        b._buttons={'跳过':(550,370),'杠':(400,370)}
        with patch('autoplay.client_id',return_value=(11,42,3)), \
             patch('table_targets._prompt_points',side_effect=lambda _: b._buttons), \
             patch('autoplay.send_local',return_value=True) as send, \
             patch('autoplay.monotonic') as clock, \
             patch.object(type(session.lobby),'confirmed',True):
            def frame(t):
                clock.return_value=t
                session.table(grab,image,b,self.r)
            for t in (10.,10.25,10.52,10.72):
                frame(t)
            self.assertEqual(send.call_count,1)
            self.assertEqual(send.call_args.args[1],(550,370))
            self.assertEqual(session.confirmations,0)
            b._prompt=False
            b._buttons={}
            # Even 1.49 s after the tap it is too soon to click a tile.
            for t in (10.95,11.32,11.74):
                frame(t)
            self.assertEqual(session.confirmations,1)
            self.assertIsNone(session.pair)
            frame(11.76)
            self.assertEqual(send.call_count,1)
            # Changing the draw invalidates the first post-delay observation.
            b.hand[0]='7p'
            frame(12.)
            self.assertEqual(send.call_count,1)
            frame(12.26)
            self.assertEqual(send.call_count,2)
            self.assertEqual(send.call_args.args[1],b._hand_points[-1])

    def test_next_offer_same_skip_point_gets_fresh_retry_budget(self):
        from types import SimpleNamespace
        session=Session('四人东')
        img=self.img
        grab=SimpleNamespace(hwnd=11,rect=(0,0,940,500),frame=lambda:img.copy())
        with patch('autoplay.client_id',return_value=(11,42,3)), \
             patch('autoplay.send_local',return_value=True) as send, \
             patch('autoplay.monotonic') as clock, \
             patch('table_targets.prompt_fallback',return_value=('跳过',(550,370))), \
             patch.object(type(session.lobby),'confirmed',True):
            for t in (10.,10.3,10.6,11.5,11.8,12.8):
                clock.return_value=t
                session.fallback(grab,img)
            self.assertEqual(send.call_count,2)
            self.assertTrue(session.settling(False,13.))
            for t in (13.2,13.9,14.2):
                clock.return_value=t
                session.fallback(grab,img)
            self.assertEqual(send.call_count,3)
            self.assertEqual(session.retries,0)

    def test_chi_pon_and_pass(self):
        b=Board(hand=parse('2334m12345s66p11z'),left=50,incoming=3,kyoku=2,indicators=['2p'])
        b.rivers[3]=['1z']
        b._hand_points=self.b._hand_points[:-1];b._own_turn=False
        b._buttons={'跳过':(550,370),'碰':(400,370)}
        self.assertEqual(plan(b,analyze(b))[1],(400,370))
        b.rivers[3]=['1m']
        b._buttons={'跳过':(550,370),'吃':(400,370)}
        self.assertEqual(plan(b,analyze(b))[1],(550,370))

    def test_kyuushu_offer_or_continue(self):
        b=Board(hand=parse('1349m39p189s24564z'),left=67,seat=2,kyoku=2,
                indicators=['6p'],prompts=['流局'])
        b._own_turn=b._prompt=True
        b._hand_points=self.b._hand_points
        b._buttons={'流局':(420,370),'跳过':(550,370)}
        r=analyze(b)
        self.assertEqual(r['opening_choice'],'流局')
        self.assertEqual(plan(b,r)[:2],('九种九牌 · 流局',(420,370)))
        b.hand=parse('19m19p19s1234566z4p')
        r=analyze(b)
        self.assertEqual(r['opening_choice'],'跳过')
        self.assertEqual(plan(b,r)[:2],('跳过流局',(550,370)))
        b.hand=parse('1349m39p189s24564z')
        b.rivers[0]=['8m']
        self.assertNotIn('opening_choice',analyze(b))

    def test_riichi_and_win(self):
        self.b._buttons={'立直':(320,320),'跳过':(420,320)}
        self.r['options'].insert(0,dict(action='立直',label='立直',discard='4p'))
        self.assertEqual(plan(self.b,self.r),('立直',(320,320),'4p'))
        self.r['win']=1000
        self.assertIsNone(plan(self.b,self.r)[1])
        self.b._buttons={'自摸':(320,320),'跳过':(420,320)}
        self.assertEqual(plan(self.b,self.r)[:2],('自摸',(320,320)))

    def test_two_frames_stop_and_no_repeat(self):
        session=Session('四人东')
        img=self.img
        class Fake:
            hwnd=11
            rect=(0,0,940,500)
            def frame(self):return img.copy()
        grab=Fake()
        with patch('autoplay.client_id',return_value=(11,42,3)), patch('autoplay.send_local',return_value=True) as post, patch.object(session.lobby,'_title',return_value=('银之间四人东',.99)):
            session.table(grab,img,self.b,self.r)
            self.assertFalse(post.called)
            for _ in range(3):session.table(grab,img,self.b,self.r)
            self.assertEqual(post.call_count,1)
            session.stop()
            session.last_at=0
            session.table(grab,img,self.b,self.r)
            self.assertEqual(post.call_count,1)

    def test_host_must_be_bound(self):
        session=Session('四人东')
        with patch('autoplay.client_id',return_value=None),patch('autoplay.send_local') as send:
            session.table(None,self.img,self.b,self.r)
            self.assertFalse(send.called)

    def test_transient_animation_does_not_launch_lobby_ocr(self):
        s=Session('四人东')
        s.last_board_at=10.
        with patch.object(s,'bind',return_value=True),patch.object(s,'fallback',return_value=False), \
             patch.object(type(s.lobby),'confirmed',True),patch('autoplay.monotonic') as clock, \
             patch.object(s.lobby,'observe',return_value=('等待',None)) as observe:
            clock.return_value=10.4
            s.menu(None,self.img)
            self.assertFalse(observe.called)
            clock.return_value=12.
            s.menu(None,self.img)
            observe.assert_called_once()

    def test_receipt_needs_a_change(self):
        session=Session('四人东')
        b=self.b
        session.awaiting=('切2万',0,tuple(b.hand),tuple(b.rivers[0]),(),None,None)
        session.receipt(b)
        self.assertEqual(session.confirmations,0)
        b.hand.pop()
        session.receipt(b)
        self.assertEqual(session.confirmations,1)


if __name__=='__main__':unittest.main(verbosity=2)
