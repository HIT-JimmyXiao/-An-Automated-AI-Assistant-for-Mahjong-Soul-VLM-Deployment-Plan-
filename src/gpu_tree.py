"""Local CUDA Monte Carlo lookahead. Shares the primary context with ONNX Runtime."""
import ctypes as C
import os
from time import perf_counter
import numpy as np
from engine import counts, INDEX, dora
from suit_table import TABLE, FINISH
from paths import SRC, nvrtc_pair

try:
    LIB = nvrtc_pair()[0].parent  # Compatibility for callers inspecting the runtime.
except OSError:
    LIB = None
PTR = C.c_void_p
SIZE = C.c_size_t
TRIALS = 65536
DEPTH = 18
MIB=1024**2
RESERVE=1536*MIB
MAX_ARENA=384*MIB
FLUSH_MIN_GAIN=3.0  # points per decision; ignore negligible policy changes


def free_bytes(driver):
    from vram import free_vram
    free,total=SIZE(),SIZE()
    check(driver.cuMemGetInfo_v2(C.byref(free),C.byref(total)))
    physical=free_vram()
    return free.value if physical is None else min(free.value,physical)


def budget(free,branches,waiting=False):
    """Bound both transient work and permanent scratch. Never force VRAM use."""
    if free<RESERVE+32*MIB:return 0,0
    if waiting:return min(TRIALS,8192),min(TRIALS,2048)
    if free<RESERVE+128*MIB:
        trials=min(TRIALS,16384,1048576//branches)
        return trials,min(trials,4096,65536//branches)
    trials=min(TRIALS,1048576//branches)
    return trials,min(trials,16384,196608//branches)


def check(status):
    if status:
        raise RuntimeError('CUDA error ' + str(status))


def _check_memory(status):
    # Driver status 2 is transient OOM. NVRTC uses its own status codes.
    if status==2:raise MemoryError('可用显存变化，暂用 CPU')
    check(status)


class Tree:
    def __init__(self):
        from vram import free_vram
        if os.name != 'nt':raise OSError('CUDA lookahead requires Windows')
        free=free_vram()
        if free is not None and free<RESERVE+32*MIB:
            raise MemoryError('显存余量不足')
        rtc, builtins = nvrtc_pair()
        if not TABLE.is_file() or not FINISH.is_file():
            raise FileNotFoundError('Missing GPU tables. Run python src/suit_table.py')
        driver = self.driver = C.WinDLL('nvcuda.dll', winmode=0x800)
        check(driver.cuInit(0))
        self.cookie = os.add_dll_directory(str(rtc.parent))
        ctx = self.ctx = PTR()
        self.buffers = {}
        self.module, self.fn, self.stream = PTR(),PTR(),PTR()
        try:
            self.builtins = C.WinDLL(str(builtins))
            self.rtc = C.WinDLL(str(rtc))
            _check_memory(driver.cuDevicePrimaryCtxRetain(C.byref(ctx), 0))
            self._initialize(driver,ctx)
        except Exception:
            # A low-memory retry must not leak this attempt's allocations
            # or leave a retained reference to the shared primary context.
            for ptr,_ in self.buffers.values():driver.cuMemFree_v2(ptr)
            if self.stream:driver.cuStreamDestroy_v2(self.stream)
            if self.module:driver.cuModuleUnload(self.module)
            if ctx:driver.cuDevicePrimaryCtxRelease(0)
            self.cookie.close()
            raise

    def _initialize(self,driver,ctx):
        check(driver.cuCtxSetCurrent(ctx))
        if free_bytes(driver)<RESERVE+32*MIB:raise MemoryError('显存余量不足')
        name = C.create_string_buffer(120)
        check(driver.cuDeviceGetName(name, 120, 0))
        self.name = name.value.decode()
        rtc = self.rtc
        prog = PTR()
        src = b'\n'.join((SRC / n).read_bytes()
                         for n in ('rollout.cu','payout.cuh','finish.cuh'))
        check(rtc.nvrtcCreateProgram(C.byref(prog),src,b'rollout.cu',0,None,None))
        try:
            options = (C.c_char_p * 2)(b'--gpu-architecture=compute_75', b'--std=c++14')
            if rtc.nvrtcCompileProgram(prog,len(options),options):
                n = SIZE()
                check(rtc.nvrtcGetProgramLogSize(prog,C.byref(n)))
                log = C.create_string_buffer(n.value)
                check(rtc.nvrtcGetProgramLog(prog,log))
                raise RuntimeError(log.value.decode(errors='replace')[:500])
            n = SIZE()
            check(rtc.nvrtcGetPTXSize(prog,C.byref(n)))
            code = C.create_string_buffer(n.value)
            check(rtc.nvrtcGetPTX(prog,code))
        finally:
            rtc.nvrtcDestroyProgram(C.byref(prog))
        _check_memory(driver.cuModuleLoadData(C.byref(self.module),code))
        _check_memory(driver.cuModuleGetFunction(C.byref(self.fn),self.module,b'simulate'))
        self.finish=PTR()
        _check_memory(driver.cuModuleGetFunction(C.byref(self.finish),self.module,b'finish'))
        _check_memory(driver.cuStreamCreate(C.byref(self.stream),1))
        with np.load(TABLE) as data:
            self.norm = self.put('norm',data['normal'])
            self.honors = self.put('honors',data['honors'])
        with np.load(FINISH) as data:
            self.full_s=self.put('full_s',data['normal'])
            self.full_z=self.put('full_z',data['honors'])

    def alloc(self, key, size):
        if key in self.buffers:
            if self.buffers[key][1]>=size:
                return self.buffers[key][0]
            check(self.driver.cuMemFree_v2(self.buffers.pop(key)[0]))
        if (size+sum(n for _,n in self.buffers.values())>MAX_ARENA
                or free_bytes(self.driver)-size<RESERVE):
            raise MemoryError('决策树留出显存，暂用 CPU')
        ptr=PTR()
        _check_memory(self.driver.cuMemAlloc_v2(C.byref(ptr),SIZE(size)))
        self.buffers[key]=(ptr,size)
        return ptr

    def put(self,key,arr):
        arr=np.ascontiguousarray(arr)
        ptr=self.alloc(key,arr.nbytes)
        check(self.driver.cuMemcpyHtoD_v2(ptr,PTR(arr.ctypes.data),SIZE(arr.nbytes)))
        return ptr

    def run(self,roots,walls,weight,first=None,*,state=None,samples=0,release=None,survive=None):
        check(self.driver.cuCtxSetCurrent(self.ctx))
        trials, depth = walls.shape
        assert roots.dtype==walls.dtype==weight.dtype==np.uint8
        assert roots.shape[1]==35 and weight.shape==(34,) and roots[:,34].max()<=depth
        assert roots[:,:34].max()<=4 and (walls&63).max()<34
        assert np.all(np.isin(roots[:,:34].sum(1),[1,4,7,10,13]))
        assert 0<=samples<=trials
        if state is None:state=np.zeros((len(roots),96),dtype=np.uint8)
        assert state.shape==(len(roots),96) and state.dtype==np.uint8
        if first is None:first=np.zeros((len(roots),34),dtype=np.uint64)
        assert first.shape==(len(roots),34) and first.dtype==np.uint64
        out = np.empty((len(roots),trials,2),dtype=np.uint8)
        dst=self.alloc('result',out.nbytes)
        source,draws,ctx=self.put('roots',roots),self.put('walls',walls),self.put('state',state)
        trace=self.alloc('trace',max(1,samples*len(roots)*depth))
        args=[self.norm,self.honors,source,draws,self.put('weight',weight),self.put('first',first),
              dst,C.c_int(trials),C.c_int(depth),trace,C.c_int(samples),ctx]
        if samples:
            assert release.shape==(3,34) and survive.shape==(142,)
            assert release.dtype==survive.dtype==np.float32
            info=np.empty((len(roots),samples,8),dtype=np.float32)
            pay=self.alloc('pay',info.nbytes)
            final=[self.full_s,self.full_z,source,draws,ctx,dst,trace,
                   self.put('release',release),self.put('survive',survive),pay,
                   C.c_int(trials),C.c_int(depth),C.c_int(samples)]
        params=(PTR*len(args))(*(C.addressof(x) for x in args))
        _check_memory(self.driver.cuLaunchKernel(self.fn,(trials+127)//128,len(roots),1,128,1,1,
                                         0,self.stream,params,None))
        if samples:
            params=(PTR*len(final))(*(C.addressof(x) for x in final))
            _check_memory(self.driver.cuLaunchKernel(self.finish,(samples+127)//128,len(roots),1,128,1,1,
                                             0,self.stream,params,None))
        check(self.driver.cuStreamSynchronize(self.stream))
        check(self.driver.cuMemcpyDtoH_v2(PTR(out.ctypes.data),dst,SIZE(out.nbytes)))
        if samples:
            check(self.driver.cuMemcpyDtoH_v2(PTR(info.ctypes.data),pay,SIZE(info.nbytes)))
            return out,info
        return out


_gpu=None
_failure=''
_enabled=True


def _context(b,c,stock,pre,left):
    """Stable per-candidate metadata layout shared with finish.cuh."""
    from actions import kind
    # Bytes 43..44 are declaration and timing. A fourth meld would overlap
    # them, and already leaves a singleton wait for the exact CPU scorer.
    if len(b.melds[0])>=4:
        raise ValueError('四组固定面子应由听牌精算处理')
    row=np.zeros(96,dtype=np.uint8)
    for t in b.indicators:row[INDEX[dora(t)]]+=1
    row[34:37]=[b.seat,b.round,len(b.melds[0])]
    for j,g in enumerate(b.melds[0]):
        k=kind(g,b.ankans[0])
        row[37+2*j:39+2*j]=[min(INDEX[t] for t in g),{'吃':1,'碰':2,'杠':3,'暗杠':4}[k]]
    hand=b.hand.copy()
    if c['discard']:hand.remove(c['discard'])
    def reds(seq):
        return sum(1<<j for j,t in enumerate(('0m','0p','0s')) if t in seq)
    row[43:53]=[int(not b.open_hand() and (not b.scores or b.scores[0]>=1000)),
                pre,reds(hand),7^reds(b.visible()),sum(t[0]=='0' for g in b.melds[0] for t in g),
                left,min(255,b.honba),min(255,b.sticks),sum(stock),0]
    for t in b.rivers[0]+b.taken[0]+([c['discard']] if c['discard'] else []):
        i=INDEX[t]
        row[53+i//8]|=1<<(i%8)
    row[58:92]=stock
    return row


def _flush_focus(hand,groups,sh):
    """Match offense._route_model after the root discard. 0 means no focus."""
    suits=[sum(hand[i:i+9]) for i in (0,9,18)]
    fixed=set()
    for g in groups:
        s=INDEX[g[0]]//9
        if s<3:
            fixed.add(s)
            suits[s]+=len(g)
    main=suits.index(max(suits))
    if suits[main]<7 or sum(suits)-suits[main]>min(3,sh) or fixed-{main}:
        return 0
    return main+1


def _paired_gain(base,focused):
    """Mean and standard error of paired net settlements on identical walls."""
    d=np.subtract(focused[:,1],base[:,1],dtype=np.float64)
    d+=base[:,2]
    d-=focused[:,2]
    return float(d.mean()),float(d.std(ddof=1)/len(d)**.5)


def _survival_vector(board,left):
    from offense import _survival
    v=np.ones(142,dtype=np.float32)
    v[:left]=_survival(board,left)
    v[72:72+left]=np.cumprod(v[:left])
    return v


def _walls(board,stock,trials,depth):
    """One physical copy of an unseen red five is flagged with bit six."""
    pool=np.repeat(np.arange(34,dtype=np.uint8),stock)
    if len(pool)<depth:raise ValueError('未见牌不足')
    visible=board.visible()
    for i,t in zip((4,13,22),('0m','0p','0s')):
        if stock[i] and t not in visible:pool[sum(stock[:i])]|=64
    walls=np.broadcast_to(pool,(trials,len(pool))).copy()
    rng=np.random.default_rng(4060)
    sample=np.arange(trials)
    for k in range(depth):
        j=rng.integers(k,len(pool),size=trials)
        walls[sample,j],walls[:,k]=walls[:,k].copy(),walls[sample,j]
    return np.ascontiguousarray(walls[:,:depth])


def enable(flag):
    global _enabled
    _enabled=flag


def simulate(board, states, stock):
    """Return first-tenpai histograms for root choices that still need draws."""
    global _gpu, _failure
    for _,c in states:
        for key in ('gpu_hist','gpu_ready','gpu_depth','terminal'):c.pop(key,None)
    if not _enabled or _failure:
        return {'device':'CPU','reason':_failure or '仅 CPU 模式'}
    rows=[]; variants=[]; meta=[]; focus=[]
    left=board.left if board.left>=0 else max(0,70-sum(map(len,board.rivers+board.taken)))
    for pos,c in states:
        if c['shanten']<2 or c['ev'] is None or len(pos.melds[0])>=4:
            continue
        pre=0 if c['rinshan'] or c['action']=='待摸' else 3-pos.incoming if c['action']=='跳过' else 3
        depth=min(DEPTH, (max(0,left-pre)+3)//4)
        if depth<=2 or depth<c['shanten']:continue
        hand=counts(pos.hand)
        if c['discard']:hand[INDEX[c['discard']]]-=1
        rows.append(hand+[depth])
        variants.append(c)
        meta.append(_context(pos,c,stock,pre,left))
        focus.append(_flush_focus(hand,pos.melds[0],c['shanten']))
    if not rows:
        return {'device':'精算','trials':0}
    # Keep ordinary rows first. Focused policies share the same sampled wall
    # and are chosen as a whole, never by peeking at each path's winner.
    pairs={}
    for i,suit in enumerate(focus):
        if suit:
            pairs[i]=len(rows)
            rows.append(rows[i])
            m=meta[i].copy()
            m[52]=suit
            meta.append(m)
    try:
        if _gpu is None:_gpu=Tree()
        check(_gpu.driver.cuCtxSetCurrent(_gpu.ctx))
        free=free_bytes(_gpu.driver)
        trials,samples=budget(free,len(rows),len(states)==1 and states[0][1]['action']=='待摸')
        if samples<2:raise MemoryError('预留 1.5 GiB 显存 · CPU 估算')
        start=perf_counter()
        roots=np.asarray(rows,dtype=np.uint8)
        depth=int(roots[:,34].max())
        walls=_walls(board,stock,trials,depth)
        bonus=np.zeros(34,np.uint8)
        for t in board.indicators:bonus[INDEX[dora(t)]]+=20
        for i in (31,32,33,27+board.round,27+board.seat):
            if stock[i]:bonus[i]+=10
        first=np.zeros((len(rows),34),dtype=np.uint64)
        for i,c in enumerate(variants):
            if '_first_masks' in c:first[i]=c['_first_masks']
        from rival_model import release_table
        out,pays=_gpu.run(roots,walls,bonus,first,state=np.asarray(meta),samples=samples,
                          release=release_table(board,stock),survive=_survival_vector(board,left))
        means=pays.mean(axis=1,dtype=np.float64)
        if (not np.isfinite(means).all() or np.any(means<0) or np.any(means[:,0]>1.00001)
                or np.any(means[:,0]>means[:,3]+1e-5)):
            raise ValueError('GPU 终局概率待复核')
        for i,c in enumerate(variants):
            if int(out[i,0,0])!=c['shanten']+1 or (i in pairs and out[pairs[i],0,0]!=out[i,0,0]):
                raise ValueError('GPU 与 CPU 根节点向听不符')
        for i,c in enumerate(variants):
            chosen=i
            comparison={}
            if i in pairs:
                j=pairs[i]
                gain,se=_paired_gain(pays[i],pays[j])
                win_delta=float(means[j,0]-means[i,0])
                # Pay for the lost chance to finish before chasing a flush.
                # Keep the paired net-point estimate and its error separate.
                win_cost=1800.*max(0.,-win_delta)
                comparison=dict(paired_delta=gain,paired_se=se,
                                paired_win_delta=win_delta,paired_win_cost=win_cost)
                if gain>max(FLUSH_MIN_GAIN,2*se)+win_cost:chosen=j
            paths,row,avg=out[chosen],rows[chosen],means[chosen]
            hist=np.bincount(paths[:,1],minlength=row[34]+1)
            c['gpu_ready']=1-float(hist[0])/trials
            c['gpu_depth']=row[34]
            c['gpu_hist']=hist.tolist()
            p,ev,cost,live,mixed,pure,ron,square=map(float,avg)
            c['terminal']=dict(samples=samples,ready=int(np.count_nonzero(paths[:samples,1])),
                               live=round(live*samples),prob=p,ev=ev,cost=cost,mixed=mixed,
                               pure=pure,ron=ron,se=(max(0.,square-(ev-cost)**2)/samples)**.5,
                               route='常规' if chosen==i else '染手',**comparison)
        return dict(device=_gpu.name,trials=trials,samples=samples,depth=depth,branches=len(variants),
                    policies=len(rows),flush_policies=len(pairs),
                    free_mib=round(free/MIB),reserve_mib=RESERVE//MIB,
                    ms=round((perf_counter()-start)*1000,1),
                    mib=round(sum(v[1] for v in _gpu.buffers.values())/2**20,1))
    except MemoryError as exc:
        return {'device':'CPU','reason':str(exc)}
    except Exception as exc:
        _failure=str(exc)
        return {'device':'CPU','reason':_failure}
