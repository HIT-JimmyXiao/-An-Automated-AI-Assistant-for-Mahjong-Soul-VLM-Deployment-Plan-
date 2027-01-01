"""Client-area capture, perspective-aware segmentation and local tile classification."""
import os,ctypes as C
from ctypes import wintypes as W
import json
import numpy as np
import cv2
from engine import Board,valid_group,INDEX,PLAYERS,compact,counts
from melds import Tracker,read_melds,find_prompt,reconcile_public
from table_targets import attach,own_turn

from paths import ROOT, MODEL, cuda_dirs
cv2.setNumThreads(2)
class WaitForTable(Exception):pass

def dpi():
    try:C.windll.user32.SetProcessDpiAwarenessContext(C.c_void_p(-4))
    except Exception:pass

def web_viewport(img):
    """Locate a centered WebGL canvas, keeping the physical client origin.

    Windows Snap can make the client taller than it is wide. The web player
    fits a 16:9 canvas inside it with two dark patterned bands. Keep both
    margins equal even when the theoretical canvas height is odd, so that
    the camera center and the UI remain on the same scanlines.
    """
    h,w=img.shape[:2]
    dx=max(0,(w-round(h*16/9))//2) if w>2.45*h else 0
    dy=max(0,(h-round(w*9/16))//2)
    pad=max(dx,dy)
    if pad>=5:
        # Check both bands. Do not reinterpret a full portrait page as
        # a playable table just because a 16:9 region can be cut from it.
        rows=img if dy else img.transpose(1,0,2)
        stride=max(1,(pad-2)//20)
        def dark(band):
            sample=band[::stride,::8]
            return (sample.max(2)<62).mean()>.98
        if dark(rows[:pad-2]) and dark(rows[-pad+2:]):
            view=img[dy:h-dy,dx:w-dx]
            if (view[::12,::12].max(2)>62).mean()>.025:
                return view,(dx,dy)
    if w/h<1.42 or w/h>2.45:
        raise WaitForTable('等待居中的游戏画面 · 窗口留边尚未稳定')
    return img,(0,0)

class Capture:
    def __init__(self):
        from mss import mss
        self.s=mss()
        self.hwnd=self.rect=None
        self.offset=(0,0)
    def close(self):self.s.close()
    def frame(self):
        self.hwnd=self.rect=None
        self.offset=(0,0)
        u=C.windll.user32
        u.FindWindowW.restype=W.HWND
        u.WindowFromPoint.argtypes=[W.POINT];u.WindowFromPoint.restype=W.HWND
        u.GetAncestor.argtypes=[W.HWND,W.UINT];u.GetAncestor.restype=W.HWND
        from table_link import table_id,TITLE
        ident=table_id()
        self.web=bool(ident)
        windows=[]
        names=(TITLE,) if ident else (() if getattr(self,'require_table',False) else ('雀魂麻將','雀魂麻将','Mahjong Soul','雀魂 -じゃんたま-','雀魂'))
        for name in names:
            h=ident[0] if ident else u.FindWindowW(None,name)
            if not h or not u.IsWindowVisible(h) or u.IsIconic(h):continue
            r=W.RECT();p=W.POINT()
            u.GetClientRect(h,C.byref(r));u.ClientToScreen(h,C.byref(p))
            if r.right>=930 and r.bottom>=500:windows.append((p.x,p.y,r.right,r.bottom,h))
        if not windows:
            if ident and u.IsIconic(W.HWND(ident[0])):
                raise WaitForTable('牌桌已最小化 · 点「转到后台」可在屏幕外继续')
            if ident:raise WaitForTable('等待独立牌桌 · 请将牌桌放大至至少 930 × 500')
            if getattr(self,'require_table',False):raise WaitForTable('等待独立牌桌 · 请点「打开独立牌桌」')
            raise WaitForTable('等待雀魂窗口 · 请让左屏牌桌保持可见')
        x,y,w,h,hwnd=min(windows)
        if ident:
            from background import surface
            try:img=surface(hwnd,w,h)
            except OSError as e:raise WaitForTable(str(e))
            if img[::24,::24].std()<4:raise WaitForTable('独立牌桌画面空白，等待渲染')
            img,self.offset=web_viewport(img)
            self.hwnd=hwnd
            self.client_key=ident
            self.rect=(x,y,w,h)
            return img
        for rx,ry in ((.5,.385),(.53,.91),(.4,.41),(.6,.41)):
            root=u.GetAncestor(u.WindowFromPoint(W.POINT(x+int(w*rx),y+int(h*ry))),2)
            if root!=hwnd:raise WaitForTable('牌桌被遮住 · 请移开正中或手牌上的窗口')
        img=np.asarray(self.s.grab(dict(left=x,top=y,width=w,height=h)))
        self.hwnd=hwnd
        self.client_key=(hwnd,)
        self.rect=(x,y,w,h)
        return cv2.cvtColor(img,cv2.COLOR_BGRA2BGR)

DIGITS=np.array([[int(i) for i in v] for v in (
'001111100011111110111000111110000011110000011110000011111000011011100110001111100',
'000001111011111111111111111000001111000001110000001110000001110000001111000001111',
'001111100011111111111000011110000111000001110000111100001110000011000000111111111',
'001111100111111111110000111000000110000011110000000111110000011111000111011111110',
'000001100000011100000111100001101100011001100110001100111111111000001110000001100',
'011111110111111110110000000111111110111000111000000011110000011011111110001111000',
'001111100011111111011000011111111100111101111111000011110000011011000111001111110',
'111111111111111111000000110000001110000001100000011000000011000000110000001110000',
'001111100011111110111000110011000110011111110111000110110000011111000111011111110',
'001111100011111110110000011110000011111000111001111111000000011011000110001111100')],np.uint8)
def left_count(a, *, chroma=65, light=98):
    digits=[]
    for l in (1270,1300):
        b,g,r=cv2.split(a[542:579,l:l+30])
        mask=((cv2.subtract(b,r)>chroma)&(g>light)).astype('uint8')
        x,y,w,h=cv2.boundingRect(mask)
        if h<15 or h>32 or w<7:return -1
        sig=(cv2.resize(mask[y:y+h,x:x+w]*255,(9,9),interpolation=cv2.INTER_AREA)>95).flatten()
        err=np.sum(DIGITS!=sig,axis=1)
        if err.min()>15:return -1
        digits.append(int(err.argmin()))
    v=digits[0]*10+digits[1]
    return v if v<=70 else -1

def normalized(a):
    # Keep the vertical camera FoV. Side UI and hand are anchored to the canvas.
    h,w=a.shape[:2]
    # Match the light Windows title strip and the taskbar in whole-monitor screenshots.
    # In an actual client capture both strips are absent.
    def strip(v):
        edge=v[:int(h*.055),w//10:3*w//4:8]
        # An ordinary client has no taskbar or title strip. The first
        # non-neutral row already decides the answer for that case.
        def light(rows):
            low=rows.min(2)
            return (low>194)&(rows.max(2)-low<22)
        if not len(edge) or light(edge[:1]).mean()<.65:return 0
        neutral=light(edge)
        rows=np.flatnonzero(neutral.mean(axis=1)<.65)
        return int(rows[0]) if len(rows) else 0
    top=strip(a);bottom=strip(a[::-1])
    if 12<=top<=h*.05:
        a=a[top:h-bottom if bottom>=16 else h];h=a.shape[0]
    if w/h<1.42 or w/h>2.45:
        a,_=web_viewport(a)
        h,w=a.shape[:2]
    k=1369/h;out=a if h==1369 else cv2.resize(a,(round(k*w),1369))
    offset=(out.shape[1]-2560)//2
    if offset<0:out=cv2.copyMakeBorder(out,0,0,-offset,-offset+1,cv2.BORDER_CONSTANT)
    if offset>0:out=out[:,offset:]
    return out[:,:2560],-offset

ROUND_DIGITS=np.array([[int(c) for c in t] for t in (
    '001111111011111111000111111000111110001111100001111100011111000111110000011100000',
    '001111110011110111000001110000011100000111000001110000011000000111111111111111100',
    '001111111011111111000001111000111100001111110000000111000011110111111100111100000',
    '000110010001110111001100110011101110111011110111111111000011000000111000000110000')],np.uint8)
def read_scores(a):
    values=[]
    for x,y,w,h,rot in ((1201,579,157,57,0),(1355,450,75,167,-1),(1200,435,159,56,2),(1130,452,73,159,1)):
        blue,green,red=cv2.split(np.ascontiguousarray(np.rot90(a[y:y+h,x:x+w],rot)))
        mask=((red>164)&(green>105)&(cv2.subtract(red,blue)>61)).astype('uint8')
        regs=sorted((x,y,w,h) for x,y,w,h,n in cv2.connectedComponentsWithStats(mask)[2][1:] if n>40 and 6<=w<=24 and 16<=h<=39)
        if len(regs) not in range(3,7):return []
        v=0
        for x,y,w,h in regs:
            s=(cv2.resize(mask[y:y+h,x:x+w]*255,(9,9),interpolation=cv2.INTER_AREA)>95).flatten()
            err=np.sum(DIGITS!=s,axis=1)
            if err.min()>21:return []
            v=v*10+int(err.argmin())
        if v%100:return []
        values.append(v)
    # Only publish plausible 25,000-point starts, allowing sticks on the table.
    return values if 88000<=sum(values)<=100000 and sum(values)%1000==0 else []

COUNTER=np.array([[int(c) for c in t] for t in (
    '000011100000111111001110011011100111111000111111001110110011100111111100011110000',
    '001111110011111111000111110000111110001111100011111100011111000111110000011110000',
    '000111100011111110000001110000011100000111000001110000011100000111111111110111100')],np.uint8)

def read_counters(a,edge,b):
    def digit(l):
        m=(a[165:231,l:l+54].min(2)>183).astype('uint8')
        x,y,w,h=cv2.boundingRect(m)
        if not (12<=w<=35 and 31<=h<=48):return -1
        sig=(cv2.resize(m[y:y+h,x:x+w]*255,(9,9),interpolation=cv2.INTER_AREA)>110).flatten()
        errors=np.sum(COUNTER!=sig,axis=1)
        return int(errors.argmin()) if errors.min()<=10 else -1
    if edge+136<0:return
    sticks=digit(edge+136);honba=digit(edge+310)
    b.sticks=max(0,sticks if sticks>=0 else ((100000-sum(b.scores))//1000 if b.scores else 0))
    b.honba=max(0,honba)
    if honba<0:b.notes.append('本场未确认，未计加点')
    if sticks<0 and not b.scores:b.notes.append('供托未确认，未计加点')

# White glyphs on the lower-left (our own) seat marker. When the red dealer
# light is temporarily obscured this supplies independent evidence for seat.
SEAT_GLYPHS = np.array([[int(c) for c in t] for t in (
    '000000000000000000000000000111111100001111000000000011111100001110110100001011111100001001111100001111101100001001011100000000001100000000000000',
    '000000000000000000011100001111111100000011110000000011111100001111110100001110111100001110001100001111111100001111111100000000000000000000000000',
    '000000000000000000000000000010110100000110111100001110111000001110110000000111110000000110110100000110110110001100111100000000000000000000000000',
)], dtype=np.uint8)

def read_center(a,b,*,chroma=65,dim=0):
    b.left=left_count(a,chroma=chroma,light=98-dim)
    b.scores=read_scores(a)
    blue,green,red=cv2.split(a[492:537,1268:1296])
    m=((cv2.subtract(blue,red)>chroma)&(green>95-dim)).astype('uint8')
    x,y,w,h=cv2.boundingRect(m)
    if h>=18 and w>5:
        sig=(cv2.resize(m[y:y+h,x:x+w]*255,(9,9),interpolation=cv2.INTER_AREA)>95).flatten()
        err=np.sum(ROUND_DIGITS!=sig,axis=1)
        if err.min()<16:b.kyoku=1+int(err.argmin())
    reds=[]
    for x,y in ((1105,644),(1120,426),(1440,426),(1452,644)):
        roi=a[y-17:y+17,x-29:x+29]
        reds.append(np.mean(cv2.inRange(roi,(0,0,100),(105,100,255))))
    seat_mask=(a[631:674,1071:1142].min(2)>110).astype('uint8')
    sig=(cv2.resize(seat_mask*255,(12,12),interpolation=cv2.INTER_AREA)>108).flatten()
    err=np.sum(SEAT_GLYPHS!=sig,axis=1)
    glyph_seat=1+int(err.argmin()) if err.min()<=9 and np.sort(err)[1]-err.min()>=5 else -1
    if max(reds)>50 and sorted(reds)[-2]<32:
        b.seat=int(np.argmax(reds))
        if glyph_seat>=0 and b.seat!=glyph_seat:b.warnings.append('自风待校对')
    elif glyph_seat>=0:b.seat=glyph_seat
    else:b.warnings.append('自风待校对')
    for i,(x,y,vert) in enumerate(((1280,637,False),(1458,540,True),(1280,415,False),(1102,540,True))):
        dx,dy=(18,54) if vert else (56,13)
        b.riichi[i]=float((a[y-dy:y+dy,x-dx:x+dx].min(2)>185).mean())>.29
    # East round glyph has a central vertical stroke across both halves.
    blue,green,red=cv2.split(a[495:531,1226:1269])
    glyph=((cv2.subtract(blue,red)>chroma)&(green>90-dim)).astype('uint8')
    x,y,w,h=cv2.boundingRect(glyph)
    if w<18 or h<20:b.warnings.append('场风待校对')
    else:
        s=cv2.resize(glyph[y:y+h,x:x+w]*255,(12,12),interpolation=cv2.INTER_AREA)>100
        east=np.array(list("000001100000000111111110011111111110001111111110011111111110011111111110011111111110001111111100001111101100001101101110111011100111000001100011"))=='1'
        south=np.array(list("000001000000001111111111111111110001000111111100000111111110111110110111110111110111110111100111110011111111111111100111110001111111010001000111"))=='1'
        de=int(np.count_nonzero(s.flatten()!=east));ds=int(np.count_nonzero(s.flatten()!=south))
        if ds+4<de and ds<=22:b.round=1
        elif de>20 or de+4>=ds:b.warnings.append('场风待校对')

def _recheck_call_center(a,b,expected):
    """Compressed cyan digits can fade during a pending chi or pon.

    Never infer an unseen wall count. Require two new pixel reads to agree
    with the call and with every field that was already legible.
    """
    if (expected is None or not expected.banned or not own_turn(a)
            or (b.left>=0 and b.kyoku and not b.warnings)
            or b.seat!=expected.seat or b.honba!=expected.honba
            or (b.left>=0 and b.left!=expected.left)
            or (b.kyoku and b.kyoku!=expected.kyoku)
            or set(b.warnings)-{'场风待校对'}
            or ('场风待校对' not in b.warnings and b.round!=expected.round)):
        return
    for chroma, dim in ((25,15),(22,17)):
        check=Board()
        read_center(a,check,chroma=chroma,dim=dim)
        if (check.warnings or check.left<0 or not check.kyoku or
                (check.left,check.round,check.kyoku,check.seat)!=
                (expected.left,expected.round,expected.kyoku,expected.seat)):
            return
    b.left,b.round,b.kyoku=check.left,check.round,check.kyoku
    if '场风待校对' in b.warnings:b.warnings.remove('场风待校对')


def regions(a,edge):
    blue,green,red=cv2.split(a)
    mi=cv2.min(blue,cv2.min(green,red));ma=cv2.max(blue,cv2.max(green,red))
    # OpenCV combines the same threshold tests without allocating a full-size
    # NumPy boolean array for every comparison. Keep the original 0/1 counts.
    pale=cv2.bitwise_and(cv2.inRange(mi,173,255),cv2.inRange(cv2.subtract(ma,mi),0,43))
    lit=cv2.bitwise_and(cv2.inRange(a,(191,161,117),(255,255,160)),cv2.inRange(cv2.subtract(blue,red),53,255))
    mask=cv2.bitwise_or(pale,lit)
    mask &= 1
    stats=cv2.connectedComponentsWithStats(mask)[2]
    regs=[]
    candidates=stats.tolist()
    for x,y,w,h,n in stats.tolist():
        # The green pulse of a callable discard can fuse two columns. Split
        # at the trough between the faces before looking for the latest tile.
        if 340<y<650 and 34<=h<79 and 164<=w<=322 and (x>=1485 or x+w<=1060):
            parts=round(w/(89+(y-355)*.035))
            if parts not in (2,3):continue
            profile=mask[y:y+h,x:x+w].sum(axis=0)
            cuts=[0]
            for i in range(1,parts):
                c=round(i*w/parts)
                cuts.append(c-7+int(np.argmin(profile[c-7:c+8])))
            cuts.append(w)
            for l,r in zip(cuts,cuts[1:]):candidates.append((x+l,y,r-l,h,int(profile[l:r].sum())))
    for x,y,w,h,n in candidates:
        if w<42 or h<32 or w>190 or h>224 or n<1250:continue
        if n/(w*h)<.34:
            # A blue-highlighted side discard loses some edge pixels
            # after scaling. Still require a complete, dense blue face.
            if not (350<y<645 and (x+w<=1060 or x>=1485)
                    and 78<=w<=112 and 38<=h<=70 and n/(w*h)>=.30
                    and cv2.countNonZero(lit[y:y+h,x:x+w])>.29*w*h):continue
        cx=x+w/2;cy=y+h/2;d=abs(cx-1280);xx=cx-edge
        area=None;rot=0;side=False
        if 1090<=y<=1209 and 87<=w<=137 and 140<=h<=211 and 165<cx<2330:
            area='hand';order=cx
        elif 35<y<85 and 52<=w<=80 and 75<=h<=117 and 30<=xx<=403:
            area='dora';order=cx
        elif 146<cy<380 and d<289 and 49<=w<=105 and 34<=h<=85:
            area=2;order=(round((307-y)/55),-cx);side=w>79;rot=2 if not side else -1
        elif 688<cy<1060 and d<345 and 56<=w<=135 and 49<=h<=126:
            area=0;order=(round((y-690)/90),cx);side=w>91+(y-690)*.045 and w>h*1.15;rot=0 if not side else 1
        elif 355<cy<689 and 235<d<596 and 57<=w<=115 and 35<=h<=88:
            area=3 if cx<1280 else 1
            order=(round((d/(1+.00036*(cy-390))-280)/92),cy if area==3 else -cy)
            side=w<81;rot=(1 if area==3 else -1) if not side else 0
        elif 21<=y<=82 and 430<cx<1635 and 48<=w<=99 and 35<=h<=78:
            area='m2';order=cx;rot=2 if w<77 else -1
        # The right member of the left player's stacked kan is 74–77
        # pixels from the strip center at 720p. Preserve the narrower
        # boundary elsewhere so table decorations cannot become melds.
        elif (340<cy<1220 and 70<cx<475 and 70<=w<=157 and 43<=h<=139
              and abs(cx-(530-.27*cy))<(83 if cy>1090 and .83<w/h<1.22 else 75)):
            area='m3';order=-cy;rot=1 if w/h>1.35 else 0
        elif 62<cy<805 and 1920<cx<2330 and 52<=w<=122 and 32<=h<=96 and abs(cx-(1990+.31*cy))<78:
            area='m1';order=cy;rot=-1 if w/h>1.33 else 2
        elif 1105<y<1250 and 820<cx<2490 and 59<=w<=152 and 54<h<140 and (y>1180 or w>h*1.12):
            area='m0';order=-cx;rot=0 if w/h<1.08 else 1
        if area is not None:regs.append((area,order,(x,y,w,h),rot,side))
    return regs

def _dim_after_call(a,b,regs,expected):
    """Look for dark, unplayable faces only in a pending chi/pon hand.

    Do not infer faces from a gap. Each missing slot must have its own
    connected face, and its pixels go through the ordinary classifier.
    """
    if (expected is None or not expected.banned or expected.missing
            or not expected.melds[0] or expected.check() or expected.riichi[0]
            or b.warnings or not b.kyoku or b.left<0 or not own_turn(a)
            or (b.round,b.kyoku,b.honba,b.seat,b.left)!=
               (expected.round,expected.kyoku,expected.honba,expected.seat,expected.left)):
        return []
    bright=[v[1] for v in regs if v[0]=='hand']
    blocked={i for i,t in enumerate(expected.hand) if INDEX[t] in expected.banned}
    if not bright or len(bright)+len(blocked)!=len(expected.hand) or not blocked:
        return []
    band=a[1150:1369]
    low=band.min(axis=2);high=band.max(axis=2)
    # At half scale the grey bevel can merge the dim slot with adjacent
    # tiles. The retry has a known hand layout, so isolate its neutral face.
    if getattr(expected,'_retry_slot',None) is not None:
        mask=((low>=104)&(high<164)&(high-low<18)).astype(np.uint8)
    else:
        mask=((low>=100)&(high<173)&(high-low<27)).astype(np.uint8)
    dim=[]
    for x,y,w,h,n in cv2.connectedComponentsWithStats(mask)[2][1:].tolist():
        cx=x+w/2
        if (94<=w<=132 and 143<=h<=197 and y<=48 and n>=.40*w*h
                and 165<cx<2330 and all(abs(cx-p)>90 for p in bright)):
            dim.append(('hand',cx,(x,y+1150,w,h),0,False))
    centers=sorted(bright+[v[1] for v in dim])
    if (len(centers)!=len(expected.hand)
            or any(not 105<=q-p<=137 for p,q in zip(centers,centers[1:]))
            or {centers.index(v[1]) for v in dim}!=blocked):
        return []
    return dim


def _post_call_matches(b,expected):
    # Called tiles may be sideways and groups are displayed right to left.
    def groups(board):
        return sorted(sorted(g) for g in board.melds[0])
    return (not b.missing and not b.warnings and not b.check()
            and not b._raw_buttons and not b.riichi[0] and not b._loose[0]
            and b.hand==expected.hand and groups(b)==groups(expected)
            and b.indicators==expected.indicators and b.rivers==expected.rivers
            and (b.round,b.kyoku,b.honba,b.seat,b.left)==
                (expected.round,expected.kyoku,expected.honba,expected.seat,expected.left))


def _recheck_opponent_faces(a,regs,results,expected,predict):
    """Re-read uncertain, conflicting river tiles using two padded views."""
    if getattr(expected,'_retry_slot',None) is None:return
    candidates=[]
    crops=[]
    for side in (1,2,3):
        indices=sorted((i for i,v in enumerate(regs) if v[0]==side),key=lambda i:regs[i][1])
        if len(indices)!=len(expected.rivers[side]):continue
        for i,old in zip(indices,expected.rivers[side]):
            tile,p=results[i]
            if p>=(.78 if side==2 else .58) or tile==old:continue
            x,y,w,h=regs[i][2]
            face=a[y-1:y+h+1,x-1:x+w+1]
            candidates.append((i,old))
            crops.extend((np.rot90(face),np.rot90(face,-1)))
    if not crops or len(crops)>4:return
    votes=predict(crops)
    for j,(i,old) in enumerate(candidates):
        (u,p),(v,q)=votes[2*j:2*j+2]
        # Both crosswise readings of a foreshortened opposite tile
        # must independently support the earlier full-frame detection.
        reliable=(min(p,q)>=.60 if regs[i][0]==2 else
                  min(p,q)>.45 and max(p,q)>results[i][1]+.10)
        if u==v==old and reliable:
            results[i]=(u,min(p,q))


def _retry_call_wait(src,a,edge,b,expected,details):
    """Verify a partly hidden river before applying the post-call ban.

    Recovery is scoped to the same raised tile, never a new decision. Keep
    the raw visible slots so the final dispatch can audit them again.
    """
    from table_targets import _covered_wait
    slot=getattr(expected,'_retry_slot',None)
    if (slot is None or not 0<=slot<len(b.hand) or not expected.banned
            or not getattr(expected,'_hand_points',()) or b._raw_buttons
            or (b.round,b.kyoku,b.honba,b.seat,b.left)!=
               (expected.round,expected.kyoku,expected.honba,expected.seat,expected.left)):
        return False
    attach(src,a,edge,b,details)
    if not b._hand_points or not _covered_wait(src,expected,b,slot):
        return False
    b.rivers[0]=list(expected.rivers[0])
    b._covered_slot=slot
    return _post_call_matches(b,expected)


def map_label(x):
    if x[0].isdigit():return x[0]+dict(n='m',p='p',b='s')[x[1]]
    return dict(ew='1z',sw='2z',ww='3z',nw='4z',wd='5z',gd='6z',rd='7z')[x]
def red_five(t,crop):
    if t not in ('5m','5s','5p'):return t
    a=cv2.resize(crop,(44,62))[5:56,5:39]
    if t=='5m':a=a[:23]
    b,g,r=cv2.split(a)
    scarlet=(cv2.subtract(r,g)>46)&(cv2.subtract(r,b)>42)&(r>117)
    ink=(g<142)&(b<165)&(r<145)
    if scarlet.mean()>.043 and scarlet.sum()>ink.sum()*.92:return '0'+t[1]
    return t

class Model:
    def __init__(self,cpu=False):
        if not all((MODEL/name).is_file() for name in ('model.onnx','config.json')):
            raise FileNotFoundError('Missing tile classifier. Run python tools/prepare_model.py')
        import onnxruntime as ort
        o=ort.SessionOptions();o.intra_op_num_threads=4;o.inter_op_num_threads=1
        o.enable_mem_pattern=False;o.log_severity_level=3
        o.add_session_config_entry('session.intra_op.allow_spinning','0')
        providers=['CPUExecutionProvider']
        if not cpu and 'CUDAExecutionProvider' in ort.get_available_providers():
            if os.name=='nt':
                dirs=cuda_dirs()
                self.dll=[os.add_dll_directory(str(p)) for p in dirs]
                # ORT's provider loader can bypass AddDllDirectory. Preload
                # bundled CUDA/cuDNN without changing the process-wide PATH.
                if hasattr(ort,'preload_dlls'):
                    bundle=next((str(p) for p in dirs if (p/'cudnn64_9.dll').is_file()
                                 and (p/'cublasLt64_12.dll').is_file()),None)
                    try:ort.preload_dlls(directory=bundle)
                    except (OSError,RuntimeError):pass
            providers.insert(0,'CUDAExecutionProvider')
        self.session=ort.InferenceSession(str(MODEL/'model.onnx'),sess_options=o,providers=providers)
        self.device='CUDA' if 'CUDAExecutionProvider' in self.session.get_providers() else 'CPU'
        conf=json.loads((MODEL/'config.json').read_text('utf-8'))['id2label']
        self.labels=[map_label(conf[str(i)]) for i in range(34)]
        self.cache=[]
        self._exact={}
    def predict(self,patches):
        # Only a pixel-identical tile may bypass matching. No board, hand
        # position or action is ever cached: every frame is re-segmented.
        result=[None]*len(patches);todo=[];thumbs={};keys={};pending={};duplicates=[]
        profiles=None
        for i,crop in enumerate(patches):
            key=(crop.shape,np.ascontiguousarray(crop).tobytes())
            if key in self._exact:
                result[i]=self._exact[key]
                continue
            if key in pending:
                duplicates.append((i,pending[key]))
                continue
            pending[key]=i
            thumb=cv2.resize(crop,(26,38),interpolation=cv2.INTER_AREA)
            if self.cache:
                # Four equal blocks, each with three rounded channel means.
                # Jensen's inequality bounds the coarse mean absolute error by
                # the full error + 1 for rounding. The original 3.25-pixel test
                # and newest-first match order remain the final authority.
                if profiles is None:
                    profiles=np.stack([v[2] for v in self.cache]).astype(np.int16)
                signature=cv2.resize(thumb,(2,2),interpolation=cv2.INTER_AREA).ravel()
                candidates=np.flatnonzero(np.abs(profiles-signature).sum(axis=1)<=4.25*12)
                for j in candidates:
                    sample,p,_=self.cache[j]
                    if cv2.norm(thumb,sample,cv2.NORM_L1)<3.25*thumb.size:
                        result[i]=p
                        break
            if result[i] is None:
                todo.append(i);thumbs[i]=thumb;keys[i]=key
        self.number=len(todo)
        for start in range(0,len(todo),8):
            batch=todo[start:start+8]
            x=np.stack([cv2.resize(patches[i],(224,224))[:,:,::-1] for i in batch]).transpose(0,3,1,2)
            x=np.ascontiguousarray(x,dtype=np.float32)/127.5-1
            y=self.session.run(None,{'pixel_values':x})[0]
            probs=np.exp(y-y.max(axis=1,keepdims=True));probs/=probs.sum(axis=1,keepdims=True)
            for i,p in zip(batch,probs):
                j=int(p.argmax());result[i]=(red_five(self.labels[j],patches[i]),float(p[j]))
                signature=cv2.resize(thumbs[i],(2,2),interpolation=cv2.INTER_AREA).ravel()
                self.cache.insert(0,(thumbs[i],result[i],signature))
                self._exact[keys[i]]=result[i]
        for dest,source in duplicates:result[dest]=result[source]
        self.cache=self.cache[:156]
        while len(self._exact)>192:self._exact.pop(next(iter(self._exact)))
        return result
    def read(self,src,web=False,*,post_call=None):
        a,edge=normalized(src)
        # Web client letterboxes the 16:9 HUD while the camera remains centered.
        hud=max(edge,63) if web else edge
        b=Board();b._visual=True;read_center(a,b);read_counters(a,hud,b)
        if post_call is not None:_recheck_call_center(a,b,post_call)
        regs=regions(a,hud)
        dim=_dim_after_call(a,b,regs,post_call)
        regs.extend(dim)
        n_hand=sum(v[0]=='hand' for v in regs)
        if not n_hand:raise WaitForTable('未看到手牌 · 等待发牌或动画结束')
        if n_hand%3==0 or n_hand>14 or (b.left>=69 and n_hand<13 and not any(v[0]=='m0' for v in regs)):
            raise WaitForTable('手牌未稳定 · 等待发牌或动画结束')
        patches=[]
        for area,order,(x,y,w,h),rot,side in regs:
            crop=a[y:y+h,x:x+w]
            if dim and len(patches)>=len(regs)-len(dim):
                # Normalize only the dark crop, including red-five ink.
                crop=cv2.convertScaleAbs(crop,alpha=223/max(80,np.percentile(crop,80)))
            patches.append(cv2.rotate(crop,{-1:cv2.ROTATE_90_CLOCKWISE,1:cv2.ROTATE_90_COUNTERCLOCKWISE,2:cv2.ROTATE_180}[rot]) if rot else crop)
        results=self.predict(patches)
        # Retry doubtful tiles with a different orientation; a low model score
        # on a public tile must not veto unrelated hand decisions.
        dubious=[j for j,(t,p) in enumerate(results) if p<.81]
        if dubious:
            alt=self.predict([np.rot90(patches[j],1) for j in dubious])
            for j,(t,p) in zip(dubious,alt):
                old,confidence=results[j]
                if p>confidence and (t==old or p>confidence+.16):results[j]=(t,p)
        if dim:_recheck_opponent_faces(a,regs,results,post_call,self.predict)
        buckets={};self.details=[]
        for (area,order,box,rot,side),(t,p) in zip(regs,results):
            self.details.append((area,box,t,round(p,3)))
            if str(area).startswith('m') and p<.32:continue
            buckets.setdefault(area,[]).append((order,t,p))
            if side and type(area)==int:b.riichi[area]=True
        def seq(area):
            out=[]
            for j,(_,t,p) in enumerate(sorted(buckets.get(area,[]))):
                b.confidence=min(b.confidence,p)
                if p<(.55 if t=='5z' else .76):
                    name=PLAYERS[area] if type(area)==int else {'hand':'手牌','dora':'指示牌'}.get(area,'副露')
                    msg=f'{name}第{j+1}张 {t} 待核'
                    if area=='hand' and p<.55:b.warnings.append(msg)
                    else:b.notes.append(msg)
                out.append(t)
            return out
        b.hand=seq('hand');b.indicators=seq('dora')
        if not b.indicators:b.notes.append('未读到宝牌指示牌')
        b.rivers=[seq(i) for i in range(4)]
        read_melds(b,[seq('m'+str(i)) for i in range(4)])
        if b.missing:
            hand_boxes=sorted(r[2][0] for r in regs if r[0]=='hand')
            # Missing interior tiles should not be interpreted as a new open set.
            gaps=[x-y for x,y in zip(hand_boxes[1:],hand_boxes)]
            if (not b.indicators and b.left>=68) or any(gap>188 for gap in gaps) or not (b._loose[0] or b.melds[0] or any(r[0]=='m0' for r in regs) or (len(b.hand)<=11 and hand_boxes and abs(hand_boxes[0]-346-edge)<75 and b.indicators and 0<=b.left<68)):
                b.warnings.append('手牌有遮挡，等待动画结束')
        find_prompt(a,b,regs)
        if post_call is not None and post_call.banned and (_post_call_matches(b,post_call)
                or (dim and _retry_call_wait(src,a,edge,b,post_call,self.details))):
            b.banned=list(post_call.banned)
            b._blocked_slots=frozenset(i for i,t in enumerate(b.hand) if INDEX[t] in b.banned)
        elif dim:
            raise WaitForTable('手牌未稳定 · 等待发牌或动画结束')
        if b.check():reconcile_public(b)
        kan=sum(len(g)==4 for p in b.melds for g in p)
        if b.left>=0:
            pending=70-b.left-sum(map(len,b.rivers))-kan
            if pending not in ((1,) if len(b.hand)%3==2 else (0,1)):
                b.notes.append('可见牌河与余牌不符，按可见张估算')
        if len(b.indicators)!=kan+1 and b.indicators:b.notes.append('杠与指示牌数待核')
        # Metadata errors can be reported without blanking the whole table.
        for item in b.warnings[:]:
            if item in ('场风待校对','自风待校对'):
                b.notes.append(item);b.warnings.remove(item)
        attach(src,a,edge,b,self.details)
        if dim and not b._hand_points:
            raise WaitForTable('手牌未稳定 · 等待发牌或动画结束')
        return b
