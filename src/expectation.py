"""Two-draw reference enumeration and finite-wall strategic comparison."""
from functools import lru_cache
from dataclasses import replace
from math import comb
from engine import (TILES,INDEX,PLAYERS,waits,cuts,counts,score_win,bump,danger,dora,title)
from actions import reactions,own_kans,describe,abort_choice

@lru_cache(maxsize=4096)
def miss(n,a,k):
    """Probability that k samples without replacement miss a named subset."""
    if k<=0 or not a:return 1.
    if n<k or n-a<k:return 0.
    return comb(n-a,k)/comb(n,k)

@lru_cache(maxsize=20000)
def tail_weights(n,a,b,d,k,j):
    """Per-copy probabilities for the next ron and self-draw, after observing k misses of A.
    B is the current ron set. Split the n physical tiles into AB, B-A, A-B, neither.
    d=|B-A|. Integrate the hypergeometric number of B-A tiles lost in the k misses.
    j is the number of opponents' discards. No hand-constructed risk score enters here.
    """
    if k>n-a or n<=k:return (0.,)*6
    rem=n-k
    denom=comb(n-a,k)
    out=[0.]*6
    for x in range(max(0,k-(n-a-d)),min(k,d)+1):
        prob=comb(d,x)*comb(n-a-d,k-x)/denom
        left=b-x;u=(d-x)/d if d else 0
        other=n-a-d;v=(other-k+x)/other if other else 0
        survive=miss(rem,left,j)
        first=(1-survive)/left if left else 0.
        out[0]+=prob*first;out[1]+=prob*first*u
        if rem>j and survive:
            draw=prob*survive/(rem-j)
            not_b=(rem-left-j)/(rem-left) if rem>left else 0
            out[2]+=draw;out[3]+=draw*u
            out[4]+=draw*not_b;out[5]+=draw*not_b*v
    return tuple(out)

def inventory(b):
    """Keep the red five separate in the draw population."""
    out={}
    for row in b.stock():
        t=row['tile'];n=row['left']
        if n<=0:continue
        if t[0]=='5' and t[1]!='z' and ('0'+t[1]) not in b.visible():
            out['0'+t[1]]=1;n-=1
        if n:out[t]=n
    return out

def held(h,reds):
    keep=[]
    for i,n in enumerate(h):
        if not n:continue
        if i in reds:keep.append('0'+TILES[i][1]);n-=1
        keep.extend([TILES[i]]*n)
    return keep

def legal_wins(b,h,reds,shape,own,pop,rinshan=False,consumed=None):
    keep=held(h,reds)
    rows={};furi=not set(shape).isdisjoint(own)
    for i in shape:
        for t in ([TILES[i],'0'+TILES[i][1]] if i in (4,13,22) else [TILES[i]]):
            if pop.get(t,0)<=int(t==consumed):continue
            ts=score_win(b,keep,t,True,b.riichi[0],rinshan)
            ron=0 if furi or rinshan else score_win(b,keep,t,False,b.riichi[0])
            rows[t]=(ts,ron)
    return rows

def kan_mean(b,h,reds,win,tsumo,base,pop,draw=None,B=None,j=0):
    """Marginalize the new indicator. A tile cannot be both a draw and an indicator.
    The follow-up discard is evaluated before looking at the indicator."""
    keep=held(h,reds)
    total=counts(keep+[win]+sum(b.melds[0],[]))
    score={0:base};weights={}
    B=B or set()
    size=sum(pop[z]-(z==draw) for z in B)
    n=sum(pop.values())
    for ind,w in pop.items():
        left=w-(ind==win)-(ind==draw)
        if left<=0:continue
        if draw is not None and j:
            other=size-(ind in B)
            pw=tail_weights(n-2,0,other,other,0,j)
            left*=pw[(3 if win in B else 5) if tsumo else 1]
        if not left:continue
        add=total[INDEX[dora(ind)]]
        if add not in score:
            b1=replace(b,indicators=b.indicators+[ind])
            score[add]=score_win(b1,keep,win,tsumo,b.riichi[0],draw is None)
        weights[add]=weights.get(add,0)+left
    return sum(w*score[i] for i,w in weights.items())/sum(weights.values()) if weights else base

def sortkey(c):
    # The reference EV is preserved even when the policy uses a longer horizon.
    return (int(c['action']!='荣和'),-round(c.get('utility',c['ev']) or 0.,8),round(c['expected_shanten'],10),
            -round(c['ready2'],10),-round(c['win2'],10),-c['ukeire'],c['loss'],c['risk'])

