"""Offline cross-check of payout.cuh against engine.score_win. Requires CUDA."""
import ctypes as C
from collections import Counter
from pathlib import Path
import os
import random
import sys
import unittest

import numpy as np

from paths import SRC, nvrtc_pair
sys.dont_write_bytecode = True
from engine import Board, INDEX, TILES, compact, counts, dora, parse, parse_melds, score_win, waits
from gpu_tree import PTR, SIZE, Tree, check


class Kernel:
    """Compile independently of the full Monte Carlo caller."""
    def __init__(self):
        self.cookie = os.add_dll_directory(str(nvrtc_pair()[0].parent))
        drv = self.driver = C.WinDLL('nvcuda.dll')
        check(drv.cuInit(0))
        ctx = self.ctx = PTR()
        check(drv.cuDevicePrimaryCtxRetain(C.byref(ctx), 0))
        check(drv.cuCtxSetCurrent(ctx))
        self.builtins = C.WinDLL(str(nvrtc_pair()[1]))
        rtc = C.WinDLL(str(nvrtc_pair()[0]))
        src = b'typedef unsigned char B;\n' + (SRC / 'payout.cuh').read_bytes() + b'''
extern "C" __global__ void compare_payout(const B *rows, int *out, int n){
    int i=blockIdx.x*blockDim.x+threadIdx.x;
    if(i>=n)return;
    const B *r=rows+i*88;
    hand_pay(r,r[34],r+36,r[35],out+i*4);
}
'''
        prog = PTR()
        check(rtc.nvrtcCreateProgram(C.byref(prog), src, b'payout-test.cu', 0, None, None))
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
        self.mod, self.fn = PTR(), PTR()
        check(drv.cuModuleLoadData(C.byref(self.mod), code))
        check(drv.cuModuleGetFunction(C.byref(self.fn), self.mod, b'compare_payout'))
        self.buffers = {}
        for label, attr in [('registers/thread', 4), ('local bytes/thread', 3)]:
            n = C.c_int()
            check(drv.cuFuncGetAttribute(C.byref(n), attr, self.fn))
            print(label, n.value)

    alloc = Tree.alloc
    put = Tree.put

    def run(self, rows):
        data = np.ascontiguousarray(rows, dtype=np.uint8)
        assert data.shape == (len(rows), 88)
        out = np.empty((len(rows), 4), dtype=np.int32)
        dst = self.alloc('out', out.nbytes)
        args = [self.put('rows', data), dst, C.c_int(len(rows))]
        params = (PTR*len(args))(*(C.addressof(x) for x in args))
        check(self.driver.cuLaunchKernel(self.fn, (len(rows)+127)//128, 1, 1,
                                         128, 1, 1, 0, None, params, None))
        check(self.driver.cuMemcpyDtoH_v2(PTR(out.ctypes.data), dst, SIZE(out.nbytes)))
        return out

    def close(self):
        for ptr, _ in self.buffers.values():
            check(self.driver.cuMemFree_v2(ptr))
        check(self.driver.cuModuleUnload(self.mod))
        check(self.driver.cuDevicePrimaryCtxRelease(0))
        self.cookie.close()


def packed(b):
    meta = [0]*52
    for t in b.indicators:
        meta[INDEX[dora(t)]] += 1
    meta[34:37] = [b.seat, b.round, len(b.melds[0])]
    for j, g in enumerate(b.melds[0]):
        faces = {INDEX[t] for t in g}
        kind = 1 if len(faces) > 1 else 2 if len(g) == 3 else 4 if g[0] in b.ankans[0] else 3
        meta[37+2*j:39+2*j] = [min(faces), kind]
    reds = sum(t[0] == '0' for t in b.hand + b.exposed())
    return counts(b.hand) + [INDEX[b.hand[-1]], reds] + meta


def reference(b):
    return [0 if reach and b.open_hand() else score_win(b, b.hand[:-1], b.hand[-1], tsumo, reach)
            for reach in (False, True) for tsumo in (True, False)]


