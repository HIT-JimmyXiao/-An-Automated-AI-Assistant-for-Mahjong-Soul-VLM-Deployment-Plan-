"""Read-only Mahjong Soul lobby recognizer. No input, capture or network code.

Use a fresh Lobby per enabled client/session. Pass full, visible BGR client
frames to note_table on a verified hand, and observe when there is no hand.
All coordinates refer to the *original* client area. A suggestion is not a
receipt of execution. The next page must independently show its own labels.
"""
from dataclasses import dataclass
from copy import copy
from base64 import b64decode
from time import monotonic
import re
import unicodedata

import cv2
import numpy as np


_CONVERT = str.maketrans({
    '銀':'银', '銅':'铜', '間':'间', '場':'场', '東':'东', '風':'风', '戰':'战',
    '賽':'赛', '廳':'厅', '結':'结', '來':'来', '對':'对', '繼':'继', '續':'续',
    '確':'确', '認':'认', '準':'准', '備':'备', '費':'费', '買':'买', '購':'购',
    '幣':'币', '點':'点', '儲':'储', '順':'顺', '獎':'奖', '勵':'励',
    '尋':'寻', '進':'进', '網':'网', '絡':'络', '斷':'断', '線':'线', '門':'门',
    '錄':'录', '換':'换', '異':'异', '動':'动', '會':'会', '區':'区', '個':'个',
    '敗':'败', '績':'绩', '總':'总', '終':'终', '達':'达', '啟':'启', '發':'发',
    '餘':'余', '額':'额', '護':'护', '無':'无', '驗':'验', '證':'证', '碼':'码',
    '與':'与', '現':'现', '錢':'钱', '裡':'里', '獲':'获',
})
ROOM_TIERS = ('铜之间', '银之间', '金之间', '玉之间', '王座之间')
_ROOMS = set(ROOM_TIERS)
ROOM_SCROLL = {'向下滚动房间列表':1, '向上滚动房间列表':-1}
_HOME = {'友人场','比赛场','大会室','活动场','休闲场','特殊场'}
SUPPORTED_ROOMS = ('银之间','铜之间',*ROOM_TIERS[2:])
_MODES = {p+'人'+d+suffix for p in '三四' for d in '东南' for suffix in ('','风','场','风场')}
_RETURN = {'返回大厅','回到大厅','返回主界面','回到首页','返回首页'}
_QUEUED = ('匹配中','取消匹配','等待匹配','匹配成功','正在匹配','正在寻找对局')
_DIALOG = {'确认','确定','同意','继续','关闭','下一步'}
_REPLAY = {'再来一场','再来一局','再战一场','再战一次','再次匹配'}
_FINAL = {'终局','对局结束','对局结果','对局结算','比赛结束','比赛结果','最终成绩','最终顺位',
          '最终结果','成绩结算','对战结果','段位点','段位分','结算','游戏结束'}
_BLOCK = ('购买','支付','充值','储值','付费','消费','花费','扣除','勾玉','余额不足','铜币不足','付款',
          '兑换','是否','取消','确认退出','退出游戏','解散','断线','重新连接','网络异常','登录',
          '维护','封禁','验证码','匹配失败','段位不足','无法进入','不足以','请先','确认使用')


def _norm(text):
    text = unicodedata.normalize('NFKC', text).translate(_CONVERT)
    return re.sub(r'[\s·•・.。:：\-—|丨]', '', text)


@dataclass(frozen=True)
class _Word:
    text: str
    confidence: float
    x: int
    y: int
    anchored: bool = False
    from_table: bool = False


# The three calligraphic labels often yield no boxes in PP-OCR. Compare
# their downsampled white contours together, in client-height coordinates.
_HOME_SHAPES = (
    ('段位场',897,201,'AAAAAAAAAAAAAAAAgIAAHADAAf9gA+QBPAFgIASYAnYBfHwJrATTAjvmE2IMoY5/AiRmCUEI/MYzfBGCDGGMEWQgEwyLiBKIQDIY+xAkSECmEVIQIBBbnxbmMG+fsxCc7CAPAJYAQPhAakCWDIBogCyjHvMABwA1NgMAAAAAAgwAAAAAAAAAAAAAAAA='),
    ('比赛场',897,336,'AAAAMABwAAAAAC/AAAAAEADjQAAAACgHB8GzAAAoB4YD3IAHMAcEAuCABFwLggJ78ATDiwYcd4gMhU8DkPgIEblOIIzjGAmiWReZlxAJNl50EdYgEwBc9BKkIBKAUKQc7EAMYIxMANhAAB8Ew4DwgAAABKCAHwAAAAURAA4AAAADCwAAAAAAAAYAAAA='),
    ('友人场',897,472,'ABAAAAAP/wAoAAAAAAAAKAAEAAAAAEYADgAAAAOCABEBgAACDgAjAfMAAgIARgLswAMyAIwCeMAMZgGIDjvgDiwHCBD/mAyYHgQI+AQImBBjDIMMCQfw4PGXEBjAcJAz9jAJIFEYNqYgDiCZCGjMYAARhgRAiEAADwAHgPCAAAAAAAAfAAAAAAAABgA='),
)


_WEB_HOME = (
    ('段位场',897,201,'AAAAAAA6QAAAAAAALoAAOAGAAyiAB8gDeAUlAAWoAmQFTQAJeAS2BcHgN0QJYxjIICREEsMh0Pg2+DMGEccMEkggIhEYDBaIQCIQBZhsEAHMZwsQRCBXHkp7IM8fdzGy8GCPAaYAgLRA1MGkCYPswFXCHPYATYA3JAMAAFIABBgAAAAgAAAAAAAAAAA='),
    ('比赛场',897,336,'AAAAcABjAAAAAE+ADIAAEANAgHSAACACioJtAAQwAg8FIQAPUASkBVoABVwEigXDgAWFhQYYmkAIjUYnE9DgEbJYQdHPkBnCTig4GAgRfEwMdAsQEwB6K+8aIBSAbhAy1kAMYbIQArBAAB8CGAPsgAAADoQASIAAAA9EAFcAAAAAPABgAAAAAAAAAAA='),
    ('友人场',897,472,'ABAAAAAPgQAoAAAAAAAAKAAEAAMAAEYACgAOgAOCABEANsACDgAjAy2AAgIARgEhAAMyAIwFzQAMZgEIHEOADiwHCBHLwAyIHgQR0GAImBBjCYfwCUfwYfAYCBjAcJAnAQgJIFEQO3swDiCZCGLaIAARjgRCsEAADwAHg+zAAAAAAQBMgAAAAAAAX4A='),
)

