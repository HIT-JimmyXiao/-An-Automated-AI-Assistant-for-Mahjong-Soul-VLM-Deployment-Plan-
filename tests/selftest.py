"""Offline regression tests. No game process or network is required."""
import unittest,sys
from pathlib import Path
sys.dont_write_bytecode=True
from engine import *
from reference import demo,info_text
from vision import Tracker,red_five,normalized
from reader import safe_analysis
from actions import reactions,own_kans,forbidden
from expectation import tail_weights,inventory,kan_mean,miss
from melds import partition,read_melds,reconcile_public
from itertools import permutations
from math import comb
import numpy as np

class Checks(unittest.TestCase):
    def test_tiles_and_honors(self):
        self.assertEqual(len(TILES),34)
        self.assertEqual(parse(compact(list(TILES))),list(TILES))
        self.assertEqual(parse('0m东南白发中'),['0m','1z','2z','5z','6z','7z'])
        self.assertEqual([dora(t) for t in ['9m','9p','9s','4z','7z','0s']],['1m','1p','1s','1z','5z','6s'])
        self.assertEqual(INDEX['0s'],INDEX['5s'])
        self.assertRaises(ValueError,parse,'8z')
    def test_open_shapes(self):
        self.assertTrue(valid_group(parse('879s')))
        self.assertFalse(valid_group(parse('123z')))
        self.assertFalse(valid_group(parse('129m')))
        self.assertTrue(valid_group(parse('0555p')))
        b=Board(hand=parse('234m345p55s67s'))
        b.melds[0]=parse_melds('777z')
        self.assertGreater(analyze(b)['best']['ron'],0)
    def test_impossible(self):
        b=demo();b.rivers[3].extend(parse('222m'))
        self.assertIn('超过四张',b.check())
        self.assertIsNone(analyze(b)['best'])
        b=demo();b.warnings=['识别不确定']
        self.assertIsNone(safe_analysis(b,'均衡')['best'])
        b=demo();b.hand.pop();b.hand.pop()
        self.assertTrue(b.check())
    def test_no_yaku(self):
        b=Board(hand=parse('123456m789p45s11z'))
        c=analyze(b)['best']
        self.assertEqual((c['shanten'],c['ukeire'],c['ron']),(0,8,0))
        b.riichi[0]=True
        self.assertEqual(analyze(b)['best']['ron'],8)
        b=Board(hand=parse('456m789p45s11z'))
        b.melds[0]=[parse('123m')];b.indicators=['4s']
        self.assertEqual(analyze(b)['best']['ukeire'],0)
    def test_furiten(self):
        b=Board(hand=parse('123456m789p45s33z'));b.rivers[0]=['3s']
        c=analyze(b)['best']
        self.assertTrue(c['furiten']);self.assertEqual(c['ron'],0)
        self.assertEqual(c['ukeire'],7)
        self.assertAlmostEqual(c['chance'],7/122)
    def test_fixed_riichi_probability(self):
        b=Board(hand=parse('123456m789p45s33z'));b.riichi[0]=True
        c=analyze(b,'自摸期望')['best']
        self.assertAlmostEqual(c['win2'],1-115*114/(123*122))
        self.assertAlmostEqual(analyze(b)['best']['win2'],1-comb(115,5)/comb(123,5))
        b.hand+=['4p'];r=analyze(b)
        self.assertEqual(len(r['options']),1)
        self.assertEqual(r['best']['discard'],'4p')
    def test_win(self):
        b=Board(hand=parse('123456m789p45s33z3s'))
        r=analyze(b);self.assertGreater(r.get('win',0),0);self.assertIsNone(r['best'])
    def test_chiitoi_kokushi(self):
        for seq,n in [('1133557799m22p4s',3),('19m19p19s1234567z',39)]:
            c=analyze(Board(hand=parse(seq)))['best']
            self.assertEqual((c['shanten'],c['ukeire']),(0,n))
    def test_claim(self):
        old=Board(hand=parse('123456m789p45s33z'),left=64,indicators=['7z'])
        old.rivers[0]=parse('2z8m')
        tr=Tracker();tr.update(old)
        b=Board(hand=old.hand,indicators=['7z'],left=62)
        b.rivers[0]=['2z'];b.melds[1]=[parse('789m')]
        tr.update(b)
        self.assertEqual(b.taken[0],['8m']);self.assertEqual(b.history[0][-1],('8m',True))
        self.assertEqual(b.stock()[INDEX['8m']]['left'],3)
        self.assertEqual(sum(z['left'] for z in b.stock()),136-13-1-1-3)
        b2=tr.update(Board(hand=old.hand,indicators=['7z'],left=69,seat=1))
        self.assertFalse(any(b2.taken))
    def test_sample(self):
        b=demo()
        for style in ('期望得点','自摸期望'):
            r=analyze(b,style);self.assertEqual(r['unseen'],89)
            self.assertAlmostEqual(sum(x['left'] for x in r['stock']),136-len(b.visible()))
            for c in r['options']:
                self.assertTrue(0<=c['win2']<=c['ready2']<=1.0000001)
                self.assertEqual(c['risk'],max(p['index'] for p in c['by_player']))
        ranked=analyze(b,'期望得点')['options'];c=ranked[0]
        self.assertEqual(c['discard'],'4p')
        self.assertGreater(c['ev'],ranked[1]['ev'])
        self.assertGreater(c['risk'],ranked[1]['risk'])
        self.assertEqual(ranked[1]['by_player'][0]['index'],0)
        self.assertEqual(c['ukeire'],4)
        self.assertTrue(all(a['ev']>=z['ev']-1e-8 for a,z in zip(ranked,ranked[1:])))
    def test_local_reference(self):
        b=demo();r=analyze(b)
        msg=info_text(b,r,'均衡','实时','12:00')
        for t in ['自家','上家','下家','对家','6筒','3/89','5 秒']:self.assertIn(t,msg)
    def test_red_five_and_frame(self):
        a=np.full((144,100,3),230,dtype=np.uint8)
        a[28:84,20:80]=(10,22,185)
        self.assertEqual(red_five('5m',a),'0m')
        self.assertEqual(red_five('6m',a),'6m')
        out,gap=normalized(np.zeros((1080,1920,3),np.uint8));self.assertEqual(out.shape,(1369,2560,3))
        self.assertGreater(gap,0)
    def test_multiple_candidates(self):
        b=Board(hand=parse('23407m66p234577s'),rivers=[[],[],[],['3s']],incoming=3,left=39)
        before=b.public();options=analyze(b)['options']
        self.assertCountEqual([c['action'] for c in options],['跳过','吃','吃'])
        for op,c,g,_ in reactions(b):
            self.assertEqual(c.stock(),[dict(x,hand=y['hand'],river=y['river'],meld=y['meld']) for x,y in zip(b.stock(),c.stock())])
            self.assertEqual(inventory(c),inventory(b))
        self.assertEqual(before,b.public())
        b.incoming=1;b.rivers[1]=b.rivers[3];b.rivers[3]=[]
        self.assertFalse(any(op=='吃' for op,*_ in reactions(b)))
    def test_pon_and_kuikae(self):
        b=Board(hand=parse('2235m334556p567s'),rivers=[[],[],[],['2m']],incoming=3)
        r=analyze(b,'期望得点')
        self.assertEqual(r['best']['action'],'碰')
        self.assertEqual(r['best']['discard'],'5p')
        self.assertEqual(set(forbidden(parse('456p'),'4p')),{INDEX['4p'],INDEX['7p']})
        self.assertEqual(set(forbidden(parse('456p'),'5p')),{INDEX['5p']})
        self.assertEqual(set(forbidden(parse('456p'),'6p')),{INDEX['6p'],INDEX['3p']})
        b.left=0;self.assertFalse(list(reactions(b)))
        b.left=8;b.riichi[0]=True;self.assertFalse(list(reactions(b)))
    def test_meld_recovery(self):
        g,bad=partition(parse('777z8888p333p'))
        self.assertEqual([len(x) for x in g],[3,4,3]);self.assertFalse(bad)
        b=Board(hand=parse('234m67p'),indicators=['1p','8m'])
        read_melds(b,[parse('777z8888p333p'),parse('22z'),[],[]])
        self.assertTrue(b.notes);self.assertEqual(b.missing,0)
        self.assertIsNotNone(safe_analysis(b,'期望得点')['best'])
        tr=Tracker();tr.update(b)
        tmp=Board(hand=parse('234m67p'),indicators=['1p','8m'])
        read_melds(tmp,[parse('777z888p3p'),[],[],[]])
        self.assertTrue(analyze(tmp)['partial'])
        self.assertIsNone(analyze(tmp)['best']['ev'])
        tr.update(tmp);self.assertFalse(tmp.check())
        self.assertEqual([len(x) for x in tmp.melds[0]],[3,4,3])
    def test_offer_to_meld(self):
        b=Board(hand=parse('234m3367p'),rivers=[[],['3p'],[],[]],indicators=['1p','8m'],left=34,incoming=1)
        b.melds[0]=parse_melds('777z 8888p')
        tr=Tracker();tr.update(b)
        c=Board(hand=parse('234m67p'),indicators=['1p','8m'],left=34)
        c.melds[0]=parse_melds('777z 8888p');c.missing=1
        tr.update(c)
        self.assertEqual(c.missing,0);self.assertEqual(c.taken[1],['3p'])
        self.assertEqual(c.events[-1]['op'],'碰')
        self.assertEqual(inventory(c),inventory(b))
        self.assertIsNotNone(analyze(c)['best'])
    def test_all_kan_actions(self):
        b=Board(hand=parse('234m678s555z12p77s'),incoming=1);b.rivers[1]=['5z']
        r=analyze(b);self.assertIn('大明杠',[x['action'] for x in r['options']])
        for branch in r['branches']:
            if branch['action']=='碰':self.assertNotIn('5z',[q['discard'] for q in branch['choices']])
        b=Board(hand=parse('1111m234789s1255p'))
        op,c,g,_=next(own_kans(b));self.assertEqual(op,'暗杠')
        self.assertFalse(c.open_hand());self.assertEqual(len(c.ankans[0]),1);self.assertFalse(c.check())
        self.assertEqual(inventory(b),inventory(c))
        b=Board(hand=parse('234789s1255p7z'));b.melds[0]=parse_melds('777z')
        op,c,g,_=next(own_kans(b));self.assertEqual(op,'加杠')
        self.assertEqual(len(c.melds[0]),1);self.assertEqual(len(c.melds[0][0]),4)
        tr=Tracker();tr.update(b);tr.update(c);self.assertEqual(c.events[0]['op'],'加杠')
        b.left=0;self.assertFalse(list(own_kans(b)))
    def test_ron_and_sticks(self):
        b=Board(hand=parse('123456m789p45s33z'),rivers=[[],['3s'],[],[]],incoming=1)
        opts=analyze(b)['options']
        ron=next(c for c in opts if c['action']=='荣和')
        self.assertEqual(ron['ron2'],1.0)
        b.honba=2;b.sticks=1
        win=next(c for c in analyze(b)['options'] if c['action']=='荣和')
        self.assertEqual(win['ev']-ron['ev'],1600)
        b.rivers[0]=['6s']
        self.assertNotIn('荣和',[c['action'] for c in analyze(b)['options']])
    def test_conditioned_two_draw_kernel(self):
        # Independent physical-copy enumeration. A={0,1}, B={0,2,3}.
        for k,j in [(0,2),(1,2),(2,1),(2,3)]:
            n=7;A={0,1};B={0,2,3};total=0;hits=[0]*6
            for order in permutations(range(n),k+j+1):
                if A.intersection(order[:k]):continue
                total+=1
                r=next((t for t in order[k:k+j] if t in B),None)
                if r is not None:
                    if r in (0,2):hits[0 if r==0 else 1]+=1
                else:
                    t=order[-1]
                    if t in (0,2,1,4):hits[2+(0,2,1,4).index(t)]+=1
            for real,w in zip(hits,tail_weights(n,2,3,2,k,j)):
                self.assertAlmostEqual(real/total,w,places=12)
    def test_score_sum_and_late_wall(self):
        b=demo()
        for c in analyze(b)['options']:self.assertAlmostEqual(c['ev'],c['ev_tsumo']+c['ev_ron'])
        b.left=0
        self.assertTrue(all(q['ev']==0 and q['win2']==0 for q in analyze(b)['options']))
    def test_shape_guard(self):
        b=demo();b.rivers[1].extend(['9m']*4)
        self.assertTrue(b.check());reconcile_public(b)
        self.assertFalse(b.check());self.assertTrue(b.notes)
    def test_rinshan(self):
        b=Board(hand=parse('456m789p45s11z'));b.melds[0]=parse_melds('2222m')
        self.assertEqual(score_win(b,b.hand,'3s',True),0)
        self.assertGreater(score_win(b,b.hand,'3s',True,False,True),0)
    def test_indicator_expectation(self):
        b=Board(hand=parse('456m789p45s11z'));b.melds[0]=parse_melds('2222m')
        pool=inventory(b);tile='3s'
        expected=0
        for ind,n in pool.items():
            c=replace(b,indicators=[ind])
            expected+=(n-int(ind==tile))*score_win(c,b.hand,tile,True,False,True)
        expected/=sum(pool.values())-1
        base=score_win(b,b.hand,tile,True,False,True)
        self.assertGreater(expected,base)
        self.assertAlmostEqual(expected,kan_mean(b,tuple(counts(b.hand)),set(),tile,True,base,pool))
    def test_no_fifth_copy(self):
        b=Board(hand=parse('234m345p55s67s'));b.melds[0]=parse_melds('777z')
        self.assertEqual(score_win(b,b.hand+['7z'],'7z',True),0)
        self.assertIsNotNone(analyze(b)['best'])
    def test_same_suit_division(self):
        for s in ('123456m567p234s33z','123456789m222p55z','112233m445566p77s','111222333m123p77z'):
            a=counts(parse(s))
            self.assertEqual(SuitDivider().divide_hand(a),HandDivider().divide_hand(a))
if __name__=='__main__':unittest.main(verbosity=2)
