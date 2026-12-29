"""Offline tests for paired rollout policies and temporary GPU fallback."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

import numpy as np

import gpu_tree as gt
from engine import Board, counts, parse, parse_melds, waits


def candidate(b, discard=None):
    hand=b.hand.copy()
    if discard:hand.remove(discard)
    return dict(discard=discard, action='切牌' if discard else '待摸',
                shanten=waits(tuple(counts(hand)))[0], ev=0., rinshan=False)


class Routes(unittest.TestCase):
    def setUp(self):
        self.board=Board(hand=parse('1345689m67p1345z'),left=53)
        self.states=[(self.board,candidate(self.board))]
        self.device=Mock(name='fake CUDA')
        self.device.name='GPU'
        self.device.buffers={}
        self.device.driver.cuCtxSetCurrent.return_value=0
        self.device.run.side_effect=self.run_paths
        self.delta=20.
        self.flush_win=.3
        self.cost=0.
        self.free=gt.RESERVE+256*gt.MIB
        for p in (patch.multiple(gt,_gpu=self.device,_enabled=True,_failure=''),
                  patch.object(gt,'free_bytes',side_effect=lambda drv:self.free)):
            p.start()
            self.addCleanup(p.stop)

    def run_paths(self,roots,walls,weight,first,*,state,samples,**kwargs):
        n=len(roots)
        result=np.zeros((n,len(walls),2),np.uint8)
        pays=np.zeros((n,samples,8),np.float32)
        # Large common wall variation must cancel in the paired difference.
        common=np.resize([1000.,4000.],samples)
        for i in range(n):
            focus=bool(state[i,52])
            result[i,:,0]=waits(tuple(map(int,roots[i,:34])))[0]+1
            result[i,:,1]=5 if focus else 4
            pays[i,:,0]=self.flush_win if focus else .2
            pays[i,:,1]=common+np.resize(self.delta,samples) if focus else common
            pays[i,:,2]=self.cost if focus else 0.
            pays[i,:,3]=1.
            pays[i,:,7]=(pays[i,:,1]-pays[i,:,2])**2
        return result,pays

    def simulate(self):
        return gt.simulate(self.board,self.states,[s['left'] for s in self.board.stock()])

    def test_eligibility_includes_fixed_tiles(self):
        def focus(hand, melds='', sh=3):
            return gt._flush_focus(counts(parse(hand)),parse_melds(melds),sh)
        self.assertEqual(focus('1345689m67p1345z'),1)
        self.assertEqual(focus('134568p1234567z'),0)
        self.assertEqual(focus('1346p78s1345z','789p'),2)
        self.assertEqual(focus('134s78p1345z','9999s'),3)
        self.assertEqual(focus('1345678p345z','777z'),2)
        self.assertEqual(focus('1345678p345z','777m'),0)
        self.assertEqual(focus('1345678p456m345z',sh=2),0)
        self.assertEqual(focus('1345678p456m345z',sh=3),2)
        self.assertEqual(focus('1345678p4567m34z',sh=5),0)

    def test_fourth_meld_cannot_overlap_timing(self):
        b=Board(hand=['5s'],left=41)
        b.melds[0]=parse_melds('123m 555p 789s 111z')
        with self.assertRaises(ValueError):
            gt._context(b,candidate(b),[s['left'] for s in b.stock()],3,b.left)

    def test_choose_once_for_the_entire_policy(self):
        # Equal wins and losses do not earn the mean of per-sample maxima.
        cases=[([200.,-200.],0.,False),([210.,-190.],0.,True),
               ([205.,-195.],0.,False),(gt.FLUSH_MIN_GAIN,0.,False),
               (30.,40.,False),(30.,22.,True)]
        for self.delta,self.cost,choose in cases:
            with self.subTest(delta=self.delta,cost=self.cost):
                report=self.simulate()
                self.assertEqual((report['branches'],report['policies'],report['flush_policies']),(1,2,1))
                self.assertEqual((report['trials'],report['samples']),(8192,2048))
                c=self.states[0][1]
                t=c['terminal']
                self.assertEqual(t['route'],'染手' if choose else '常规')
                d=np.resize(self.delta,report['samples'])-self.cost
                self.assertAlmostEqual(t['paired_delta'],d.mean())
                self.assertAlmostEqual(t['paired_se'],d.std(ddof=1)/len(d)**.5)
                self.assertAlmostEqual(t['ev']-t['cost'],2500+(d.mean() if choose else 0))
                self.assertEqual(c['gpu_hist'][5 if choose else 4],report['trials'])
                self.assertAlmostEqual(t['prob'],.3 if choose else .2)

    def test_flush_requires_compensation_for_lost_wins(self):
        self.flush_win=.15
        for self.delta,route in [(70.,'常规'),(110.,'染手')]:
            self.simulate()
            t=self.states[0][1]['terminal']
            self.assertEqual(t['route'],route)
            self.assertAlmostEqual(t['paired_win_delta'],-.05)
            self.assertAlmostEqual(t['paired_win_cost'],90.,places=4)

    def test_budget_counts_policies_not_candidates(self):
        self.board.hand+=['9s']
        self.states=[(self.board,candidate(self.board,t)) for t in self.board.hand]
        for _,c in self.states:c['_first_masks']=[17]*34
        report=self.simulate()
        self.assertEqual((report['branches'],report['policies'],report['flush_policies']),(14,21,7))
        self.assertEqual((report['trials'],report['samples']),gt.budget(self.free,21))
        args,kw=self.device.run.call_args
        self.assertTrue(np.all(args[3][:14]==17))
        self.assertTrue(np.all(kw['state'][:14,52]==0))
        self.assertTrue(np.all(kw['state'][14:,52]==1))
        np.testing.assert_array_equal(args[0][7:14],args[0][14:])
        for _,c in self.states:
            self.assertEqual('paired_delta' in c['terminal'],not c['discard'].endswith('m'))
        self.assertEqual(gt.budget(gt.RESERVE+64*gt.MIB,21),(16384,65536//21))
        self.assertEqual(gt.budget(gt.RESERVE+31*gt.MIB,21),(0,0))

    def test_low_memory_recovers_without_stale_results(self):
        c=self.states[0][1]
        self.assertEqual(self.simulate()['device'],'GPU')
        self.free=gt.RESERVE
        self.assertEqual(self.simulate()['device'],'CPU')
        self.assertFalse(set(c)&{'gpu_hist','terminal','gpu_depth','gpu_ready'})
        self.device.run.assert_called_once()
        self.free+=256*gt.MIB
        self.device.run.side_effect=lambda *a,**k:gt._check_memory(2)
        self.assertEqual(self.simulate()['device'],'CPU')
        self.assertEqual(gt._failure,'')
        self.device.run.side_effect=self.run_paths
        self.assertEqual(self.simulate()['device'],'GPU')
        self.assertEqual(c['terminal']['route'],'染手')

    def test_low_memory_before_first_context(self):
        with patch.object(gt,'_gpu',None),patch('vram.free_vram',return_value=gt.RESERVE):
            self.assertEqual(self.simulate()['device'],'CPU')
            self.assertIsNone(gt._gpu)
            self.assertEqual(gt._failure,'')
            with patch.object(gt,'Tree',return_value=self.device):
                self.assertEqual(self.simulate()['device'],'GPU')


@unittest.skipUnless(os.environ.get('RIICHI_CUDA_TEST')=='1','Enable offline CUDA tests')
class HardwareRoutes(unittest.TestCase):
    def test_real_same_wall_decision(self):
        for code in ('1345689m67p1345z','1478899s34p1167z'):
            b=Board(hand=parse(code),left=53)
            c=candidate(b)
            report=gt.simulate(b,[(b,c)],[s['left'] for s in b.stock()])
            self.assertEqual(report.get('policies'),2,report)
            self.assertEqual(sum(c['gpu_hist']),report['trials'])
            t=c['terminal']
            self.assertEqual(t['route']=='染手',
                             t['paired_delta']>max(gt.FLUSH_MIN_GAIN,2*t['paired_se'])+t['paired_win_cost'])
            self.assertLessEqual(t['live'],t['ready'])


if __name__=='__main__':
    unittest.main()