def _wind_ties(mask,h,stock,draw,roles,dora_mask):
    """Filter only equal first-draw continuations, retaining legal alternatives."""
    winds=mask & (15<<27) & ~dora_mask
    if not winds or not winds & (winds-1):return mask
    singles=[i for i in range(27,31) if winds & (1<<i) and h[i]==1]
    for i in singles:
        left=stock[i]-int(draw==i)
        if left>=2 and roles[i-27] and any(roles[j-27]<roles[i-27] and
                stock[j]-int(draw==j)<=left for j in singles):
            mask &= ~(1<<i)
    return mask

def stage(b,pop,shapes,own,ron_model,pre,horizon,rinshan,hand,discard,op,group,risks):
    N=sum(pop.values())
    h=tuple(counts(hand));s,shape=waits(h)
    reds=frozenset(INDEX[x] for x in hand if x[0]=='0')
    idx=INDEX.get(discard,-1)
    river=own|{idx}
    furi=s==0 and not set(shape).isdisjoint(river)
    row=legal_wins(b,h,reds,shape,river,pop,rinshan) if s==0 and not b.missing else {}
    passed=op=='跳过' and b.incoming>0 and s==0 and INDEX[b.rivers[b.incoming][-1]] in shape
    A={t for t,(_,r) in row.items() if r} if ron_model and pre and not passed else set()
    a=sum(pop[t] for t in A)
    eff=[];n=points=rn=0
    for i in shape:
        if not shapes[i]:continue
        entry={'tile':TILES[i],'n':shapes[i]}
        if s==0 and not b.missing:
            ts=rs=0;entry['n']=0
            for t,(tv,rv) in row.items():
                if INDEX[t]!=i:continue
                if tv:entry['n']+=pop[t];points+=tv*pop[t];ts+=tv*pop[t]
                if rv:rn+=pop[t];rs+=rv*pop[t]
            entry.update(tsumo=round(ts/shapes[i]),ron=round(rs/shapes[i]))
        eff.append(entry);n+=entry['n']
    k=min(pre,horizon,N)
    ron1=1-miss(N,a,k)
    rev=ron1*sum(pop[t]*row[t][1] for t in A)/a if a else 0.
    pev=0.;pr=ron1;pt=0.;ready=ron1;expected=-ron1
    first=[0]*34 if s>=2 and horizon>=k+9 and not b.missing else None
    wind_ties=first is not None and horizon>=38 and not any(b.riichi)
    if wind_ties:
        roles=[int(w==b.seat)+int(w==b.round) for w in range(4)]
        dora_mask=sum(1<<i for i in {INDEX[dora(t)] for t in b.indicators})
    if horizon<=k:
        expected+=(1-ron1)*s
        if s==0:ready=1.
    else:
        # Discards ahead of the first draw are unknown draws from this very same stock.
        # Conditioning on the physical first draw makes A shrink by one if it was in A.
        j=min(3,max(0,horizon-k-1)) if ron_model else 0
        draw2=horizon>=k+5
        for t,num in pop.items():
            q=INDEX[t];a1=a-int(t in A)
            wt=num/N*miss(N-1,a1,k)
            if wt<=0:continue
            ts=row.get(t,(0,0))[0]
            if ts:
                if rinshan:ts=kan_mean(b,h,reds,t,True,ts,pop)
                pt+=wt;pev+=wt*ts;ready+=wt;expected-=wt;continue
            h14=bump(h,q,1)
            s14,choices=cuts(h14)
            if b.riichi[0]:choices=(q,)
            elif s14<0 or not choices:choices=tuple(i for i,c in enumerate(h14) if c)
            newreds=reds|{q} if t[0]=='0' else reds
            best=None;choice=None;optimal=0
            for cut in choices:
                h2=bump(h14,cut,-1);s2,w2=waits(h2)
                cp=cr=ct=cv=0.
                if s2==0 and not b.missing and (draw2 or j):
                    kept=newreds if h2[cut] else newreds-{cut}
                    vals=legal_wins(b,h2,kept,w2,river|{cut},pop,consumed=t)
                    B={z for z,(_,r) in vals.items() if r} if ron_model and not (passed and b.riichi[0]) else set()
                    size=sum(pop[z]-(z==t) for z in B)
                    d=sum(pop[z]-(z==t) for z in B-A)
                    w=tail_weights(N-1,a1,size,d,k,j)
                    for z,(vs,vr) in vals.items():
                        count=pop[z]-(z==t)
                        if count<=0:continue
                        if z in B:
                            if rinshan and j:vr=kan_mean(b,h2,kept,z,False,vr,pop,t,B,j)
                            p=count*w[int(z not in A)];cp+=p;cr+=p*vr
                        if draw2 and vs:
                            if rinshan:vs=kan_mean(b,h2,kept,z,True,vs,pop,t,B,j)
                            p=count*w[2+2*int(z not in B)+int(z not in A)]
                            ct+=p;cv+=p*vs
                progress=0.
                if draw2 and (s2>0 or b.missing):
                    available=sum(shapes[i]-int(i==q) for i in w2)
                    # The first k misses excluded A; other future draws are exchangeable.
                    if k:
                        common=sum(pop[z]-(z==t) for z in A if INDEX[z] in w2)
                        available-=(available-common)*k/max(1,N-1-a1)
                    progress=available/(N-1-k)
                ex=s2-progress-(cp+ct) if s2==0 else s2-progress
                rr=1. if not s2 else progress if s2==1 else 0.
                quality=(round(cr+cv,8),-round(ex,10),rr,cp+ct)
                if best is None or quality>best:
                    best=quality;choice=cp,cr,ct,cv,ex,rr;optimal=1<<cut
                elif quality==best:
                    optimal|=1<<cut
            if first is not None:
                first[q]=_wind_ties(optimal,h14,shapes,q,roles,dora_mask) if wind_ties else optimal
            cp,cr,ct,cv,ex,rr=choice
            pr+=wt*cp;rev+=wt*cr;pt+=wt*ct;pev+=wt*cv;expected+=wt*ex;ready+=wt*rr
    loss=int(bool(discard and discard[0]=='0'))+sum(INDEX[dora(t)]==idx for t in b.indicators)
    risk=risks[idx] if discard else []
    c=dict(action=op,group=group,discard=discard,shanten=s,ukeire=n,waits=eff,
        chance=n/N if horizon>k else 0.,win2=min(1.,pr+pt),tsumo2=pt,ron2=pr,ready2=min(1.,ready),
        expected_shanten=expected,progress=s-expected,ron=rn,furiten=furi,loss=loss,
        risk=max((x['index'] for x in risk),default=0),by_player=risk,
        value=round(points/n) if n and s==0 and not b.missing else None,
        ev=None if b.missing else pev+rev,ev_tsumo=pev,ev_ron=rev,
        rinshan=rinshan,draws=int(horizon>k)+int(horizon>=k+5))
    c['label']=describe(c)
    if first is not None:c['_first_masks']=first
    return c

