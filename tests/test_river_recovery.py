"""Post-kan river reconciliation and safe ordinary-discard retries."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

from autoplay import Session
from engine import Board, parse
from melds import Tracker, own_river_size


def draw(*, extra=False, kan=True):
    b=Board(hand=parse('234m56p15s777z9s'), seat=2, kyoku=2, left=64,
            indicators=['3p'], rivers=[parse('15z' if extra else '1z'),['2z'],['3z'],['4z']])
    b.melds[0]=[parse('8888p' if kan else '888p')]
    if not kan:
        b.hand[-1]='8p'
        b.left=65
    b._visual=b._own_turn=True
    b._buttons=b._raw_buttons={}
    b._prompt=False
    b._hand_points=[(130+65*i,450) for i in range(len(b.hand))]
    assert not b.check()
    return b


class RiverRepair(TestCase):
    def test_pon_upgrade_consumes_one_tile_without_a_discard(self):
        t=Tracker()
        t.update(draw(kan=False))
        b=t.update(draw(extra=True))
        self.assertEqual(b.events[0]['op'],'加杠')
        self.assertEqual(own_river_size(b),1)
        self.assertTrue(b._river_recheck)
        self.assertEqual(b.rivers[0],['1z'])
        self.assertEqual(b.history[0],[('1z',False)])
        self.assertFalse(t.update(draw())._river_recheck)

    def test_checked_tail_repair_preserves_earlier_calls(self):
        t=Tracker()
        t.update(draw(extra=True))
        t.prev.taken[0]=['6z']
        t.prev.history[0].insert(0,('6z',True))
        first=t.update(draw())
        self.assertTrue(first._river_recheck)
        self.assertEqual(first.rivers[0],['1z','5z'])
        b=t.update(draw())
        self.assertFalse(b._river_recheck)
        self.assertEqual(b.rivers[0],['1z'])
        self.assertEqual(b.history[0],[('6z',True),('1z',False)])
        self.assertEqual(b.taken[0],['6z'])
        self.assertEqual(t.update(draw()).rivers[0],['1z'])

    def test_fluctuating_or_invalid_reads_do_not_erase_a_discard(self):
        for case in ('wall','turn','obscured','incomplete','other','manual','new_hand'):
            with self.subTest(case=case):
                t=Tracker()
                old=draw(extra=True)
                if case=='wall':
                    old.left=63
                t.update(old)
                b=draw()
                if case=='wall':b.left=63
                if case=='turn':b._own_turn=False
                if case=='obscured':b._hand_points=[]
                if case=='incomplete':b._loose=[[],['5m'],[],[]]
                if case=='other':b.rivers[1]=[]
                if case=='manual':b._visual=False
                if case=='new_hand':
                    t.update(b)
                    b.hand[-1]='8s'
                for i in range(2):
                    found=t.update(deepcopy(b))
                    self.assertEqual(found.rivers[0],['1z','5z'])

    def test_one_bad_frame_does_not_persist(self):
        t=Tracker()
        t.update(draw(extra=True))
        t.update(draw())
        t.update(draw(extra=True))
        self.assertEqual(t.update(draw()).rivers[0],['1z','5z'])
        self.assertEqual(t.update(draw()).rivers[0],['1z'])

    def test_real_call_removing_a_discard_is_not_a_correction(self):
        t=Tracker()
        t.update(draw(extra=True))
        now=draw()
        now._own_turn=False
        now.melds[1]=[parse('555z')]
        found=t.update(now)
        self.assertEqual(found.taken[0],['5z'])
        self.assertEqual(found.history[0][-1],('5z',True))
        self.assertFalse(found._river_recheck)


class DiscardRetry(TestCase):
    def setUp(self):
        self.clock=10.
        self.session=Session('四人东',Mock())
        self.session.verified_at=self.clock
        self.tracker=Tracker()
        self.img=np.zeros((500,940,3),np.uint8)
        self.grab=SimpleNamespace(hwnd=19,rect=(0,0,940,500),frame=lambda:self.img)
        self.model=Mock()
        self.model.read.side_effect=lambda *args,**kwargs:deepcopy(self.fresh)
        self.fresh=draw()
        self.choices=[dict(action='切牌',discard=t,label='切'+t[0]+'索') for t in ('1s','9s')]
        for p in (patch('autoplay.client_id',return_value=(19,20,3)),
                  patch('autoplay.monotonic',side_effect=lambda:self.clock),
                  patch.object(type(self.session.lobby),'confirmed',True),
                  patch('table_targets.prompt_fallback',return_value=('',None)),
                  patch('autoplay.send_local',return_value=True)):
            mock=p.start()
            self.addCleanup(p.stop)
        self.post=mock
        # The old client sent once with a phantom white dragon at the tail.
        self.step(draw(extra=True))
        self.step(draw(extra=True))
        self.assertEqual(self.post.call_count,1)
        self.choices.reverse()

    def step(self,b):
        self.clock+=.55
        self.session.table(self.grab,self.img,self.tracker.update(b),
                           dict(options=self.choices),self.model)

    def test_multiple_retries_keep_same_slot_then_stop(self):
        self.step(draw())
        self.assertEqual(self.post.call_count,1)
        for _ in range(12):self.step(draw())
        self.assertGreaterEqual(self.post.call_count,5)
        self.assertEqual(self.session.confirmations,0)
        self.assertGreaterEqual(self.session.retries,4)
        self.assertEqual(self.session.last[7][0],('1z',))
        for args,_ in self.post.call_args_list:
            self.assertLessEqual(abs(args[1][0]-455),4)
        count=self.post.call_count
        after=draw()
        after._own_turn=False
        after.hand.remove('1s')
        after.rivers[0].append('1s')
        for _ in range(3):self.step(deepcopy(after))
        self.assertEqual(self.session.confirmations,1)
        self.assertEqual(self.post.call_count,count)
        self.session.log.observed.assert_called_once()

    def test_dispatch_rechecks_fresh_river_turn_and_hand(self):
        for change in ('river','turn','wall','tile','prompt'):
            with self.subTest(change=change):
                self.fresh=draw()
                if change=='river':self.fresh.rivers[0].append('1s')
                if change=='turn':self.fresh._own_turn=False
                if change=='wall':self.fresh.left-=1
                if change=='tile':self.fresh.hand[5]='2s'
                if change=='prompt':self.fresh._prompt=True
                for _ in range(4):self.step(draw())
                self.assertEqual(self.post.call_count,1)
        self.assertTrue(self.model.read.called)
        self.fresh=draw()
        for _ in range(3):self.step(draw())
        self.assertGreater(self.post.call_count,1)