# Compact binary glyph masks from the application's traditional-Chinese UI.
# Only the first four rows are fixed. Player counts beneath them are excluded.
_RANKED = (
    ('段位场','gold','AAAAAAAAAAAAAAAAAAMEAAAADwAx4DHAEfAKfAeMAZsAxsBwABnwD24ODgHbAObA4+A98A8IBzgHg8DhwDBgO/4N7AMGAf+A/oAmYBv8HHgCbAcewcOAMfAhXAx+A//ACYDM+C/4AfAEB4AAAAYAAAAAAAAA'),
    ('铜之间','copper','AAAAAAAAAAAAAAAABAAAAACADAAAAHfADg4HAeZAHj8DAeaADucPgeeAHJcfge4AHv4wAcwAHK54AbhAH74/4bhAHrYH47jADAYB46iACD8A4QeAAAAAAAGAAAAAAAAA'),
    ('银之间','gray','AAAAAAAAAAAAAAAAAAAAAAAAAgAAAHfAAxgGAeTAB7gDAeaAB/gHgeeAD1gfge4AF3g4AcwAB3hgAbBAA14/4ThAB84H4bhACEQB4QAAAAAAAAAAAAAAAAAAAAAAAAAA'),
    ('金之间','gold','AAAAAAAAAAAAAAAAAAAAAAAAAIAAAGPAAcAGAORAA3ADAecAA/gFgeeAB8wPge4AHMY+AcwAH+AgAbBAD8h+IThAAYwP4aBAAAABwSAAAAAAAAAAAAAAAAAAAAAAAAAA'),
)
_SILVER = (
    ('银之间','gold','AAAAAAAAAAAAAAAAAAAIAEAAT4BzwA4ADtwH/ABwA2+Ax8AH4D74D3wB7gPvgPbAHcA2+Bt8ADADxYF3MAQAN9wm9wIAA33Af+D4ADfcB+wH8ANtwH5wD/w33A5/wD/DfcCHHADwABwAYAAAAAGAAAAAAAAA'),
    ('四人东','gray','AAAAAAAAAAAAAA4AAAAAYB6AAAAA4AfAAD8BwD6AA+OBgD+AAxsDwDcAA78P4B8AA/4ffh4AAQYePhfAAAQOHjXgAAAEDCzgAAAAACQAAAAAAAAAAAAAAAAAAAAAAAAA'),
    ('四人南','gray','AAAAAAAAAAAAAAAAAAAAIAwAAAAAYA4AAA4A4D4AA/+BwDfwAwMDgD74AxsDwP7wA+cfcNzgAf4ePs/gAAYePn3AAAAMHi3AAAAADAgAAAAAAAAAAAAAAAAAAAAAAAAA'),
    ('三人东','gray','AAAAAAAAAAAAAAAAAAAAAA4AAAAAYB6AADgA4AfAAfgBwD6AAGADgD+AAPgDwDcAAOAP4BwAAAYffh4AAP+ePhfgB8GMHiXgAAAEDCxgAAAAAAQAAAAAAAAAAAAAAAAA'),
)


def _ink(img, color):
    b,g,r = cv2.split(img.astype('int16'))
    if color == 'gold':
        mask = (r>142) & (g>99) & (r-b>45)
    elif color == 'copper':
        mask = (r>102) & (r-g>26)
    else:
        mask = (img.min(2)>100) & (img.max(2)-img.min(2)<48)
    return mask.astype('uint8') * 255


def _glyph(code, height):
    return np.unpackbits(np.frombuffer(b64decode(code),np.uint8)).reshape(height,-1)*255


def _bronze_heading(compact=False):
    """Mode menus share 之間. Match the distinct left glyph in full."""
    from room_title import _GLYPHS
    ref=cv2.resize(_glyph(_SILVER[0][2],18),(104,36))
    if compact:
        # The lobby raster has a narrower right radical than the table
        # label. Retain the bearing instead of stretching the ink to fit.
        ref[:,:36]=cv2.resize((_GLYPHS['铜']*85).astype(np.uint8),(40,40),
                              interpolation=cv2.INTER_CUBIC)[:36,:36]
        return ref
    ref[:,:36]=0
    glyph=_GLYPHS['铜'][2:17,2:17]
    ref[5:34,4:36]=cv2.resize((glyph*85).astype(np.uint8),(32,29))
    return ref


def _menu_headers(img,engine=None):
    """Find the fixed header first, even if the list is scrolled or disabled."""
    h,w = img.shape[:2]
    for cols in dict.fromkeys((round(684*w/h),1280)):
        a = cv2.resize(img,(cols,684),interpolation=cv2.INTER_AREA)
        x0 = round(.48*cols)
        header = _ink(a[128:214,x0:], 'gold')
        known=False
        for group,bronze in ((_RANKED,0),(_SILVER,0),(_SILVER,1),(_SILVER,2)):
            name,_,code = group[0]
            if bronze:
                name,ref2='铜之间',_bronze_heading(compact=bronze==2)
            else:
                ref2=cv2.resize(_glyph(code,18),(104,36),interpolation=cv2.INTER_LINEAR)
            sim = cv2.matchTemplate(header,ref2,cv2.TM_CCOEFF_NORMED)
            _,quality,_,(u,v) = cv2.minMaxLoc(sim)
            if quality < .71:
                continue
            sim[max(0,v-10):v+11,max(0,u-30):u+31] = 0.
            if sim.max() > .68:
                continue
            # A different room also ends in 之間. Require the complete first
            # character, including the right half which disambiguates 銀/銅.
            if group is _SILVER:
                # Rounding during scaling may move 銅 one pixel relative
                # to 之間. Both tests must pass at the *same* alignment.
                pad = 1 if bronze==2 and u and v and v+36<len(header) else 0
                scores = [cv2.matchTemplate(header[v-pad:v+36+pad,u+left-pad:u+36+pad],
                          ref2[:,left:36],cv2.TM_CCOEFF_NORMED) for left in (0,17)]
                if np.minimum(*scores).max() < .69:
                    continue
            cx,cy = x0+u+52, 128+v+18
            if not .54*cols <= cx <= .89*cols or not 153 <= cy <= 189:
                continue
            known=True
            yield a,cx,cy,name
        if not known and engine is not None:
            # Locate 之間 independently, then read the full heading without
            # the adjacent 返回. A suffix alone never determines a room.
            tail=cv2.resize(_glyph(_SILVER[0][2],18),(104,36))[:,36:]
            sim=cv2.matchTemplate(header,tail,cv2.TM_CCOEFF_NORMED)
            _,quality,_,(u,v)=cv2.minMaxLoc(sim)
            if quality<.72:continue
            sim[max(0,v-10):v+11,max(0,u-30):u+31]=0.
            if sim.max()>.68:continue
            cx,cy=x0+u+16,128+v+18
            if not .54*cols<=cx<=.89*cols or not 153<=cy<=189:continue
            boxes=[a[cy-dy:cy+dy,cx-56-extra:cx+56]
                   for extra in (0,32) for dy in (17,20)]
            lines,_=engine().text_rec([np.ascontiguousarray(b) for b in boxes])
            if not lines or len(lines)!=len(boxes):continue
            names=[_norm(t) for t,c in lines if c>=.65 and _norm(t) in _ROOMS]
            if len(set(names))!=1 or len(names)<2 or names[0] not in ROOM_TIERS[2:]:continue
            name=names[0]
            if not any(_norm(t)==name and c>=.80 for t,c in lines):continue
            yield a,cx-(16 if name=='王座之间' else 0),cy,name


def _lock_ink(a,x,y):
    b,g,r=cv2.split(a[y-12:y+12,x-43:x+43].astype(np.int16))
    return ((r>142)&(r-g>55)&(g-b>8)).mean()>.08


def _matches_row(a,x,y,row):
    name,color,shape=row
    if name in _MODES and _lock_ink(a,x,y+1):return False
    patch=cv2.resize(_ink(a[y-32:y+32,x-96:x+96],color),(48,16),interpolation=cv2.INTER_AREA)
    template=_glyph(shape,16)
    if cv2.matchTemplate(patch,template,cv2.TM_CCOEFF_NORMED)[0,0]<.72:return False
    # Check 四 vs 三 and 東 vs 南 independently of the shared 人.
    return all(cv2.matchTemplate(patch[:,i:i+16],template[:,i:i+16],
               cv2.TM_CCOEFF_NORMED)[0,0]>=.65 for i in (0,32))


