"""Recover the four meld strips independently, then reconcile them with the previous frame."""
from copy import deepcopy
from collections import Counter
from functools import lru_cache
import cv2
import numpy as np
from engine import valid_group,INDEX,PLAYERS,compact,title,counts
from actions import kind,label,forbidden,reactions
from table_targets import buttons,refresh_buttons

def partition(items):
    """Maximum valid cover by ordered groups of 3/4. Skips do not shift other groups."""
    @lru_cache(None)
    def scan(i,left):
        if i>=len(items) or not left:return (0,0,(),tuple(range(i,len(items))))
        a,b,parts,skip=scan(i+1,left)
        best=(a,b,parts,(i,)+skip)
        for length in (4,3):
            g=items[i:i+length]
            if len(g)!=length or not valid_group(g):continue
            n,k,rest,bad=scan(i+length,left-1)
            cand=(n+length,k+(length==4),((i,i+length),)+rest,bad)
            if cand[:2]>=best[:2]:best=cand
        return best
    _,_,parts,skips=scan(0,4)
    return [items[i:j] for i,j in parts],[items[i] for i in skips]

def read_melds(b,values):
    b._loose=[[] for _ in range(4)]
    for p in range(4):
        b.melds[p],b._loose[p]=partition(values[p])
    # A concealed kan shows two identical faces between backs. Require a spare
    # indicator as corroboration and a single matching pair, never guess its rank.
    spare=len(b.indicators)-1-sum(len(g)==4 for ms in b.melds for g in ms)
    pairs=[(p,x[0]) for p,x in enumerate(b._loose) if len(x)==2 and INDEX[x[0]]==INDEX[x[1]] and len(b.melds[p])<4]
    if len(pairs)==spare and spare>0:
        for p,t in pairs:
            if counts(b.visible())[INDEX[t]]!=0:continue
            g=b._loose[p]+[t if t[0]!='0' else '5'+t[1]]*2
            b.melds[p].append(g);b.ankans[p].append(g[0]);b._loose[p]=[]
            b.notes.append(PLAYERS[p]+'疑似暗杠'+title(t)+'，请核对')
    for p in range(4):
        if b._loose[p]:b.notes.append(PLAYERS[p]+'副露残缺 '+compact(b._loose[p])+'，暂按已确认牌计算')
        if b.riichi[p] and b.open_hand(p):
            b.riichi[p]=False;b.notes.append(PLAYERS[p]+'有明副露，忽略冲突的立直标识')
    needed=(14-len(b.hand))//3 if len(b.hand)%3==2 else (13-len(b.hand))//3
    if len(b.hand)%3 in (1,2) and needed>len(b.melds[0]):
        b.missing=needed-len(b.melds[0])

def reconcile_public(b):
    """Apply only to screenshots. Preserve the hand, reject impossible public
    observations, and show the uncertainty. Manual entries are always validated."""
    if len(b.hand)%3==0 or not b.hand or max(counts(b.hand))>4:return
    needed=(14-len(b.hand))//3
    if needed<0:return
    if len(b.melds[0])>needed:
        b.notes.append('识别到多余副露，按实际手牌数过滤')
        b.melds[0]=b.melds[0][:needed]
    b.missing=needed-len(b.melds[0])
    seen=counts(b.hand)
    reds=set(t for t in b.hand if t[0]=='0')
    def accept(group):
        extra=counts(group)
        if any(m+n>4 for m,n in zip(seen,extra)):return False
        for t in group:
            if t[0]=='0' and t in reds:b.notes.append('重复赤五待核，按普通五计')
        for i,t in enumerate(group):
            if t[0]=='0':
                if t in reds:group[i]='5'+t[1]
                else:reds.add(t)
            seen[INDEX[t]]+=1
        return True
    for p in range(4):
        keep=[]
        for g in b.melds[p]:
            if valid_group(g) and accept(g):keep.append(g)
            else:b.notes.append(PLAYERS[p]+'副露冲突，已排除该组')
        b.melds[p]=keep
        b.ankans[p]=[t for t in b.ankans[p] if any(len(g)==4 and t==g[0] for g in keep)]
    b.missing=needed-len(b.melds[0])
    for p,seq in enumerate([b.indicators]+b.rivers):
        keep=[]
        for j,t in enumerate(seq):
            temp=[t]
            if accept(temp):keep+=temp
            else:
                if p-1==b.incoming and j==len(seq)-1:b.incoming=-1;b.prompts=[]
                b.notes.append((PLAYERS[p-1] if p else '指示牌')+'出现第5张'+title(t)+'，已排除冲突牌')
        seq[:]=keep
    b.notes=list(dict.fromkeys(b.notes))

