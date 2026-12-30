"""Four-player riichi analysis. Input contains only public information and one's own hand."""
from dataclasses import dataclass, field, replace
from functools import lru_cache
from collections import Counter
import re
import xiangting as xt
from mahjong.hand_calculating.hand import HandCalculator
from mahjong.hand_calculating.divider import HandDivider
from mahjong.hand_calculating.hand_config import HandConfig, OptionalRules
from mahjong.meld import Meld

TILES = tuple(f"{n}{s}" for s in "mpsz" for n in range(1,8 if s=="z" else 10))
HONORS = "东南西北白发中"
PLAYERS = ("自家","下家","对家","上家")
INDEX = {t:i for i,t in enumerate(TILES)}
INDEX.update({'0m':4,'0p':13,'0s':22})
def same_river_faces(old,visible):
    """Only for existing discards. Hover highlights can mask red-five ink."""
    return len(old)==len(visible) and all(
        a in INDEX and INDEX[a]==INDEX.get(b) for a,b in zip(old,visible))

def title(t):
    if t not in INDEX: return "？"
    return HONORS[int(t[0])-1] if t[1]=='z' else ('赤5' if t[0]=='0' else t[0]) + dict(m='万',s='索',p='筒')[t[1]]
def pretty(seq): return ' '.join(title(t) for t in seq) or '—'
def compact(seq):
    out=''
    for t in seq:
        if t not in INDEX: out+='?';continue
        out=out[:-1]+t if out.endswith(t[1]) else out+t
    return out
def parse(s):
    s=re.sub(r'[\s,，/、]+','',s.lower())
    for c,i in zip('东南西北白发中東發', [1,2,3,4,5,6,7,1,6]):s=s.replace(c,str(i)+'z')
    for k,v in zip('万萬筒饼餅索条條','mmpppsss'):s=s.replace(k,v)
    if not re.fullmatch(r'(?:[0-9]+[mps]|[1-7]+z)*',s):raise ValueError('牌码格式错误，请使用 123m456p789s11z 这样的写法。')
    return [n+t for ns,t in re.findall(r'(\d+)([mpsz])',s) for n in ns]
def parse_melds(s):
    return [parse(v) for v in re.split(r'[\s,/，;；]+',s.strip()) if v]
def groups():return [[],[],[],[]]
def counts(items):
    a=[0]*34
    for t in items:
        if t in INDEX:a[INDEX[t]]+=1
    return a
