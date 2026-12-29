"""Offline GPU regression for first-tenpai reconstruction and valuation.

Set RIICHI_CUDA_TEST=1 to run. The CPU oracle uses xiangting for each
discard, the real hand calculator for each physical wait and a backwards
recursion for the competing hazards. No simulated future draw is an oracle.
"""
import ctypes as C
import os
from pathlib import Path
import random
import sys
import unittest

import numpy as np

from paths import SRC, nvrtc_pair
from engine import Board, INDEX, TILES, compact, counts, parse, parse_melds, waits
from gpu_tree import PTR, SIZE, Tree, _context, _survival_vector, check
from offense import _scored, _survival
from rival_model import release_table
from test_payout import examples, random_boards


def board(hand, melds='', river='', *, left=48, indicators='', **kwargs):
    b = Board(hand=parse(hand), indicators=parse(indicators), left=left, **kwargs)
    b.rivers[0] = parse(river)
    b.melds[0] = parse_melds(melds.replace('!', ''))
    b.ankans[0] = [parse(x[1:])[0] for x in melds.split() if x.startswith('!')]
    assert not b.check(), (b.check(), hand)
    return b


def cpu_finish(b, draws, drops, pre, release):
    """Optimal gross, net and event probabilities after reaching tenpai."""
    out = np.zeros(8)
    elapsed = pre + 4*(len(draws)-1) + 1
    if elapsed >= b.left:
        return out
    stock = [row['left'] for row in b.stock()]
    river = {INDEX[x] for x in b.rivers[0] + b.taken[0] + drops}
    hand = b.hand + draws
    for t in drops:
        hand.remove(t)
    for t in draws:
        stock[INDEX[t]] -= 1
    assert min(stock) >= 0
    reds = {INDEX[t] for t in ('0m', '0p', '0s') if t not in b.visible() + draws}
    survival = _survival(b, b.left)
    prior = np.prod(survival[:elapsed])
    pool = sum(stock)
    best = 0.
    declare = (not b.open_hand() and (not b.scores or b.scores[0] >= 1000)
               and b.left - elapsed >= 4)
    for t in sorted({INDEX[x] for x in hand}):
        kept = hand.copy()
        kept.remove(TILES[t] if TILES[t] in kept else '0'+TILES[t][1])
        sh, shape = waits(tuple(counts(kept)))
        if sh != 0:
            continue
        for reach in ([False, True] if declare else [False]):
            # Per slot, accumulate P(win), gross, P(mixed), P(pure), P(ron).
            rate = np.zeros((4, 5))
            for i, n, ts, rs in _scored(b, kept, shape, stock, reds, river | {t}, reach, True):
                suits = {x[1] for x in kept + sum(b.melds[0], []) + [TILES[i]]}
                flush = len(suits - {'z'}) == 1
                for player, pts in enumerate((ts, rs, rs, rs)):
                    if not pts:
                        continue
                    w = n / pool * (release[player-1, i].item() if player else 1.)
                    rate[player] += np.array([1, pts, flush and 'z' in suits,
                                               flush and 'z' not in suits, player != 0]) * w
            totals = np.zeros(5)
            for k in reversed(range(elapsed, b.left)):
                r = rate[(k-pre) % 4]
                totals = r + totals * (1-r[0]) * survival[k]
            p, ev, mixed, pure, ron = totals
            cost = 1000*(1-p) if reach else 0.
            if ev - cost + 600*p > best:
                best = ev - cost + 600*p
                out[:] = [prior*p, prior*ev, prior*cost, 1., prior*mixed,
                          prior*pure, prior*ron, (prior*(ev-cost))**2]
    return out