def risk_weight(b,opponents):
    from defense import _flush
    turn=(70-b.left)/4 if b.left>=0 else max(len(r)+len(t) for r,t in zip(b.rivers,b.taken))
    # Smoothstep has zero slope at both ends. Keep the opening focused on EV.
    x=min(1.,max(0.,(turn-8)/6))
    ordinary=round(.01+.54*x*x*(3-2*x),4)
    risks={row.get('player'):row['deal_in'] for row in opponents}
    for p in range(1,4):
        # Genbutsu against the threatening player must not amplify the others.
        if opponents and not risks.get(p,0.):continue
        discards=b.rivers[p]+b.taken[p]
        if b.riichi[p] and not b.open_hand(p):
            # Manual riichi flags are explicit. A screen-only flag can come
            # from a transient bright patch before a player has even discarded.
            if not getattr(b,'_visual',False) or (discards and b.sticks>0):
                return .72
        if len(b.melds[p])<2 or risks.get(p,0.)<.03:continue
        # The UI's weak flush hint is also shown for a single call. Recheck
        # the underlying evidence before applying the defensive override.
        _,strength,_=_flush(b.melds[p],[INDEX[t] for t in discards if t in INDEX])
        if strength>=.78:return .72
    return ordinary

def local_adjustment(pos,c,stock,baseline,weight):
    """Compare legal cuts after the same call. Never compare raw widths
    across shanten levels. A valuable or defensive detour is still legal."""
    if not c['discard'] or c['shanten']<2 or baseline is None or weight>=.7:
        return 0.
    # These are utility preferences, separate from predicted cash payments.
    # Fade when the wall is short and changing the hand is unlikely.
    scale=min(1.,pos.left/32) if pos.left>=0 else 1.
    distance,after=baseline
    lag=max(0,c['shanten']-distance)
    slower=max(0.,c['expected_shanten']-after)
    cost=250*lag+500*slower
    # An isolated off-wind with known dead copies has no sequence or
    # yakuhai path. Keep value winds, pairs, dora and special hands eligible.
    i=INDEX[c['discard']]
    loose=(27<=i<31 and i-27 not in (pos.seat,pos.round)
           and pos.hand.count(c['discard'])==1 and not c['loss']
           and '国士无双' not in c['routes'] and '七对' not in c['routes'])
    release=(6+5*max(0,3-stock[i])) if loose and not lag else 0.
    return scale*(release-cost)