def find_prompt(a,b,regs):
    # Use the Skip banner AND the bright ring at a river's last tile. Neither a
    # stale transcript nor an arbitrary same-face tile can trigger a call.
    b._raw_buttons=buttons(a,len(b.hand)%3==2)
    b._prompt='跳过' in b._raw_buttons
    if not b._prompt:return
    b.prompts=[name for name in b._raw_buttons if name!='跳过']
    if len(b.hand)%3==2:
        return
    halos=[]
    for p in (1,2,3):
        boxes=sorted((k,box) for area,k,box,rot,side in regs if area==p)
        if not boxes or not b.rivers[p]:continue
        x,y,w,h=boxes[-1][1]
        crop=a[y-16:y+h+37,x-20:x+w+20]
        B,G,R=cv2.split(crop)
        lit=(G>213)&(cv2.subtract(G,B)>49)&(cv2.subtract(G,R)>19)
        lit[16:16+h,20:20+w]=False
        halos.append((int(lit.sum()),p))
    halos.sort(reverse=True)
    if halos and halos[0][0]>155 and (len(halos)==1 or halos[0][0]>1.2*halos[1][0]):
        b.incoming=halos[0][1]
    # Chi can only come from the player to the left. Other ambiguous calls
    # require the halo or a fresh river delta in Tracker, never a guessed seat.
    if b.incoming==-1 and '吃' in b.prompts and b.rivers[3]:
        b.incoming=3;b.notes.append('吃牌按钮推断来牌，核对上家最后一张')
    if b.incoming==-1:b.notes.append('操作提示被遮挡，可在校对中指定来牌')

def _key(g):return tuple(sorted(INDEX[x] for x in g))
def _delta(old,new):
    remaining=[_key(g) for g in old];added=[]
    for g in new:
        if _key(g) in remaining:remaining.remove(_key(g))
        else:added.append(g)
    return added,remaining
def _new_round(old,b):
    return ((old.seat!=b.seat and '自风待校对' not in old.notes+b.notes) or
        (old.round!=b.round and '场风待校对' not in old.notes+b.notes) or
        (old.kyoku and b.kyoku and old.kyoku!=b.kyoku) or
        (old.left>=0 and b.left>old.left+3) or
        (sum(map(len,b.rivers))<3 and sum(map(len,old.rivers))>=7 and b.left>=65) or
        (old.indicators and b.indicators and old.indicators[0]!=b.indicators[0] and b.left>60))

def own_river_size(b):
    """Expected visible self discards during a verified, ordinary discard turn.

    A chi/pon removes one discard and gives a turn without drawing. A kan
    consumes a replacement draw. Do not count called tiles in the rivers.
    """
    if (not getattr(b,'_visual',False) or not getattr(b,'_own_turn',False)
            or getattr(b,'_prompt',False) or getattr(b,'_raw_buttons',{})
            or b.incoming>=0 or b.riichi[0] or b.warnings or b.missing
            or not b.kyoku or b.left<0 or not b.indicators or len(b.hand)%3!=2
            or len(getattr(b,'_hand_points',()))!=len(b.hand) or b.check()
            or any(getattr(b,'_loose',()))):
        return None
    kans=sum(len(g)==4 for groups in b.melds for g in groups)
    return 70-b.left-kans-1-sum(map(len,b.rivers[1:]))