def _upper_row(a,x,y,room,engine):
    """Two independent readings of a completely visible row below Gold."""
    width=118 if room=='王座之间' else 98
    region=a[y-32:y+32,x-width:x+width]
    if region.shape[:2]!=(64,2*width):return False
    ink=(region.max(2)>125).astype(np.uint8)
    if ink[:,:width//2].mean()<.04 or ink[:,-width//2:].mean()<.04:return False
    masks=[region,region[3:-3,5:-5],cv2.cvtColor(ink*255,cv2.COLOR_GRAY2BGR)]
    lines,_=engine().text_rec([np.ascontiguousarray(b) for b in masks])
    if not lines or len(lines)!=3:return False
    names=[_norm(t) for t,p in lines if p>=.62 and _norm(t)]
    if any(r[:-2] in t for r in _ROOMS-{room} for t in names):return False
    if names.count(room)>=2 and any(_norm(t)==room and p>=.80 for t,p in lines):return True
    # Some calligraphic 間 readings end in 開 or 閣. Confirm the suffix
    # against the contour shared by the first three rows, plus two OCR
    # readings of the distinct prefix. Never select a row by order alone.
    if sum(t.startswith(room[:-2]+'之') for t in names)<2:return False
    tail=_glyph(_RANKED[3][2],16)[:,16:]
    shape=cv2.resize(tail,(128,64))
    corr=cv2.matchTemplate(ink*255,shape,cv2.TM_CCOEFF_NORMED)
    return corr.max()>=.62


def _scrolled_rows(a,cx,cy,engine):
    """Gold is fully visible throughout the scroll range of the five rooms."""
    x=cx-7
    mask=_ink(a[cy+32:cy+403,x-96:x+96],'gold')
    ref=cv2.resize(_glyph(_RANKED[3][2],16),(192,64))
    sim=cv2.matchTemplate(mask,ref,cv2.TM_CCOEFF_NORMED)
    _,quality,_,(_,v)=cv2.minMaxLoc(sim)
    if quality<.63:return []
    sim[max(0,v-10):v+11]=0.
    if sim.max()>.60:return []
    anchor=cy+64+v
    if not cy+65<=anchor<=cy+293 or not _matches_row(a,x,anchor,_RANKED[3]):return []
    rows=[]
    for i,room in enumerate(ROOM_TIERS):
        y=anchor+104*(i-2)
        if not cy+64<=y<=cy+371:continue
        matched=_matches_row(a,x,y,_RANKED[i+1]) if i<3 else _upper_row(a,x,y,room,engine)
        if matched:rows.append((room,x,y))
    return rows if len(rows)>=2 else []


def _room_layout(img,engine=None,*,heading_only=False):
    h,w=img.shape[:2]
    for a,cx,cy,name in _menu_headers(img,engine):
        cols=a.shape[1]
        def word(t,x,y):
            return _Word(t,1.,round(x*w/cols),round(y*h/684),True)
        header=word(name,cx,cy)
        if heading_only:return [header]
        group=_RANKED if name=='段位场' else _SILVER
        rows=[]
        for j,row in enumerate(group[1:]):
            x,y=cx-7,cy+83+104*j
            if not _matches_row(a,x,y,row):break
            rows.append(word(row[0],x,y))
        if len(rows)==3:return [header,*rows]
        if group is _SILVER and len(rows)==2 and engine is not None:
            # Four- and three-player ranks are independent. The last row
            # can be locked while both four-player modes are available.
            # Missing or clipped text alone is insufficient evidence.
            x,y=cx-7,cy+292
            if _lock_ink(a,x,y):
                crops=[np.ascontiguousarray(a[y-hh:y+hh,x-ww:x+ww])
                       for hh,ww in ((13,45),(16,52))]
                lines,_=engine().text_rec(crops)
                if lines and len(lines)==2 and all(_norm(t)=='段位不符' and p>=.92 for t,p in lines):
                    return [header,*rows]
        if group is _RANKED and engine is not None:
            shifted=_scrolled_rows(a,cx,cy,engine)
            if shifted:return [header,*(word(*r) for r in shifted)]
    return []


def _home_layout(img, shapes):
    h,w = img.shape[:2]
    white = cv2.inRange(img,(199,199,199),(255,255,255))
    # Search in two projections: fixed vertical FoV and viewport-scaled.
    # This tolerates a change of monitor aspect or menu anchoring.
    for cols in dict.fromkeys((round(171*w/h),320)):
        mask = cv2.resize(white,(cols,171),interpolation=cv2.INTER_AREA)
        labels = []
        score = 0.
        for name,x,y,code in shapes:
            ref = _glyph(code,20)
            sim = cv2.matchTemplate(mask,ref,cv2.TM_CCOEFF_NORMED)
            _,quality,_,(u,v) = cv2.minMaxLoc(sim)
            cx,cy = (u+28)/cols, (v+10)/171
            if quality < .59 or abs(cx-x/1280) > .16 or abs(cy-y/684) > .045:
                break
            if labels and abs(cx*w-labels[0].x) > .025*w:
                break
            # Reject duplicate copies of the same menu, e.g. a nested screenshot.
            sim[max(0,v-8):v+9,max(0,u-20):u+21] = 0.
            if sim.max() >= .58:
                break
            score += quality
            labels.append(_Word(name,1.,round(cx*w),round(cy*h)))
        if len(labels) == 3 and score >= 2.02:
            return labels
    return []


def _layout(img,engine=None):
    return _home_layout(img,_WEB_HOME) or _home_layout(img,_HOME_SHAPES) or _room_layout(img,engine)


def _gold_label(img, x, y, half_width, code):
    """Match the full dark lettering inside a gold button in WebGL units."""
    h,w=img.shape[:2]
    k=h/1369
    cx,cy=round(w/2+(x-1280)*k),round(y*k)
    dx,dy=round(half_width*k),round(44*k)
    if cx-dx<0 or cy-dy<0 or cx+dx>w or cy+dy>h:return None
    b,g,r=cv2.split(img[cy-dy:cy+dy,cx-dx:cx+dx].astype(np.int16))
    gold=(r>190)&(g>140)&(r-b>55)&(r-g<90)
    if gold.mean()<.67:return None
    ref=_glyph(code,20)
    ink=((g<136)&(r<166)&(b<118)).astype(np.uint8)
    mask=cv2.resize(ink*255,(ref.shape[1],20),interpolation=cv2.INTER_AREA)>92
    for a,b in zip(np.hsplit(mask,2),np.hsplit(ref>0,2)):
        if np.count_nonzero(a^b)>.34*b.sum():return None
    return cx,cy


_CONFIRM_GOLD='AAAAAAAAAAAAAAAAAAAAAAAIAAAAbm4AAPpuAAC0SgAA1G4AAPxEAAD8QQAA3GwAABz4AAAefgAAEAYAAAAAAAAAAAAAAAAAAAAAAAAAAAA='
_MATCH_GOLD='AAAAAAAAAAAAAAAAAAAAAAAAAAAADiYAAH4/AABYbgAATi4AAP4uAAD+IwAA7iUAAE58AAAOfQAADgcAAAAAAAAAAAAAAAAAAAAAAAAAAAA='

def _locate_gold(img,x,y,shape):
    # A 720p window rounds the center of the rendered label several
    # pixels away from the reference. Keep both glyph checks unchanged.
    for dx in (0,-4,4,-7,7):
        for dy in (0,-2,2):
            match=_gold_label(img,x+dx,y+dy,96,shape)
            if match:return match
    return None


_MATCH_ROOM = {
    '铜之间': 'AAAAAAAAAAAAAwAAB5/8D5gcDNgcGPv8D9v8AxgcAxgcD9vcD9tcC1tcC1tcC1tcC1vcAxucA9gcH9gcDhg4AAAAAAAAAAAA',
    '银之间': 'AAAAAAAAAAAAA4/wB4/4B8w4DOwYHG/4D8/4AwwYAww4D8/4D8/wAw2IC22YC034C0zwC0zgA++wH+8cDgwMAAAAAAAAAAAA',
}


def _match_room_glyph(img):
    """Identify the room in the rematch question, including the non-shared strokes."""
    h,w=img.shape[:2]
    k=h/1369
    # At 540p the whole label can lie between pixel centers. Permit less
    # than half a screen pixel of rounding with unchanged stroke thresholds.
    offsets=((0,0),(1,1),(0,1),(1,0)) if h<650 else ((0,0),)
    matches=set()
    for dx,dy in offsets:
        transform=np.float32([[k,0,w/2+(1166-1280+.5+dx)*k-.5],[0,k,(612+.5+dy)*k-.5]])
        patch=cv2.warpAffine(img,transform,(68,68),flags=cv2.INTER_LINEAR|cv2.WARP_INVERSE_MAP)
        ink=cv2.resize(_ink(patch,'gold'),(24,24),interpolation=cv2.INTER_AREA)>108
        for room,code in _MATCH_ROOM.items():
            diff=ink^(_glyph(code,24)>0)
            if diff.sum()<=44 and diff[:,12:].sum()<=27:matches.add(room)
    return matches.pop() if len(matches)==1 else ''


def _valid(img):
    return (isinstance(img, np.ndarray) and img.dtype == np.uint8 and img.ndim == 3
            and img.shape[2] == 3 and img.shape[0] >= 480
            and 1.42 <= img.shape[1] / img.shape[0] <= 2.45)


# The gold four-character heading on the post-match overlay. OCR often
# recognizes only the first two characters. No reward items are encoded.
_REWARD_GLYPH = (
    'AAAAAAAAAAAAIADgBGAAAAm4C7AG0A+AH+A/8BdwDxA5cBHwH+ANkDlgGeAG+D8QP2AZ4B/gP7wJYDHw'
    'Fqg/vBlwc/wXaD88OWAT/AM4PywP4BfgH/wv7AngEWA/QH/MGOARYAZwXYwT/BDgBjARuAAcAGAAEAAQAAAAAAAAAAA='
)
REWARD_ACTION = '终局奖励 · 关闭'
SUMMARY_STAGE = '宝匣与羁绊'
SUMMARY_ACTION = SUMMARY_STAGE + ' · 确认'
RANK_ACTION = '最终顺位 · 确认'
POINTS_ACTION = '段位分 · 确认'
_AGAIN = {'再来一场','再来一局'}


def _rank_layout(img):
    """All four blue PT discs must be visible, including the last animated row."""
    h,w=img.shape[:2]
    k=h/1369
    for x,y,d in ((1947,378,32),(1939,635,27),(2064,869,27),(2188,1099,27)):
        left,right=(round(w/2+(v-1280)*k) for v in (x-d,x+d))
        top,bottom=round((y-d)*k),round((y+d)*k)
        if left<0 or right>w or top<0 or bottom>h:return False
        b,g,r=cv2.split(img[top:bottom,left:right].astype(np.int16))
        blue=(b>133)&(b-r>82)&(b-g>35)&(g>65)
        ink=(b>190)&(g>171)&(r>109)&(b-r>23)
        if not (.40<blue.mean()<.61 and .045<ink.mean()<.12):return False
        mask=cv2.resize(blue.astype(np.uint8)*255,(12,12),interpolation=cv2.INTER_AREA)
        corners=[0,1,10,11]
        if (mask[np.ix_(corners,corners)]>100).sum()>1:return False
    return True


def _rank_coins(img):
    """Copper rings above the PT badges, including the last animated row."""
    h,w=img.shape[:2]
    k=h/1369
    for x,y,size in ((1917,298,33),(1916,572,27),(2040,805,27),(2164,1035,27)):
        cx,cy,d=round(w/2+(x-1280)*k),round(y*k),round(size*k)
        if d<6 or cx<d or cy<d or cx+d>w or cy+d>h:return False
        b,g,r=cv2.split(img[cy-d:cy+d,cx-d:cx+d].astype(np.int16))
        ring=(r>140)&(r-b>48)&(r-g>15)&(g>77)
        mid=d//6
        if not .39<ring.mean()<.65 or ring[d-mid:d+mid,d-mid:d+mid].mean()>.25:
            return False
    return True


def _isolated_zero(img,box):
    """Check the entire score slot before taking single-digit OCR crops."""
    h,w=img.shape[:2]
    k=h/1369
    x,y,dx,dy=box
    cx,cy=round(w/2+(x-1280)*k),round(y*k)
    dx,dy=round(dx*k),round(dy*k)
    if cx<dx or cx+dx>w or cy<dy or cy+dy>h:return False
    mask=cv2.inRange(img[cy-dy:cy+dy,cx-dx:cx+dx],(146,146,146),(255,255,255))
    # One upright digit with a tall enclosed opening. A blank, another digit
    # or a detached minus sign cannot be validated by just the centre crop.
    parts,tree=cv2.findContours(mask,cv2.RETR_CCOMP,cv2.CHAIN_APPROX_SIMPLE)
    if len(parts)!=2 or tree[0,0,2]!=1:return False
    left,top,width,height=cv2.boundingRect(parts[0])
    hole=cv2.boundingRect(parts[1])[3]
    return (abs(left+width/2-dx)<=20*k and abs(top+height/2-dy)<=12*k
            and 29*k<=width<=50*k and 50*k<=height<=74*k and hole>=height*.5)


def _score_value(row):
    text,confidence=row
    value=text.strip().replace('−','-').replace('－','-')
    if .90<=confidence<=1. and re.fullmatch(r'-?[0-9]{1,6}',value):
        return int(value)
    return None


def _standing_scores(rows):
    scores=list(map(_score_value,rows))
    if len(scores)!=4 or None in scores:return False
    return scores==sorted(scores,reverse=True) and sum(scores)==100000


def _summary_shape(img):
    """Two framed gold headings persist even when the rematch button is absent."""
    if not _valid(img):return False
    h,w=img.shape[:2]
    k=h/1369
    for x,y,gap,nchars in ((1737,364,94,4),(1852,871,52,2)):
        cx=round(w/2+(x-1280)*k)
        cy=round(y*k)
        dy=round(27*k)
        width=round((gap+98)*k)
        if cx-width<0 or cx+width>w:return False
        b,g,r=cv2.split(img[cy-dy:cy+dy,cx-width:cx+width].astype(np.int16))
        gold=(g>110)&(r>143)&(r-b>49)
        def part(lo,hi):
            return gold[:,width+round(lo*k):width+round(hi*k)]
        left=part(-gap-88,-gap-12).mean(axis=1)
        right=part(gap+12,gap+88).mean(axis=1)
        rows=np.minimum(left,right)
        mid=round(7*k)
        if rows[dy-mid:dy+mid+1].max()<.88 or (rows>.7).sum()>max(4,9*k):
            return False
        # Require lettering between the paired strokes. Do not depend on
        # points, character artwork, heart count or the progress bar fill.
        ink=part(4-gap,gap-4)
        if not .115<ink.mean()<.42:return False
        if any(cell.mean()<.055 for cell in np.array_split(ink,nchars,axis=1)):return False
    return True


def _reward_shape(img):
    """Require both gold rules, all four glyphs and clear space below the items."""
    if not _valid(img):return False
    h,w=img.shape[:2]
    k=h/1369
    def roi(x,y,dx,dy):
        left=round(w/2+(x-1280-dx)*k)
        right=round(w/2+(x-1280+dx)*k)
        return img[round((y-dy)*k):round((y+dy)*k),left:right]
    for y in (415,926):
        b,g,r=cv2.split(roi(1280,y,960,5).astype(np.int16))
        rule=(g>85)&(r-b>26)&(g-b>15)&(r>=g-6)
        if rule.mean(axis=1).max()<.94:return False
    b,g,r=cv2.split(roi(1294,317,216,54).astype(np.int16))
    mask=((r>209)&(g>168)&(r-b>56)).astype(np.uint8)*255
    ink=cv2.resize(mask,(64,16),interpolation=cv2.INTER_AREA)>108
    ref=_glyph(_REWARD_GLYPH,16)>0
    for actual,expected in zip(np.hsplit(ink,4),np.hsplit(ref,4)):
        if np.count_nonzero(actual^expected)>.28*expected.sum():return False
    # Keep the tap away from the cards, their captions and the next screen.
    b,g,r=cv2.split(roi(1280,879,100,10))
    return bool(((g<92)&(r<100)).mean()>.98)


class Lobby:
    def __init__(self, mode='四人东', room='银之间'):
        self.mode = _norm(mode)
        if self.mode not in ('四人东','四人南'):
            raise ValueError('仅可选择四人东或四人南')
        if room not in SUPPORTED_ROOMS or (room in ROOM_TIERS[2:] and self.mode!='四人东'):
            raise ValueError('请选择有效的段位房间和赛制')
        self.room=room
        self.expected=room+self.mode
        self.other=(_ROOMS-{room})|_HOME
        self.seen_title=''
        self._ocr = None
        self._stage = 'unknown'
        self._entered = 0.
        self._candidate = None
        self._verified = None
        self._last = self._prior = None
        self.rank_issue=''
        self._rank_window=None

    @property
    def entry_steps(self):
        return '进入段位场','选择'+self.room,self.room+' · '+self.mode

    def mode_heading(self,img):
        """The actual room title, including menus where every mode is disabled."""
        if not _valid(img):return None
        words=_room_layout(img,self._engine,heading_only=True)
        return words[0] if words and words[0].text in _ROOMS else None

    def ranked_rows(self,img):
        if not _valid(img):return []
        words=_room_layout(img,self._engine)
        return words if words and words[0].text=='段位场' else []

    @property
    def confirmed(self):
        return (self._stage == 'table' and self._verified is not None
                and monotonic() - self._verified < 180)

    def _engine(self):
        if self._ocr is None:
            from rapidocr_onnxruntime import RapidOCR
            self._ocr = RapidOCR(use_cls=False, intra_op_num_threads=3, inter_op_num_threads=1,
                                 det_limit_type='max')
        return self._ocr

    def _title(self, img):
        from room_title import read_title
        return read_title(img,self._engine())

    @property
    def mismatch(self):
        if self.seen_title and self.seen_title!=self.expected:
            return '房间不符 · 当前'+self.seen_title+' · 已选'+self.expected
        return ''

    def _remember_title(self,text,confidence):
        # Never send arbitrary OCR text (including names) to the status file.
        if confidence>=.93 and any(text==r+m for r in _ROOMS for m in _MODES):
            self.seen_title=text
            if text!=self.expected:self._verified=None

    def resolve_title(self,img,line):
        """A cropped or dimmed first glyph needs independent visual evidence."""
        title,score=_norm(line[0]),line[1]
        if title==self.expected and img.shape[0]<900 and .65<=score<.90:
            # Validate the room glyph and mode separately at compact sizes.
            name,confidence=self._title(img)
            if name==title and confidence>=.93:return name,confidence
        opposite='南' if self.mode=='四人东' else '东'
        foreign=tuple(r[:-2] for r in self.other if r in _ROOMS)
        if title==self.expected or any(t in title for t in
                (opposite,*foreign,'三',*_HOME,*_BLOCK)):
            self._remember_title(title,score)
            return line
        if not title.endswith('之间'+self.mode):
            return line
        name,confidence=self._title(img)
        if not name and title=='之间'+self.mode:
            # The dim score overlay can drop the leading character below
            # the color threshold. A complete independent title is required.
            name,confidence=self._title(cv2.convertScaleAbs(img,alpha=3.))
        self._remember_title(name,confidence)
        if name==self.expected and confidence>=.93:return name,confidence
        return line

    def note_table(self, img):
        """Verify the actual in-game title. An uncertain read revokes replay."""
        self._rank_window=None
        self._candidate = self._last = self._verified = self._prior = None
        self._stage = 'table'
        if not _valid(img):
            return False
        try:
            text, confidence = self._title(img)
        except Exception:
            return False
        self._remember_title(text,confidence)
        if confidence >= .93 and text == self.expected:
            self._verified = monotonic()
        return self.confirmed

    def _fixed_words(self,img,boxes):
        h,w=img.shape[:2]
        if h<900:
            img=cv2.resize(img,None,fx=1.5,fy=1.5,interpolation=cv2.INTER_CUBIC)
            h,w=img.shape[:2]
        k=h/1369
        def crop(x,y,dx,dy):
            if self.room=='王座之间' and x==274 and y==267:
                dx=max(dx,168)
            cx,cy=round(w/2+(x-1280)*k),round(y*k)
            d,e=round(dx*k),round(dy*k)
            return np.ascontiguousarray(img[cy-e:cy+e,cx-d:cx+d])
        results,_=self._engine().text_rec([crop(*q) for q in boxes])
        return results

    def _rematch(self,img):
        # Only the precise "another ranked match" question can override the
        # ordinary veto on dialogs containing Cancel. Validate all five lines.
        point=_locate_gold(img,1053,1007,_MATCH_GOLD)
        if not point and img.shape[0]<650 and _match_room_glyph(img)==self.room:
            large=cv2.resize(img,None,fx=2,fy=2,interpolation=cv2.INTER_CUBIC)
            match=_locate_gold(large,1053,1007,_MATCH_GOLD)
            if match:point=tuple(round(v/2) for v in match)
        if not point:return None
        width=414 if self.room=='王座之间' else 380
        results=self._fixed_words(img,[(1280,314,145,46),(1280,560,152,34),
             (1280,647,width,44),(1280,731,160,31),(1503,1007,90,39)])
        if len(results)!=5 or min(c for t,c in results)<.90:return None
        header,query,mode,end,cancel=[_norm(txt) for txt,_ in results]
        # OCR may omit 銅 completely, even when it is confident about the
        # remaining words. Recover only this one slot from independent ink.
        glyph=_match_room_glyph(img)
        if glyph and glyph!=self.room:return None
        if glyph==self.room and mode in ('段位场之间'+self.mode,'段位场鋼之间'+self.mode):
            mode='段位场'+glyph+self.mode
        if (header not in _AGAIN or query not in ('要再进行一场','要再进行一局')
                or mode!='段位场'+self.expected
                or not re.fullmatch(r'的匹配对局[吗嗎]?\?',end) or cancel!='取消'):
            return None
        return _Word('确认',1.,*point,True)

    def _reward_page(self,img):
        if not _reward_shape(img):return None
        lines=self._fixed_words(img,[(274,267,140,26),(1250,111,69,40),(1189,317,109,56)])
        # At 540p a darkened 東 can resemble 束. Re-read the wider title
        # at higher contrast, never map an ambiguous glyph to a game mode.
        if img.shape[0]<650 and len(lines)==3 and lines[0][1]<.90:
            bright=cv2.convertScaleAbs(img,alpha=2.4)
            check=self._fixed_words(bright,[(274,267,150,24)])
            if len(check)==1 and _norm(lines[0][0]) in (self.expected,self.room+'四人束'):
                lines=[check[0],*lines[1:]]
        if len(lines)==3:lines=[self.resolve_title(img,lines[0]),*lines[1:]]
        if len(lines)!=3 or any(p<.90 for _,p in lines):return None
        if [_norm(s) for s,_ in lines]!=[self.expected,'终局','获得']:return None
        h,w=img.shape[:2]
        return w//2,round(h*.642)

    def _wide_progress(self,img):
        """A four-digit progress scale can clip the ends of the usual crop."""
        h,w=img.shape[:2]
        k=h/1369
        cx,cy=round(w/2+910*k),round(670*k)
        dx,dy=round(150*k),round(38*k)
        if cx-dx<0 or cx+dx>w:return False
        blue,green,red=cv2.split(img[cy-dy:cy+dy,cx-dx:cx+dx].astype(np.int16))
        cyan=(blue>128)&(green>117)&(blue-red>55)&(green-red>26)
        if not .04<cyan.mean()<.24:return False
        if any(part.mean()<.015 for part in np.hsplit(cyan,2)):return False
        # Both wider reads must independently agree on every digit.
        lines=self._fixed_words(img,[(2190,670,136,34),(2190,670,148,39)])
        if len(lines)!=2 or not all(p>=.94 for _,p in lines):return False
        first,second=(_norm(t) for t,_ in lines)
        return first==second and bool(re.fullmatch(r'[0-9]{1,5}/[1-9][0-9]{3,4}',first))

    def _rank_scores(self,img,boxes,rows):
        if _standing_scores(rows):return True
        # The edge of the avatar can add a character before a short score
        # (e.g. Y-300). Reread the pixels, never strip arbitrary prefixes or
        # infer the missing value from the other three players.
        scores=list(map(_score_value,rows))
        if len(scores)!=4 or None not in scores or not _rank_layout(img):
            return False
        missing=[i for i,value in enumerate(scores) if value is None]
        crops=[(boxes[i][0],boxes[i][1],boxes[i][2]-dw,boxes[i][3]+dh)
               for i in missing for dw,dh in ((6,3),(12,-3))]
        checks=self._fixed_words(img,crops)
        if len(checks)!=len(crops):return False
        verified=list(rows)
        for index,i in enumerate(missing):
            a,b=checks[2*index:2*index+2]
            if _score_value(a) is None or _score_value(a)!=_score_value(b):
                # A lone zero occupies only a fraction of the five-digit box.
                # Never crop away a sign or another digit to force a match:
                # all three full-width reads must already say exactly "0".
                if not all(t.strip()=='0' and 0<p<=1 for t,p in (rows[i],a,b)):
                    return False
                if not _isolated_zero(img,boxes[i]):return False
                x,y=boxes[i][:2]
                tight=self._fixed_words(img,[(x,y,46,46),(x,y,40,43)])
                if len(tight)!=2 or not all(t.strip()=='0' and .90<=p<=1 for t,p in tight):
                    return False
                a=tight[0]
            verified[i]=a
        return _standing_scores(verified)

    def _ink_heading(self,img):
        # Winner artwork can be as bright as the heading. Reconstruct only
        # the foreground at two colour tolerances and require both readings.
        h,w=img.shape[:2]
        k=h/1369
        cx,cy=round(w/2-30*k),round(108*k)
        dx,dy=round(80*k),round(43*k)
        crop=img[cy-dy:cy+dy,cx-dx:cx+dx]
        if not crop.size:return False
        ink=np.max(np.abs(crop.astype(np.int16)-(239,240,248)),axis=2)
        views=[]
        for tolerance in (2,4):
            if not .04<(ink<=tolerance).mean()<.45:return False
            mask=np.clip((tolerance+1-ink)*255/tolerance,0,255).astype(np.uint8)
            mask=cv2.resize(mask,(240,129),interpolation=cv2.INTER_CUBIC)
            views.append(cv2.cvtColor(255-mask,cv2.COLOR_GRAY2BGR))
        lines,_=self._engine().text_rec(views)
        return len(lines)==2 and all(_norm(t)=='终局' and p>=.95 for t,p in lines)

    def _finish_page(self,img,*,passive=False):
        # The animated results leave the underlying playfield visible. OCR
        # often drops the second character of 確認. Verify the actual strokes,
        # the full room title, 終局 and all four score rows before accepting.
        h,w=img.shape[:2]
        if not passive:self.rank_issue='等待核对终局确认按钮'
        point=_locate_gold(img,2276,1255,_CONFIRM_GOLD)
        if not point and h<650:
            # Re-read the same strokes at subpixel resolution on tiny clients.
            large=cv2.resize(img,None,fx=2,fy=2,interpolation=cv2.INTER_CUBIC)
            match=_locate_gold(large,2276,1255,_CONFIRM_GOLD)
            if match:point=tuple(round(v/2) for v in match)
        if not point:return []
        k=h/1369
        boxes=[(274,267,140,24),(1250,108,80,43),(2190,670,114,36),(1475,384,155,44),
               (1570,637,142,45),(1678,869,134,49),(1821,1095,128,47)]
        # A long reward animation or a panel restart can outlive the room
        # attestation. Only a complete results layout can establish it again.
        cx,cy=round(w/2+634*k),round(1255*k)
        dx,dy=round(134*k),round(40*k)
        blue,green,red=cv2.split(img[cy-dy:cy+dy,cx-dx:cx+dx].astype(np.int16))
        blue_fraction=((blue-red>42)&(blue-green>22)&(blue>85)).mean()
        replay_visible=blue_fraction>.58
        summary=_summary_shape(img)
        if summary:
            boxes[:2]=[(274,267,140,26),(1250,111,69,40)]
        # A local click only requests a transition. The same blue button
        # can still be visible with stage='queue' when it was ignored.
        if replay_visible:
            boxes.extend([(1914,1255,105,38),(1914,1255,135,30)])
        results=self._fixed_words(img,boxes)
        if summary and len(results)==len(boxes) and h<650 and results[0][1]<.90:
            check=self._fixed_words(cv2.convertScaleAbs(img,alpha=2.4),[(274,267,150,24)])
            if len(check)==1 and _norm(results[0][0]) in (self.expected,self.room+'四人束'):
                results=[check[0],*results[1:]]
        if not passive:self.rank_issue='等待核对终局标题'
        if len(results)!=len(boxes):return []
        heading,confidence=_norm(results[1][0]),results[1][1]
        if heading!='终局' or not confidence>=.90:
            if (not 0<=confidence<.90 or summary or blue_fraction>=.10
                    or heading in ('流局','荒牌流局','途中流局') or re.search(r'[东南西北].*局',heading)
                    or any(s in heading for s in _BLOCK) or not _rank_layout(img)):
                return []
            if heading=='终局' and confidence>=.85:
                heads=self._fixed_words(img,[(1250,110,63,40),(1250,109,76,38)])
                if len(heads)!=2 or not all(_norm(t)=='终局' and p>=.95 for t,p in heads):
                    return []
            elif not self._ink_heading(img):return []
            results=[results[0],('终局',1.),*results[2:]]
        if not passive:self.rank_issue='等待核对终局房间'
        results=[self.resolve_title(img,results[0]),*results[1:]]
        room,header,progress=[_norm(txt) for txt,_ in results[:3]]
        # At small scales the dim 東 can be read as 束. Require a separate
        # reading of the actual room glyph and mode on this standings page.
        ambiguous=(self.mode=='四人东' and room==self.room+'四人束')
        faint=(room==self.expected and .80<=results[0][1]<.90)
        if (h<900 and (ambiguous or faint) and not summary
                and blue_fraction<.10 and _rank_layout(img)):
            name,confidence=self._title(cv2.convertScaleAbs(img,alpha=6. if h<650 else 2.4))
            if name and name!=self.expected:return []
            if name==self.expected and confidence>=.93:
                room=name
                results=[(name,confidence),*results[1:]]
        # Winner artwork can cover the room name completely. A covered
        # standings page can only be dismissed, never used to authorize play.
        expected=self.expected
        if room!=expected or not results[0][1]>=.90:
            opposite='南' if self.mode=='四人东' else '东'
            if (self.mismatch or summary or blue_fraction>=.10
                    or not results[0][1]<.90 or any(s in room for s in self.other | set(_BLOCK))
                    or any(s in room for s in ('三',opposite))
                    or any(r[:-2] in room for r in _ROOMS-{self.room})
                    or not _rank_layout(img)):
                return []
            recent=self.confirmed
            if not recent and not _rank_coins(img):return []
            if not passive:self.rank_issue='等待核对终局四家分数'
            if not self._rank_scores(img,boxes[3:7],results[3:7]):return []
            ranks=[_Word(header,1.,w//2,round(108*k),True),
                   _Word('最终顺位',1.,w//2,h//2,True),_Word('确认',1.,*point,True)]
            if not recent:return ranks
            return [_Word(expected,1.,round(274*k),round(267*k),True,from_table=True),*ranks]
        # Verify the blue replay button in two independent crops next to
        # the gold confirm button. Avoid a full-page OCR timeout at 720p.
        if (h<900 and len(results)==9 and _norm(results[7][0]) in _AGAIN
                and _norm(results[7][0])==_norm(results[8][0])
                and .82<=min(p for _,p in results[7:])<.90):
            # Small clients sometimes crop the lower strokes. Require two
            # taller rereads of exactly the same phrase at full confidence.
            reread=self._fixed_words(img,[(1914,1255,115,40),(1914,1255,137,44)])
            if len(reread)==2 and all(_norm(t)==_norm(results[7][0]) and p>=.90 for t,p in reread):
                results=[*results[:7],*reread]
        if (len(results)==9 and _norm(results[7][0]) in _AGAIN
                and all(_norm(t)==_norm(results[7][0]) and p>=.90 for t,p in results[7:])):
            return [_Word(room,1.,round(274*k),round(267*k),True),
                    _Word(header,1.,w//2,round(108*k),True),
                    _Word('再来一场',1.,cx,cy,True)]
        if blue_fraction>=.10:return []
        progress_ok=False
        if re.fullmatch(r'\d{1,5}/[1-9]\d{2,4}',progress):
            confidence=results[2][1]
            progress_ok=confidence>=.94
            if .90<=confidence<.94:
                # The last digit may touch the crop edge. Require identical
                # digits and a high-confidence reread with wider margins.
                check=self._fixed_words(img,[(2190,670,120,38)])
                progress_ok=(len(check)==1 and check[0][1]>=.98
                             and _norm(check[0][0])==progress)
        if summary and blue_fraction<.10:
            stage=SUMMARY_STAGE
        elif progress_ok or self._wide_progress(img):
            stage='段位分'
        else:
            if not passive:self.rank_issue='等待核对终局四家分数'
            if not self._rank_scores(img,boxes[3:7],results[3:7]):return []
            stage='最终顺位'
        return [_Word(room,1.,round(274*k),round(267*k),True),
                _Word(header,1.,w//2,round(108*k),True),_Word(stage,1.,w//2,h//2,True),
                _Word('确认',1.,*point,True)]

    def finish_marker(self,img,*,include_lobby=True):
        """Read-only match boundary. Never interpret a hand result as a match."""
        if not _valid(img):return None
        try:
            if self._reward_page(img) or self._finish_page(img,passive=True) or self._rematch(img):
                return '终局'
            # Each supported menu requires its full set of matching glyphs.
            # A generic OCR occurrence of 确认, 结算 or 流局 is insufficient.
            if include_lobby and _layout(img,self._engine):return '大厅'
        except Exception:
            return None
        return None

    def reset_candidate(self):
        """A preference change invalidates any half-confirmed menu target."""
        self._candidate=None
        self._rank_window=None

    def invalidate_table(self):
        """Recheck the room and current hand after a connection interruption."""
        self._rank_window=None
        self._candidate=self._verified=self._prior=self._last=None
        self._stage='unknown'
        self.seen_title=''

    def _words(self, img):
        h,w = img.shape[:2]
        reward=self._reward_page(img)
        if reward:
            return [_Word(self.expected,1.,w//4,h//5,True),
                    _Word('终局',1.,w//2,h//12,True),_Word('获得奖励',1.,*reward,True)]
        finish=self._finish_page(img)
        if finish:return finish
        # A failed ranking check must not become a generic OCR "Confirm".
        if _rank_layout(img):return [_Word('顺位待核',0.,0,0)]
        if _summary_shape(img):return [_Word('终局待核',0.,0,0)]
        labels = _layout(img,self._engine)
        if labels:
            return labels
        return self._ocr_words(img)

    def _ocr_words(self,img):
        h,w = img.shape[:2]
        engine = self._engine()
        # Detect once, recognize only plausible horizontal UI text. All
        # surviving positions still use client pixels, including on ultrawide.
        # Some RapidOCR versions choose 2000 px detection for large clients
        # despite a configured limit. Bound the detector cost explicitly.
        scale = min(1., 928/w)
        small = cv2.resize(img, (round(w*scale), round(h*scale)), interpolation=cv2.INTER_AREA)
        boxes, _ = engine(small, use_rec=False)
        crops, centers = [], []
        for box in ([] if boxes is None else boxes):
            x,y,bw,bh = cv2.boundingRect(np.asarray(box, dtype=np.float32) / scale)
            if not (.021*h <= bh <= .18*h and 1.1*bh <= bw <= .8*w):
                continue
            crops.append(img[max(y,0):y+bh, max(x,0):x+bw])
            centers.append((x+bw//2, y+bh//2))
        if not crops:
            return []
        lines, _ = engine.text_rec(crops)
        words=[]
        k=h/1369
        for point,(text,conf) in zip(centers,lines):
            if not conf>=.55:continue
            label=_norm(text)
            if (label=='之间'+self.mode and abs(point[0]-(w/2-1006*k))<=52*k
                    and abs(point[1]-267*k)<=34*k):
                # A transient missing 銅 during the hand-to-results transition
                # must not invalidate an independently verified title.
                label,conf=self.resolve_title(img,(label,conf))
            words.append(_Word(label,float(conf),*point))
        return words

    def _decide(self, words, w, h):
        """Return (status, matched word, next stage), or a passive status."""
        labels = {v.text for v in words}
        if '顺位待核' in labels:return self.rank_issue or '等待核对终局房间和四家分数',None,None
        if '终局待核' in labels:return '等待明确的对局结算',None,None
        strong = {v.text for v in words if v.confidence >= .84}
        def pick(accepted, left=.05, top=.10, bottom=.96):
            matches = [v for v in words if v.text in accepted]
            if len(matches) != 1:
                return None
            v = matches[0]
            if v.confidence >= .90 and left*w <= v.x <= .975*w and top*h <= v.y <= bottom*h:
                return v
            return None

        if any(s in label for s in _QUEUED for label in labels):
            self._verified = None
            return '匹配中，等待牌桌', None, None
        if any(term in s for term in _BLOCK for s in labels):
            self._verified = None
            return '弹窗或交易待核，暂不操作', None, None
        titles = {s for s in labels if '之间' in s and ('人东' in s or '人南' in s)}
        if titles and titles != {self.expected}:
            self._verified = None
            return '对局来源不符', None, None

        replay = pick(_REPLAY, top=.50, bottom=.98)
        back = pick(_RETURN, top=.50, bottom=.98)
        if '获得奖励' in labels:
            blank=pick({'获得奖励'},left=.48,top=.63,bottom=.66)
            if (labels=={'终局',self.expected,'获得奖励'} and len(words)==3
                    and all(v.anchored for v in words) and blank and blank.x<=.52*w):
                return REWARD_ACTION,blank,'table'
            return '等待明确的对局结算',None,None
        if (replay and labels=={'终局',self.expected,'再来一场'} and len(words)==3
                and all(v.anchored for v in words) and replay.y>.88*h and replay.x>.66*w):
            return self.expected+' · 再来一场',replay,'queue'
        stage=labels & {'最终顺位','段位分',SUMMARY_STAGE}
        if (labels=={'终局','最终顺位','确认'} and len(words)==3
                and all(v.anchored for v in words) and not self.mismatch):
            # No room was supplied. Leave table verification unset and
            # require fresh room evidence on any subsequent rematch screen.
            return RANK_ACTION,pick({'确认'},left=.65,top=.80,bottom=.98),'unknown'
        if (len(stage)==1 and labels=={'终局',self.expected,'确认'}|stage
                and all(v.anchored for v in words) and pick({'确认'},left=.65,top=.80,bottom=.98)):
            if any(v.from_table for v in words):
                if stage!={'最终顺位'} or not self.confirmed:
                    return '等待核对终局房间和四家分数',None,None
            else:
                self._stage='table'
                self._verified=monotonic()
            return stage.pop()+' · 确认',pick({'确认'},left=.65,top=.80,bottom=.98),'table'
        final = bool(_FINAL & strong or (replay and back))
        if labels & (_REPLAY | _RETURN | _FINAL):
            if labels & (self.other | (_MODES - {self.mode}) | {'段位场'}):
                self._verified = None
                return '结算来源不明确', None, None
            if self.confirmed and final:
                if replay:
                    return self.expected + ' · 再来一场', replay, 'queue'
                if back:
                    return '结算 · 返回大厅', back, 'returned'
                ok = pick({'确认','确定','继续','下一步'}, top=.55, bottom=.98)
                if ok and strong & _FINAL and not labels & _REPLAY:
                    return '结算 · ' + ok.text, ok, 'table'
            return '等待明确的对局结算', None, None

        if titles:
            return '牌桌标题可见，等待发牌', None, None
        if labels & _DIALOG:
            return '等待弹窗关闭', None, None

        modes = labels & _MODES
        rooms = labels & _ROOMS
        anchored = bool(words) and all(v.anchored for v in words)
        # Sending the previous click does not prove that the page advanced.
        # OCR-only retries inherit just that action on the same canvas.
        def retry(label,stage):
            return (self._last and self._last[0]==(label,stage,w,h)
                    and self._stage==stage and monotonic()-self._last[1]<35)
        if modes:
            if (not (self._stage=='room' or anchored or retry(self.entry_steps[2],'queue'))
                    or rooms != {self.room} or self.room not in strong or labels & _HOME):
                return '房间或模式未确认', None, None
            mode = pick({self.mode + suffix for suffix in ('','风','场','风场')}, left=.30)
            if mode and len(strong & _MODES) >= 2:
                return self.room+' · ' + self.mode, mode, 'queue'
            return '等待明确的' + self.mode + '按钮', None, None
        if rooms:
            if ((self._stage=='ranked' or anchored or retry(self.entry_steps[1],'room'))
                    and len(strong & _ROOMS) >= 2 and not labels & _HOME):
                selected = pick({self.room}, left=.30)
                # The cropped fourth row at the lower edge can still be
                # legible to whole-frame OCR while its button is clipped.
                if selected and not anchored and self.room in ROOM_TIERS[2:] and selected.y>.795*h:
                    return '等待段位场房间列表', None, None
                if selected:
                    return '选择'+self.room, selected, 'room'
                head=pick({'段位场'},left=.48)
                gold=pick({'金之间'},left=.48)
                if (anchored and head and gold and self.room not in rooms
                        and labels==rooms|{'段位场'} and len(words)==len(labels)):
                    # Drag only if the target falls outside the visible
                    # area. A failed read of a visible row isn't a scroll.
                    delta=(gold.y-head.y)*684/h+104*(ROOM_TIERS.index(self.room)-2)
                    if delta<64 or delta>371:
                        action='向下滚动房间列表' if delta>371 else '向上滚动房间列表'
                        x=head.x-round(80*h/684)
                        y=head.y+round((275 if delta>371 else 115)*h/684)
                        return action,_Word(action,1.,x,y,True),'ranked'
            return '等待段位场房间列表', None, None
        if '段位场' in strong and strong & _HOME:
            rank = pick({'段位场'}, left=.48, top=.08, bottom=.88)
            # A player's stats tabs also say 段位场 / 友人场 side by side.
            # Only the vertical menu on the right is the home screen.
            if rank and any(v.text in _HOME and v.confidence >= .84
                            and v.y > rank.y + .045*h and abs(v.x-rank.x) < .18*w
                            for v in words):
                self._verified = None
                return '进入段位场', rank, 'ranked'
        return '等待大厅、结算或发牌', None, None

    def rank_stalled(self):
        """A gap in observations never counts as time on the results screen."""
        window=self._rank_window
        if not window:return False
        start,last,_=window
        return last-start>=90 and 0<=monotonic()-last<2

    def observe(self, img):
        """Return (label, client point or None). No side effects on the client."""
        self._prior = None
        previous,self._rank_window=self._rank_window,None
        start = monotonic()
        if self._stage in ('ranked','room') and start - self._entered > 35:
            self._stage = 'unknown'
            self._candidate = None
        if not _valid(img):
            self._candidate = None
            return '等待完整客户区', None
        h,w = img.shape[:2]
        try:
            rematch=self._rematch(img)
            if not rematch:words=self._words(img)
        except Exception as exc:
            self._candidate = None
            return '本机大厅识别异常 · ' + type(exc).__name__, None
        now = monotonic()
        if now - start > 5.:
            self._candidate = None
            return '识别耗时较长，重看大厅', None
        if rematch:
            label,target,following='确认匹配 · '+self.expected,rematch,'queue'
        else:
            label, target, following = self._decide(words, w, h)
            # An ignored tap and a failed OCR read can alternate indefinitely.
            # Count the actual standings, independent of the text or tap count.
            if (not self.mismatch and any(v.text in ('最终顺位','顺位待核') for v in words)
                    and _rank_layout(img) and _rank_coins(img)):
                since=now
                if previous and previous[2]==(w,h) and 0<=now-previous[1]<=6:
                    since=previous[0]
                self._rank_window=(since,now,(w,h))
        if not target:
            self._candidate = None
            return label, None
        key = (label, following, w, h)
        if self._last and self._last[0] == key and now - self._last[1] < 5:
            self._candidate = None
            return '等待界面切换', None
        old = self._candidate
        self._candidate = (key, target, now)
        if not (old and old[0] == key and now - old[2] <= 8
                and max(abs(old[1].x-target.x), abs(old[1].y-target.y)) <= .015*h):
            return label + ' · 等待第二帧', None
        self._candidate = None
        self._prior = self._stage, self._entered, self._verified, self._last
        self._last = key, now
        self._stage, self._entered = following, now
        if label==REWARD_ACTION:
            self._verified=now
        if following != 'table':
            self._verified = None
            self.seen_title=''
        return label, (target.x, target.y)

    def recheck_queue(self,img,label,point):
        """Revalidate room-specific menu actions on the actual dispatch frame."""
        if label not in (*self.entry_steps,*ROOM_SCROLL,self.expected+' · 再来一场','确认匹配 · '+self.expected):
            return True
        if not _valid(img):return False
        probe=copy(self)
        if self._prior is not None:
            probe._stage,probe._entered,probe._verified,probe._last=self._prior
        start=monotonic()
        try:
            if label.startswith('确认匹配'):
                target=probe._rematch(img)
            else:
                words=probe._words(img)
                if label.endswith(' · 再来一场') and not any(
                        v.text==self.expected and v.confidence>=.90 and not v.from_table for v in words):
                    return False
                actual,target,_=probe._decide(words,img.shape[1],img.shape[0])
                if actual!=label:return False
                if ((label in ROOM_SCROLL or label==self.entry_steps[2] or
                     (label in self.entry_steps and probe._last and probe._last[0][0]==label))
                        and _layout(img,probe._engine)):
                    # Menu contours can survive behind a matching overlay.
                    # Read the current frame for vetoes before repeating.
                    if any(v.text in _DIALOG or any(t in v.text for t in _QUEUED+_BLOCK)
                           for v in probe._ocr_words(img)):
                        return False
            return bool(target and (target.x,target.y)==point and monotonic()-start<2.)
        except (ValueError,RuntimeError,TypeError,OSError,cv2.error):
            return False

    def not_sent(self):
        """Roll back a suggestion rejected by the caller's fresh-frame checks."""
        if self._prior is not None:
            self._stage, self._entered, self._verified, self._last = self._prior
            self._prior = self._candidate = None