def wind_preference(states,stock):
    """Use live yakuhai as a tie breaker within comparable opening lines.

    Compare alternatives after the same call only. The adjustment is part
    of the policy score, never a fictitious payment in the raw points EV.
    """
    from engine import HONORS
    groups={}
    for pos,c in states:
        t=c['discard']
        if (not t or t[1]!='z' or c['loss'] or pos.hand.count(t)!=1
                or c['shanten']<1 or c.get('utility') is None or c['risk_weight']>.01
                or pos.riichi[0] or '国士无双' in c['routes'] or '七对' in c['routes']):
            continue
        w=INDEX[t]-27
        role=1 if w>=4 else int(w==pos.round)+int(w==pos.seat)
        groups.setdefault(id(pos),[]).append((role,stock[27+w],w,pos,c))
    for options in groups.values():
        for role,left,w,pos,c in sorted(options,key=lambda v:v[0]):
            if not role or left<2:continue
            others=[d for rank,n,_,_,d in options if rank<role and n<=left
                    and d['shanten']==c['shanten'] and d['ukeire']>=c['ukeire']
                    and d['expected_shanten']<=c['expected_shanten']+1e-9
                    and d['ev']+1e-6>=c['ev'] and d['win2']+1e-9>=c['win2']]
            if not others:continue
            better=max(others,key=lambda d:d['utility'])
            # A bounded indifference band accounts for rollout noise and
            # the omitted chance of calling the third copy after pairing.
            spread=sum(x.get('terminal',{}).get('se',0.)**2 for x in (c,better))**.5
            if c['utility']-better['utility']>min(80.,12.*role+2*spread):continue
            reason=('三元' if w>=4 else '连风' if role==2 else '自风' if w==pos.seat else '场风')+HONORS[w]
            c['wind_reason']=f"{reason}还剩 {left} 张未见，{better['label']}不损失进张"
            adjust=min(0.,better['utility']-c['utility']-role)
            c['wind_adjustment']=adjust
            c['shape_adjustment']+=adjust
            c['attack']+=adjust
            c['utility']+=adjust

def strategy(b,states,stock,report):
    from defense import expected_loss
    from gpu_tree import simulate
    from offense import project
    report['search']=simulate(b,states,stock)
    baselines={}
    for pos,c in states:
        c.update(project(pos,c,stock))
        if c['discard'] and c['projected_win'] and c['ukeire']:
            key=id(pos)
            baselines[key]=min(baselines.get(key,(99,99)),(c['shanten'],c['expected_shanten']))
    for pos,c in states:
        if c['long_ev'] is None:continue
        # One discard can pay multiple players. Discount the uncalibrated
        # marginal loss slightly, but respect a strong flush or riichi signal.
        loss=expected_loss(c['by_player'])
        if c['discard'] and c['discard'].startswith('0'):loss*=1.3
        weight=risk_weight(b,c['by_player'])
        stake=c.get('future_deposit',0.)
        if c['action']=='立直':
            # Recover the stick only when we win. Wins exclude our new stick.
            stake=1000*(1-c['projected_win'])
        # A small share of the exact kernel captures changes of wait and
        # unknown kan dora. Its horizon overlaps the strategic one.
        shape=local_adjustment(pos,c,stock,baselines.get(id(pos)),weight)
        # Reward an actual win rather than a bare tenpai without a yaku.
        win_preference=1000*c['projected_win'] if c['action']!='荣和' else 0.
        attack=.88*c['long_ev']+.12*c['ev']+win_preference+shape
        if c['action']=='荣和':attack=c['ev']
        # Exhaustive-draw tenpai payment share, ignoring special draws.
        draw_bonus=0.
        if 0<=b.left<=12 and c['action']!='荣和' and c['shanten']==0:
            draw_bonus=1000*(1-b.left/13)*(1-c['projected_win'])
        c.update(attack=attack,shape_adjustment=shape,win_preference=win_preference,
                 deal_loss=loss,risk_weight=weight,deposit=stake,draw_bonus=draw_bonus,
                 utility=attack+draw_bonus-weight*loss-stake)
    from speed_policy import apply
    apply(b,states,stock,report)
    wind_preference(states,stock)