def probe_masks(tree, rows):
    """Wrap the actual device helper and expose its 34-bit result for tests."""
    src = b'\n'.join((SRC / name).read_bytes()
                     for name in ('rollout.cu', 'payout.cuh', 'finish.cuh')) + b'''
extern "C" __global__ void probe(const Block *s,const Block *z,const B *hands,U *out,int size){
    int i=blockIdx.x*blockDim.x+threadIdx.x;
    if(i>=size)return;
    const B *h=hands+34*i;
    int code[4]={0},n=0;
    for(int k=0;k<34;k++){code[k/9]+=pow5[k%9]*h[k]; n+=h[k];}
    out[i]=completed_faces(s,z,code,h,n==13);
}
'''
    rtc = C.WinDLL(str(nvrtc_pair()[0]))
    prog = PTR()
    check(rtc.nvrtcCreateProgram(C.byref(prog), src, b'probe.cu', 0, None, None))
    try:
        opts = (C.c_char_p*2)(b'--gpu-architecture=compute_75', b'--std=c++14')
        n = SIZE()
        if rtc.nvrtcCompileProgram(prog, len(opts), opts):
            check(rtc.nvrtcGetProgramLogSize(prog, C.byref(n)))
            log = C.create_string_buffer(n.value)
            check(rtc.nvrtcGetProgramLog(prog, log))
            raise RuntimeError(log.value.decode(errors='replace'))
        check(rtc.nvrtcGetPTXSize(prog, C.byref(n)))
        code = C.create_string_buffer(n.value)
        check(rtc.nvrtcGetPTX(prog, code))
    finally:
        rtc.nvrtcDestroyProgram(C.byref(prog))
    drv = tree.driver
    mod, fn = PTR(), PTR()
    check(drv.cuModuleLoadData(C.byref(mod), code))
    try:
        check(drv.cuModuleGetFunction(C.byref(fn), mod, b'probe'))
        result = np.empty(len(rows), np.uint64)
        dst = tree.alloc('probe_out', result.nbytes)
        args = [tree.full_s, tree.full_z, tree.put('probe_in', np.asarray(rows, np.uint8)),
                dst, C.c_int(len(rows))]
        params = (PTR*len(args))(*(C.addressof(x) for x in args))
        check(drv.cuLaunchKernel(fn, (len(rows)+127)//128, 1, 1,
                                 128, 1, 1, 0, None, params, None))
        check(drv.cuMemcpyDtoH_v2(PTR(result.ctypes.data), dst, SIZE(result.nbytes)))
        return result
    finally:
        check(drv.cuModuleUnload(mod))