class Tracker:
    def __init__(self):
        self.prev=None
        self._short_own=None

    def _own_tail(self,old,b,added):
        """Keep transient occlusion recovery without perpetuating a phantom tile."""
        previous,self._short_own=self._short_own,None
        if not old or added or old.rivers[0]==b.rivers[0]:return False
        a,r=old.rivers[0],b.rivers[0]
        expected=own_river_size(b)
        if expected is None or expected<0:return False
        # The hand still contains the drawn tile. A brief extra rectangle
        # during the kan animation cannot be a new discard on this turn.
        if (len(a)==expected and r[:-1]==a and old.rivers[1:]==b.rivers[1:]
                and (old.left==b.left or any(e['player']==0 and e['op'] in ('加杠','暗杠')
                                            for e in b.events))):
            b.rivers[0]=list(a)
            b._river_recheck=True
            return False
        # Never discard called history, replace a face, or accept an
        # under-counted river just because one frame is missing a tile.
        if (len(r)!=expected or a[:-1]!=r or old.left!=b.left
                or old.hand!=b.hand or old.melds!=b.melds or old.rivers[1:]!=b.rivers[1:]
                or old.history[0] and old.history[0][-1][1]):
            return False
        key=(b.round,b.kyoku,b.honba,b.seat,b.left,tuple(b.hand),tuple(b.indicators),
             tuple(map(tuple,b.rivers)),tuple(tuple(map(tuple,ms)) for ms in b.melds))
        if previous==key:
            return True
        self._short_own=key
        b._river_recheck=True
        return False

    def update(self,b):
        old=self.prev
        if old and _new_round(old,b):old=None;self.prev=None
        if not old:self._short_own=None
        b._river_recheck=False
        b.history=[[(t,False) for t in r] for r in b.rivers]
        if old:
            if '场风待校对' in b.notes:b.round=old.round
            if '自风待校对' in b.notes:b.seat=old.seat
            b.taken=deepcopy(old.taken)
            # During a player's hand animation an established group cannot disappear.
            for p in range(4):
                current=[_key(g) for g in b.melds[p]]
                for g in old.melds[p]:
                    key=_key(g)
                    if key in current:current.remove(key);continue
                    if any(len(v)==4 and len(key)==3 and key[0]==key[-1]==v[0] for v in current):continue
                    if len(g)==4:
                        same=next((v for v in b.melds[p] if len(v)==3 and _key(v)==key[:3]),None)
                        if same:b.melds[p].remove(same)
                    if p==0 and not b.missing and len(b.melds[0])>=len(old.melds[0]):continue
                    if len(b.melds[p])>=4:continue
                    b.melds[p].append(list(g))
                    if p==0:b.missing=max(0,b.missing-1)
                    if g[0] in old.ankans[p] and g[0] not in b.ankans[p]:b.ankans[p].append(g[0])
                    b.notes.append(PLAYERS[p]+'沿用已确认副露')
            # Infer a just-taken meld only from a matching prompt, vanished tile
            # and hand difference. Never manufacture a meld from a short hand alone.
            if b.missing and old.incoming>0 and old.rivers[old.incoming] and len(b.rivers[old.incoming])<len(old.rivers[old.incoming]):
                poss=[]
                for op,c,g,_ in reactions(old):
                    if op=='荣和':continue
                    delta=Counter(c.hand)-Counter(b.hand)
                    if sum(delta.values())<=1 and sum((Counter(b.hand)-Counter(c.hand)).values())<=int(op.endswith('杠')):
                        poss.append(g)
                if len(poss)==1:
                    b.melds[0].append(poss[0]);b.missing-=1;b.notes.append('由手牌变化和来牌还原自家副露')
            added=[]
            for p in range(4):
                new,_=_delta(old.melds[p],b.melds[p])
                for g in new:
                    op=kind(g,b.ankans[p])
                    upgrade=len(g)==4 and any(_key(h)==_key(g)[:3] for h in old.melds[p])
                    if upgrade:op='加杠'
                    b.events.append({'player':p,'op':op,'tiles':g,'text':PLAYERS[p]+op+label(g)})
                    if op not in ('加杠','暗杠'):added.append((p,g))
            if getattr(b,'_prompt',False) and b.incoming<0 and len(b.hand)%3==1:
                changes=[p for p in (1,2,3) if len(b.rivers[p])==len(old.rivers[p])+1 and b.rivers[p][:-1]==old.rivers[p]]
                if len(changes)==1:b.incoming=changes[0]
                elif (getattr(old,'_prompt',False) and old.incoming in (1,2,3)
                      and b.rivers==old.rivers and b.hand==old.hand and b.left==old.left
                      and b.prompts==old.prompts and b.melds==old.melds):
                    # The glow can be missing for more than one video frame.
                    # Carry only the exact same prompt and river delta forward,
                    # otherwise the second confirmation would lose its source.
                    b.incoming=old.incoming
                if b.incoming>0:
                    b.notes=[n for n in b.notes if n!='操作提示被遮挡，可在校对中指定来牌']
            corrected=self._own_tail(old,b,added)
            for i in range(4):
                a=old.rivers[i];r=b.rivers[i];log=list(old.history[i])
                if i==0 and corrected:
                    if log:b.history[i]=log[:-1]
                    b.notes.append('自家牌河按余牌与连续画面校正')
                    continue
                if r[:len(a)]==a:
                    b.history[i]=log+[(t,False) for t in r[len(a):]]
                    continue
                if a and r[:len(a)-1]==a[:-1] and log and not log[-1][1]:
                    match=next(((p,g) for p,g in added if i!=p and a[-1] in g and (kind(g)!='吃' or (i+1)%4==p)),None)
                    if match:
                        p,g=match;added.remove(match)
                        b.taken[i].append(a[-1]);log[-1]=(a[-1],True)
                        b.history[i]=log+[(t,False) for t in r[len(a)-1:]]
                        if p==0 and len(g)==3 and len(b.hand)%3==2 and len(b.rivers[0])==len(old.rivers[0]):
                            b.banned=forbidden(g,a[-1])
                        continue
                if len(r)<len(a) and not added and b.left>=0 and b.left<=old.left and not getattr(b,'_prompt',False):
                    b.rivers[i]=list(a);b.history[i]=log
                    b.notes.append(PLAYERS[i]+'牌河受遮，沿用已确认弃牌')
                else:b.notes.append(PLAYERS[i]+'牌河变化，按本帧重新同步')
            if not b.events and b.hand==old.hand and b.rivers==old.rivers:
                b.events=old.events[:];b.banned=old.banned[:]
            if not b.banned and len(b.hand)%3==2 and old.banned and Counter(old.hand)==Counter(b.hand):b.banned=old.banned[:]
        if b.check() and getattr(b,'_visual',False):reconcile_public(b)
        b.notes=list(dict.fromkeys(b.notes))
        if not b.check() and not b.warnings:
            if getattr(b,'_candidate_points',None):refresh_buttons(b)
            self.prev=deepcopy(b)
        return b