def evaluate(b,style='攻守期望'):
    report={'stock':b.stock(),'options':[],'error':b.check(),'status':'','best':None,
            'notes':b.notes[:],'partial':bool(b.missing),'events':list(b.events),'style':style}
    if report['error']:return report
    pop=inventory(b);N=sum(pop.values());report['unseen']=N
    if N<9:report['error']='可见牌过多，暂不能计算';return report
    shapes=[q['left'] for q in report['stock']]
    ri=[danger(i,b,shapes) for i in range(34)]
    own={INDEX[t] for t in b.rivers[0]+b.taken[0]}
    horizon=b.left if b.left>=0 else 70
    ron_model=style!='自摸期望'
    full=len(b.hand)%3==2
    if b.missing:report['notes'].append('自家有未补全的副露，仅比较牌形与进张，点数暂缺')
    if full and not b.banned and not b.missing and cuts(tuple(counts(b.hand)))[0]==-1:
        pts=score_win(b,b.hand[:-1],b.hand[-1],True,b.riichi[0])
        if pts:
            report.update(status='可自摸 · 按末张为摸牌估算 '+str(pts)+' 点',win=pts);return report
    if b.left>=0 and b.left<8:report['endgame']=True
    strategic=style=='攻守期望'
    states=[]
    def analyze_state(c,op,group,discards,pre,rinshan=False):
        rows=[]
        for discard in discards:
            hand=c.hand[:]
            if discard:
                if INDEX[discard] in c.banned:continue
                hand.remove(discard)
            rows.append(stage(c,pop,shapes,own,ron_model,pre,horizon,rinshan,hand,discard,op,group,ri))
            states.append((c,rows[-1]))
        return sorted(rows,key=sortkey)
    prompt=b.incoming in (1,2,3)
    if prompt:
        p=b.incoming;offer=b.rivers[p][-1]
        report['status']=PLAYERS[p]+'打出'+title(offer)+' · 比较鸣牌与跳过'
        report['offer']=offer
        base=analyze_state(b,'跳过',[],[None],3-p)
        report['options']+=base
        actions=list(reactions(b))
        if not actions:report['notes'].append('未找到合法鸣牌，请核对来牌和座位')
    elif full:
        choices=[b.hand[-1]] if b.riichi[0] else list(dict.fromkeys(b.hand))
        report['options']=analyze_state(b,'切牌',[],choices,3)
        if (strategic and not b.riichi[0] and not b.open_hand() and not b.banned and not b.missing
                and (b.left>=4 or b.left<0) and (not b.scores or b.scores[0]>=1000)):
            tenpai=[c['discard'] for c in report['options'] if c['shanten']==0]
            if tenpai:
                declared=replace(b,riichi=[True,*b.riichi[1:]])
                report['options']+=analyze_state(declared,'立直',[],tenpai,3)
        if b.riichi[0]:report['status']='已立直 · 只考虑合法操作'
        actions=list(own_kans(b))
    else:
        report['status']='待摸牌 · 保留当前手牌'
        report['options']=analyze_state(b,'待摸',[],[None],0)
        actions=[]
    report['branches']=[]
    for op,c,g,pts in actions:
        if op=='荣和':
            v=dict(report['options'][0]);v.update(action=op,group=g,ev=float(pts),ev_ron=float(pts),ev_tsumo=0.,
                win2=1.,tsumo2=0.,ron2=1.,ready2=1.,expected_shanten=-1.,draws=0,waits=[],ukeire=0,chance=0.)
            v['label']=describe(v);rows=[v];states.append((c,v))
        elif op.endswith('杠'):
            rows=analyze_state(c,op,g,[None],0,True)
        else:rows=analyze_state(c,op,g,list(dict.fromkeys(c.hand)),3)
        if rows:
            report['branches'].append(dict(action=op,group=g,choices=rows))
    if strategic and not b.missing:
        strategy(b,states,shapes,report)
    for _,c in states:c.pop('_first_masks',None)
    for branch in report['branches']:
        branch['choices'].sort(key=sortkey)
        report['options'].append(branch['choices'][0])
    report['options'].sort(key=sortkey)
    if not report['options']:report['error']='没有合法弃牌，请校对鸣牌';return report
    report['best']=report['options'][0]
    abort=abort_choice(b)
    if abort is not None:
        report['notes'].insert(0,'九种九牌 · 建议流局' if abort else '跳过流局，保留国士或快速进张机会')
        report['opening_choice']='流局' if abort else '跳过'
    if strategic and not b.missing:
        report['status']=' · '.join(report['best']['routes'][:3]) or '计入役种、余巡与放铳风险'
    elif len(report['options'])>1 and not report['best']['ev'] and not b.missing:
        report['status']='两摸内均为 0 点 · 按期末平均向听排序'
    return report