@unittest.skipUnless(os.getenv('RIICHI_CUDA_TEST') == '1', 'Set RIICHI_CUDA_TEST=1 to test hardware')
class FinishTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree = Tree()

    @classmethod
    def tearDownClass(cls):
        tree = cls.tree
        for ptr, _ in tree.buffers.values():
            check(tree.driver.cuMemFree_v2(ptr))
        check(tree.driver.cuStreamDestroy_v2(tree.stream))
        check(tree.driver.cuModuleUnload(tree.module))
        check(tree.driver.cuDevicePrimaryCtxRelease(0))
        tree.cookie.close()

    def test_completion_masks_after_every_cut(self):
        rows = {}
        for b in list(examples()) + list(random_boards(1200)):
            hand = counts(b.hand)
            for t, n in enumerate(hand):
                if not n:
                    continue
                hand[t] -= 1
                rows[tuple(hand)] = None
                hand[t] += 1
            # Also require an empty mask for cuts that break tenpai.
            i = INDEX[b.hand[-1]]
            hand[i] -= 1
            spare = next(k for k, n in enumerate(hand) if not n and k != i)
            hand[spare] += 1
            for t, n in enumerate(hand):
                if not n:
                    continue
                hand[t] -= 1
                rows[tuple(hand)] = None
                hand[t] += 1
        actual = probe_masks(self.tree, list(rows))
        positive = 0
        for h, mask in zip(rows, actual):
            sh, shape = waits(h)
            expected = sum(1 << i for i in shape) if sh == 0 else 0
            positive += bool(expected)
            self.assertEqual(expected, int(mask), compact([t for t,n in zip(TILES,h) for _ in range(n)]))
        print('Completion masks:', len(rows), 'tenpai:', positive)

    def compare(self, b, paths, *, pre=3, forced='', release=None, tail=''):
        stock = [row['left'] for row in b.stock()]
        if release is None:
            release = release_table(b, stock)
        prior = _survival_vector(b, b.left)
        draws = [parse(path) for path in paths]
        drops = parse(forced)
        depth = len(draws[0]) + len(parse(tail))
        walls = np.array([[INDEX[t] + 64*(t[0]=='0') for t in path + parse(tail)]
                          for path in draws], dtype=np.uint8)
        roots = np.array([counts(b.hand)+[depth]], dtype=np.uint8)
        meta = _context(b, {'discard': None}, stock, pre, b.left)[None,:]
        first = np.zeros((1,34), np.uint64)
        if drops:
            for path in draws:
                first[0, INDEX[path[0]]] = 1 << INDEX[drops[0]]
        hist, info = self.tree.run(roots, walls, np.zeros(34, np.uint8), first,
                                   state=meta, samples=len(paths), release=release, survive=prior)
        self.assertTrue(np.all(hist[0,:,0] == waits(tuple(counts(b.hand)))[0]+1))
        np.testing.assert_array_equal(hist[0,:,1], [len(draw) for draw in draws])
        expected = np.array([cpu_finish(b, path, drops, pre, release) for path in draws])
        np.testing.assert_allclose(info[0], expected, rtol=8e-6, atol=1e-6)
        np.testing.assert_allclose(info[0].mean(0, dtype=np.float64), expected.mean(0),
                                   rtol=8e-6, atol=1e-6)
        return info[0]

    def test_declaration_furiten_and_horizon(self):
        code = '123m456p78s22z12m7z'
        regular = self.compare(board(code), ['3m'])[0]
        self.assertGreater(regular[2], 0)
        self.assertGreater(regular[6], 0)
        for taken in (False, True):
            b = board(code)
            (b.taken if taken else b.rivers)[0] = ['6s']
            furi = self.compare(b, ['3m'])[0]
            self.assertEqual(furi[6], 0)
            self.assertGreater(furi[0], 0)
        self.assertEqual(self.compare(board(code, scores=[900]*4), ['3m'])[0,2], 0)
        for remaining in range(5):
            b = board(code, left=4+remaining, honba=2, sticks=1)
            x = self.compare(b, ['3m'])[0]
            if remaining < 4:
                self.assertEqual(x[2], 0)
                self.assertEqual(x[6], x[0])
            if not remaining:
                self.assertFalse(x.any())

    def test_melds_dora_and_kans(self):
        code = '456p78s22z12m7z'
        self.assertFalse(self.compare(board(code, '123m', indicators='4p4p'), ['3m']).any())
        for group in ('111z', '1111z', '!1111z'):
            x = self.compare(board(code, group, indicators='4p', honba=3, sticks=2), ['3m'])[0]
            self.assertGreater(x[1], 0.)
            if not group.startswith('!'):
                self.assertEqual(x[2], 0.)
        self.assertGreater(self.compare(board('78s22z12m7z', '406p 111z'), ['3m'])[0,1], 0.)

    def test_red_and_multiturn(self):
        b = board('123m46p78s22z789s7z')
        normal, red = self.compare(b, ['5p', '0p'])
        self.assertGreater(red[1], normal[1])
        self.compare(board('406p34s22z12m7z', '111z'), ['3m'], pre=0)
        b = board('123m456p78s22z1m47z')
        one = self.compare(b, ['2m3m'], forced='4z', tail='6s')
        two = self.compare(b, ['2m3m'], forced='4z', tail='4s')
        np.testing.assert_array_equal(one, two)

    def test_competing_discards_and_special_hands(self):
        pure = board('12345678m11m12m7z')
        data = self.compare(pure, ['2m', '3m', '5m', '0m', '6m', '8m', '9m'])
        self.assertGreater(data[:,5].sum(), 0.)
        mixed = board('12345678m33z12m7z')
        self.assertGreater(self.compare(mixed, ['3m'])[0,4], 0.)
        pairs = board('1122m3355p446s17z', indicators='6z')
        self.compare(pairs, ['6s', '1z', '7z'])
        kokushi = board('19m19p19s123456z2s')
        self.assertGreater(self.compare(kokushi, ['7z'])[0,1], 0.)

    def test_batch_strides_and_dead_waits(self):
        # 131 valued trajectories out of 257 trials span two GPU blocks.
        # One branch is furiten, another has no remaining completion.
        code = '123m456p78s22z12m7z'
        boards = [board(code), board(code, river='6s'), board(code), board(code, scores=[500]*4)]
        boards[2].rivers[2] = parse('66669999s')
        release = np.broadcast_to(np.array([.8, .2, .44], np.float32)[:,None], (3,34)).copy()
        meta = np.stack([_context(b, {'discard': None}, [x['left'] for x in b.stock()], 3, b.left)
                         for b in boards])
        roots = np.array([counts(b.hand)+[1] for b in boards], np.uint8)
        paths = ['3m', '4z']
        walls = np.array([[INDEX[paths[i % 2]]] for i in range(257)], np.uint8)
        hist, info = self.tree.run(roots, walls, np.zeros(34, np.uint8), state=meta,
                                   samples=131, release=release, survive=_survival_vector(boards[0], 48))
        np.testing.assert_array_equal(hist[:,:,1], np.tile(1-np.arange(257)%2, (len(boards),1)))
        expect = np.array([cpu_finish(b, ['3m'], [], 3, release) for b in boards])
        self.assertGreater(expect[0,6], 0)
        self.assertEqual(expect[1,6], 0)
        self.assertFalse(expect[2].any())
        self.assertTrue(np.all(info[:,1::2,:] == 0.))
        np.testing.assert_allclose(info.mean(1, dtype=np.float64), expect*66/131,
                                   rtol=8e-6, atol=1e-6)

    def test_random_first_tenpai(self):
        rng = random.Random(217)
        tested = 0
        for b in random_boards(950, 4379):
            if len(b.hand) < 4:
                continue
            # Remove the winning tile and replace another tile with a spare.
            # Drawing the original tile must then restore at least one wait.
            spare = [t for t in TILES if t not in b.visible() and t[0] != '5']
            draw = b.hand[-2]
            b.hand = b.hand[:-2] + rng.sample(spare, 1)
            if waits(tuple(counts(b.hand)))[0] != 1:
                continue
            b.left = rng.randrange(4, 71)
            b.honba = rng.randrange(5)
            b.sticks = rng.randrange(3)
            self.compare(b, [draw], pre=rng.randrange(4))
            tested += 1
        self.assertGreater(tested, 750)
        print('Random first-tenpai settlements:', tested)


if __name__ == '__main__':
    unittest.main()
