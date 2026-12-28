"""Legal calls and post-call board states. A claimed tile is transferred, never added twice."""
from collections import Counter
from itertools import combinations
from copy import deepcopy
from engine import INDEX,TILES,title,compact,valid_group,score_win,counts,waits,PLAYERS

def label(group):
    if not group:return ''
    if len({INDEX[t] for t in group})==1:return title(group[0])
    return ''.join(t[0] for t in sorted(group,key=INDEX.get))+dict(m='万',p='筒',s='索')[group[0][1]]

def kind(group,closed=()):
    if len(group)==4:return '暗杠' if group[0] in closed else '杠'
    return '碰' if len({INDEX[t] for t in group})==1 else '吃'

def kyuushu(b):
    """Validate the visible first-draw nine-terminals option."""
    return (len(b.hand)==14 and not b.missing and b.incoming<0 and not b.rivers[0]
            and not any(b.taken) and not any(b.melds) and not any(b.riichi)
            and (b.left<0 or b.left>=66) and all(len(r)<=1 for r in b.rivers)
            and len({t for t in b.hand if t[1]=='z' or t[0] in '19'})>=9)

def abort_choice(b):
    if '流局' not in b.prompts or not kyuushu(b):return None
    kinds=len({t for t in b.hand if t[1]=='z' or t[0] in '19'})
    # Preserve ten or more orphans and fast standard/seven-pair starts.
    return kinds==9 and min(waits(tuple(counts(b.hand[:i]+b.hand[i+1:])))[0]
                            for i in range(14))>=3

def forbidden(g,t):
    # Neither same-face exchange nor immediate cross-call swap.
    i=INDEX[t];ban=[i];a=sorted(INDEX[x] for x in g)
    if a[0]!=a[-1]:
        if i==a[0] and i%9<=5:ban.append(i+3)
        if i==a[-1] and i%9>=3:ban.append(i-3)
    return ban

def _remove(b,items):
    c=deepcopy(b)
    for x in items:c.hand.remove(x)
    c.incoming=-1;c.prompts=[];c.banned=[]
    return c

def reactions(b):
    p=b.incoming
    if p not in (1,2,3) or not b.rivers[p] or len(b.hand)%3!=1:return
    offer=b.rivers[p][-1];i=INDEX[offer]
    sh,shape=waits(tuple(counts(b.hand)))
    if sh==0 and i in shape and not set(shape).intersection(INDEX[x] for x in b.rivers[0]+b.taken[0]):
        pts=score_win(b,b.hand,offer,False,b.riichi[0])
        if pts:yield '荣和',b,[offer],pts
    if b.riichi[0] or b.left==0 or len(b.melds[0])+b.missing>=4:return
    flags=set(b.prompts)
    for n in (2,3):
        if n==3 and (len(b.indicators)>=5 or sum(len(g)==4 for x in b.melds for g in x)>=4):continue
        for take in sorted(set(combinations(sorted(b.hand),n))):
            g=sorted([offer,*take],key=INDEX.get)
            if not valid_group(g):continue
            op=kind(g)
            if op=='吃' and p!=3:continue
            if flags and op not in flags:continue
            c=_remove(b,take);c.rivers[p].pop();c.taken[p].append(offer)
            c.melds[0].append(g)
            if op!='杠':c.banned=forbidden(g,offer)
            if c.check():continue
            yield ('大明杠' if op=='杠' else op),c,g,0

def own_kans(b):
    if b.left==0 or len(b.indicators)>=5 or b.banned or b.missing or len(b.hand)%3!=2 or sum(len(g)==4 for m in b.melds for g in m)>=4:return
    for i,n in enumerate(counts(b.hand)):
        if n==4:
            g=[t for t in b.hand if INDEX[t]==i]
            c=_remove(b,g);c.melds[0].append(g);c.ankans[0].append(g[0])
            if b.riichi[0]:
                if '杠' not in b.prompts or INDEX[b.hand[-1]]!=i:continue
                if waits(tuple(counts(c.hand)))!=waits(tuple(counts(b.hand[:-1]))):continue
            if not c.check():yield '暗杠',c,g,0
    if b.riichi[0]:return
    for k,g in enumerate(b.melds[0]):
        if kind(g)!='碰':continue
        t=next((t for t in b.hand if INDEX[t]==INDEX[g[0]]),None)
        if t is None:continue
        c=_remove(b,[t]);c.melds[0][k].append(t)
        if not c.check():yield '加杠',c,c.melds[0][k],0

def describe(c):
    op=c.get('action','切牌')
    discard=c.get('discard')
    after='切'+title(discard) if discard else ''
    if op=='切牌':return after
    if op=='待摸':return '待摸牌'
    if op=='跳过':return op
    return op+label(c.get('group',[]))+(' → '+after if after else '')