def dora(t):
    i=INDEX[t]
    return TILES[i//9*9+(i%9+1)%9 if i<27 else 27+(i-26)%4 if i<31 else 31+(i-30)%3]
def valid_group(g):
    if any(t not in INDEX for t in g):return False
    a=sorted(INDEX[t] for t in g)
    return (len(a) in (3,4) and len(set(a))==1) or (len(a)==3 and a[-1]<27 and a[0]//9==a[-1]//9 and a==list(range(a[0],a[0]+3)))
@dataclass
class Board:
    hand:list=field(default_factory=list)
    rivers:list=field(default_factory=groups)
    melds:list=field(default_factory=groups)
    indicators:list=field(default_factory=list)
    riichi:list=field(default_factory=lambda:[False]*4)
    # Called discards have left the river and already appear in a meld.
    taken:list=field(default_factory=groups)
    history:list=field(default_factory=groups)
    ankans:list=field(default_factory=groups)
    incoming:int=-1
    prompts:list=field(default_factory=list)
    banned:list=field(default_factory=list)
    notes:list=field(default_factory=list)
    events:list=field(default_factory=list)
    missing:int=0
    seat:int=0
    round:int=0
    kyoku:int=0
    scores:list=field(default_factory=list)
    honba:int=0
    sticks:int=0
    left:int=-1
    warnings:list=field(default_factory=list)
    confidence:float=1.
    def exposed(self):return [t for p in self.melds for g in p for t in g]
    def visible(self):return self.hand+self.indicators+sum(self.rivers,[])+self.exposed()
    def open_hand(self,p=0):
        return any(len(g)!=4 or g[0] not in self.ankans[p] for g in self.melds[p])
    def check(self):
        if len(self.rivers)!=4 or len(self.melds)!=4 or len(self.riichi)!=4 or len(self.taken)!=4: return '必须有四家'
        if any(t not in INDEX for t in self.visible()):return '有未确认的牌，请校对'
        if not self.hand:return '等待手牌'
        if not (0<=self.round<=3 and 0<=self.seat<=3 and -1<=self.left<=70):return '风位或余牌无效'
        if any(len(p)>4 for p in self.melds):return '每家最多四组副露'
        if any(t not in INDEX for r in self.taken for t in r):return '被鸣牌记录无效'
        if any(self.riichi[p] and self.open_hand(p) for p in range(4)):return '立直与明副露冲突，请校对'
        if self.incoming!=-1 and (self.incoming not in (1,2,3) or not self.rivers[self.incoming] or len(self.hand)%3!=1):return '请选择来牌玩家，并把来牌放在该家牌河末尾'
        if any(not any(len(g)==4 and g[0]==t for g in self.melds[i]) for i in range(4) for t in self.ankans[i]):return '暗杠需要完整的四张牌'
        if any(not valid_group(g) for p in self.melds for g in p):return '副露不完整，请按组校对'
        if not 0<=self.missing<=4 or len(self.hand)+3*(len(self.melds[0])+self.missing) not in (13,14):return '手牌与副露数量不符，请校对'
        over=[title(TILES[i]) for i,n in enumerate(counts(self.visible())) if n>4]
        if over:return '可见超过四张：'+'、'.join(over)
        if len(self.indicators)>5:return '指示牌超过五张'
        if any(self.visible().count(t)>1 for t in ('0s','0m','0p')):return '赤五重复，请校对'
        return ''
    def public(self):
        return dict(hand=self.hand,rivers=self.rivers,melds=self.melds,indicators=self.indicators,
            riichi=self.riichi,taken=self.taken,history=self.history,seat=self.seat,round=self.round,kyoku=self.kyoku,scores=self.scores,left=self.left,
            ankans=self.ankans,incoming=self.incoming,prompts=self.prompts,banned=self.banned,missing=self.missing,notes=self.notes,events=self.events,
            honba=self.honba,sticks=self.sticks)
    def signature(self):return repr(self.public())
    def stock(self):
        hand=counts(self.hand);rivers=counts(sum(self.rivers,[]));open_=counts(self.exposed());ind=counts(self.indicators)
        return [dict(tile=t,hand=h,river=r,meld=m,indicator=d,left=4-h-r-m-d)
                for t,h,r,m,d in zip(TILES,hand,rivers,open_,ind)]

FOUR=xt.PlayerCount.FOUR
def bits(mask):
    while mask:
        v=mask&-mask
        yield v.bit_length()-1
        mask-=v
@lru_cache(maxsize=50000)
def waits(h):
    n,mask=xt.calculate_necessary_tiles(h,FOUR).overall
    return n-1,tuple(bits(mask))
@lru_cache(maxsize=18000)
def cuts(h):
    n,mask=xt.calculate_unnecessary_tiles(h,FOUR).overall
    return n-1,tuple(bits(mask))
def bump(h,i,n):
    a=list(h);a[i]+=n
    return tuple(a)

def danger(i,b,unseen):
    from defense import danger as estimate
    return estimate(i,b,unseen)

@lru_cache(maxsize=12000)
def _suit_sets(suit):
    # The lowest remaining tile can only start a run or form a triplet.
    i=next((j for j,n in enumerate(suit) if n),None)
    if i is None:return ((),)
    result=[]
    for group in ((i,i,i),(i,i+1,i+2)):
        if group[-1]>=9:continue
        rem=list(suit)
        for j in group:rem[j]-=1
        if min(rem)<0:continue
        for tail in _suit_sets(tuple(rem)):
            candidate=tuple(sorted((group,)+tail))
            if candidate not in result:result.append(candidate)
    return tuple(result)

class SuitDivider(HandDivider):
    def find_valid_combinations(self,tiles_34,first_index,second_index,hand_not_completed=False):
        if hand_not_completed:return super().find_valid_combinations(tiles_34,first_index,second_index,True)
        suit=tuple(tiles_34[first_index:second_index+1])
        if not sum(suit) or sum(suit)%3:return []
        return [[[first_index+i for i in group] for group in split] for split in _suit_sets(suit)]

def score_win(b,tiles,winning,tsumo,riichi=False,rinshan=False):
    if b.missing:return 0
    if max(counts(list(tiles)+[winning]+sum(b.melds[0],[])))>4:return 0
    base=_score(tuple(tuple(sorted(g)) for g in b.melds[0]),b.seat,b.round,
        tuple(b.indicators),tuple(sorted(tiles)),winning,tsumo,riichi,
        tuple(INDEX[t] for t in b.ankans[0]),rinshan)
    return base+300*b.honba+1000*b.sticks if base else 0

@lru_cache(maxsize=16000)
def _score(groups,seat,round_wind,indicators,tiles,winning,tsumo,riichi,concealed,rinshan):
    """Score a specific completed hand. A concealed kan preserves menzen."""
    used=Counter()
    def take(t):
        j=INDEX[t];k=used[j];used[j]+=1
        if j in (4,13,22):
            if t[0]=='0':return j*4
            return j*4+min(3,k+1) if k<3 else j*4
        return j*4+k
    # Reserve the red slot, also when it occurs before a normal five.
    def alloc(t):
        if t[0]=='0':return 4*INDEX[t]
        return take(t)
    melds=[];alltiles=[]
    for g in groups:
        ids=sorted(alloc(t) for t in g)
        alltiles+=ids
        m=Meld.KAN if len(g)==4 else Meld.PON if len(set(x//4 for x in ids))==1 else Meld.CHI
        opened=not (m==Meld.KAN and ids[0]//4 in concealed)
        melds.append(Meld(m,ids,opened,called_tile=ids[0] if opened else None))
    alltiles.extend(alloc(t) for t in tiles)
    win=alloc(winning);alltiles.append(win)
    config=HandConfig(is_tsumo=tsumo,is_rinshan=rinshan,is_riichi=(riichi and not any(m.opened for m in melds)),
        player_wind=27+seat,round_wind=27+round_wind,options=OptionalRules(has_open_tanyao=True,has_aka_dora=True))
    calculator=HandCalculator();calculator.divider=SuitDivider()
    response=calculator.estimate_hand_value(alltiles,win,melds=melds,
        dora_indicators=[4*INDEX[t] for t in indicators],config=config)
    if response.error:return 0
    c=response.cost
    return c['main']+(2*c['additional'] if tsumo else 0)
def risk_name(x):
    return '现物' if x==0 else '低' if x<=28 else '中' if x<=55 else '高'
def shan_name(n):
    return '和牌形' if n<0 else '听牌' if n==0 else f'{n} 向听'

def analyze(b,style='攻守期望'):
    from expectation import evaluate
    return evaluate(b,style)