def examples():
    # Test each distinct winning face, especially where a face belongs to
    # both a run and another group or a seven-pairs and standard division.
    hands = [
        ('123456m789p456s11z', ''), ('123456m789p456s33z', ''),
        ('456m789p456s11z', '123m'), ('456m789p456s22z', '111z'),
        ('234m345p067s22p', '234s'), ('123m789p111s11z', '789m'),
        ('11122233344455z', ''), ('11112222333344m', ''),
        ('11123456789995m', ''), ('11112345678999p', ''),
        ('11223344556677z', ''), ('11223344556677m', ''),
        ('1133557799m22p44s', ''), ('119m19p19s1234567z', ''),
        ('111999m111999p11s', ''), ('22233344466688s', ''),
        ('234234666s66z', '888s'), ('111m555666777z22p', ''),
        ('123m456p55566677z', ''), ('123456789m11122z', ''),
        ('123m123p123s55z', '1111z'), ('111m111p111s345m77z', ''),
        ('123m11122244z', '333z'), ('11122255z', '333z 444z'),
        ('55566677z', '1111p 9999s'), ('222s77z', '!1111p 5555z 9999s'),
        ('44z', '!1111m !2222p !3333s !4444s'), ('22z', '123m 123p 123s 456s'),
        ('112233m445566p77s', ''), ('23434545667899s', ''),
        ('234444m222s333p77z', ''), ('111123m555666z33s', ''),
        ('111m66s', '1111s !1111p !7777z'), ('123m777s33z', '456m 789m'),
        ('234m678p345s88s', '406m'), ('111m888p789s44z', '!0555s'),
        ('789m123p789s11p', '123m'), ('999m111p123s99s', '123m'),
        ('123789m123p789s99s', ''), ('123789m123p789s22z', ''),
        ('234m555p678s99p', '0555m'), ('111222m333p444s11z', ''),
    ]
    for code, text in hands:
        tiles = parse(code)
        for win in dict.fromkeys(tiles):
            hand = tiles[:]
            hand.remove(win)
            for seat, wind in ((0, 0), (3, 1)):
                b = Board(hand=hand + [win], seat=seat, round=wind)
                b.melds[0] = parse_melds(text.replace('!', ''))
                b.ankans[0] = [parse(x[1:])[0] for x in text.split() if x.startswith('!')]
                if text == '123m':
                    b.indicators = ['4s', '4s']
                if text in ('406m', '0555m', '!0555s'):
                    b.indicators = ['4'+text[-1]]
                yield b


def random_boards(n, seed=43971):
    rng = random.Random(seed)
    for _ in range(n):
        while True:
            suit = rng.choice((None, None, None, 0, 9, 18))
            def face():
                return rng.randrange(34) if suit is None or rng.random() < .1 else suit + rng.randrange(9)
            hand, groups, ankans = [face()]*2, [], []
            for _ in range(4):
                fixed = rng.random() < .27
                kan = fixed and rng.random() < .25
                if kan or rng.random() < .45:
                    group = [face()]*(4 if kan else 3)
                else:
                    start = (suit if suit is not None else rng.randrange(3)*9) + rng.randrange(7)
                    group = list(range(start, start+3))
                if fixed:
                    if kan and rng.random() < .5:
                        ankans.append(len(groups))
                    groups.append(group)
                else:
                    hand += group
            used = Counter(hand + sum(groups, []))
            if max(used.values()) <= 4:
                break
        red = {i: rng.randrange(4) for i in (4, 13, 22)}
        def names(g):
            out = []
            for t in g:
                if t in red:
                    red[t] -= 1
                out.append('0'+TILES[t][1] if red.get(t) == -1 else TILES[t])
            return out
        rng.shuffle(hand)
        b = Board(hand=names(hand), seat=rng.randrange(4), round=rng.randrange(2))
        b.melds[0] = list(map(names, groups))
        b.ankans[0] = [b.melds[0][j][0] for j in ankans]
        pool = [t for t in range(34) for _ in range(4 - used[t])]
        b.indicators = names(rng.sample(pool, 1 + sum(len(g) == 4 for g in groups)))
        yield b


@unittest.skipUnless(os.getenv('RIICHI_CUDA_TEST') == '1', 'Set RIICHI_CUDA_TEST=1 to test hardware')
class PayoutTest(unittest.TestCase):
    def test_against_cpu(self):
        cases = list(examples())
        for b in cases:
            self.assertEqual(b.check(), '', b.hand)
            self.assertIn(INDEX[b.hand[-1]], waits(tuple(counts(b.hand[:-1])))[1], b.hand)
        cases.extend(random_boards(int(os.getenv('RIICHI_PAY_CASES', '2500'))))
        kernel = Kernel()
        self.addCleanup(kernel.close)
        actual = kernel.run([packed(b) for b in cases])
        expected = np.array([reference(b) for b in cases])
        mismatch = np.where((expected != actual).any(axis=1))[0]
        print(f'Hands {len(cases)-len(mismatch)}/{len(cases)}, cells {(expected==actual).sum()}/{actual.size}')
        for idx in mismatch[:15]:
            b = cases[idx]
            print(compact(b.hand), b.melds[0], b.ankans[0], b.indicators, b.seat, b.round,
                  'CPU', expected[idx], 'GPU', actual[idx])
        self.assertEqual(len(mismatch), 0)


if __name__ == '__main__':
    unittest.main()
