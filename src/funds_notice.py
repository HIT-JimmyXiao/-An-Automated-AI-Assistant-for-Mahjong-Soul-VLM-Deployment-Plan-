"""Recognize ranked entry failures without authorizing a purchase.

The caller must establish a recent room selection or match request
and confirm the same result in the current frame immediately before input.
A result with point=None is a toast and only changes the requested room.
"""
import re
from functools import lru_cache

import cv2
import numpy as np

from lobby import ROOM_TIERS, _norm, _room_layout, _valid
import recovery


FUNDS = '银之间铜币不足 · 改选铜之间'
DENIED = '关闭入场提示'
LOCKED = '段位不符 · 返回段位场'
_TRAD = str.maketrans('數夠請參選擇試關閉當於擁該戲繼續簡單滿', '数够请参选择试关闭当于拥该戏继续简单满')
# An amount, an unavailable rank, or the word 不足 alone is not evidence.
_SHORTAGE = re.compile(
    r'(?:嗨呀|很抱歉|抱歉|提示|匹配失败|无法匹配|无法进入银之间)?'
    r'(?:由于)?(?:您|你)?(?:当前|目前|现在)?(?:持有|所持|拥有)?的?'
    r'(?:铜币|金币|入场费|入场铜币|入场金币)(?:数量|余额|持有量)?'
    r'(?:不足|不够|不充足|低于入场要求|未达到入场要求)')
_INFO = re.compile(
    r'(?:无法入场请去更简单的场次|以?进入(?:该|此|本)?(?:房间|场次|银之间)|'
    r'(?:无法|不能|不足以)(?:进行|继续|进入|匹配|参与|参加|开始)'
    r'(?:该|此|本)?(?:房间|场次|银之间|段位场|对局|游戏|比赛|匹配)?|'
    r'请选择其他(?:房间|场次)|请稍后再试)?')
_LOCKED = {'段位不符','段位不足','段位不匹配','段位过高','段位过低','未达段位要求'}
_REJECTED = re.compile(
    r'(?:嗨呀|很抱歉|抱歉|提示|匹配失败)?(?:您|你)?(?:当前|目前)?的?'
    r'(?:段位不符|段位不足|段位不匹配|段位过高|段位过低|未达段位要求|场次已满|房间已满)'
    r'(?:无法入场|无法进入(?:该|此|本)?(?:房间|场次))?'
    r'(?:请选择其他(?:房间|场次)|请稍后再试)?')


def _clean(text):
    return re.sub('[,!、;]', '', _norm(text).translate(_TRAD))


def _panel(img):
    """Two known navy-and-gold dialog sizes, including the two-button forms."""
    for small, left, right, top, bottom in (
            (True, 770, 1797, 383, 985), (False, 580, 1975, 250, 1120)):
        width = (right-left)//2-60
        rails = ((1280, top, width, 8, 1), (1280, bottom, width, 8, 1),
                 (left, 684, 8, 236, 0), (right, 684, 8, 236, 0))
        if not all(recovery._gold(recovery._crop(img, x, y, dx, dy)).mean(axis=axis).max() > .91
                   for x, y, dx, dy, axis in rails):
            continue
        b, g, r = cv2.split(recovery._crop(img, 1280, 646, width, 161)[::5, ::6].astype(np.int16))
        if ((b >= 38) & (b < 90) & (g < 62) & (r < 50) & (b-r > 18)).mean() >= .72:
            return 'small' if small else 'large'
    return None


def _lines(img, box, *, toast=False):
    """Bound every body line including colored warnings before reading text."""
    k = img.shape[0]/1369
    x, y, dx, dy = box
    body = recovery._crop(img, x, y, dx, dy)
    mask = (body[:, :, 1] > 95) | (body[:, :, 2] > 125)
    rows = np.flatnonzero(mask.sum(axis=1) >= max(1, round(2*k)))
    if not len(rows):
        return []
    runs = np.split(rows, np.flatnonzero(np.diff(rows) > max(2, round(7*k)))+1)
    if len(runs) > (1 if toast else 4):
        return []
    boxes = []
    for line in runs:
        top, bottom = int(line[0]), int(line[-1])+1
        cols = np.flatnonzero(mask[top:bottom].any(axis=0))
        left, right = int(cols[0]), int(cols[-1])+1
        if (not 18*k <= bottom-top <= 77*k or right-left < 18*k
                or left < 2*k or body.shape[1]-right < 2*k):
            return []
        cx = round(x + (left+right-body.shape[1])/(2*k))
        cy = round(y + (top+bottom-body.shape[0])/(2*k))
        boxes.append((cx, cy, round((right-left)/(2*k))+9, round((bottom-top)/(2*k))+7))
    return boxes


def _message(img, lobby, boxes):
    if not boxes:
        return ''
    words = lobby._fixed_words(img, boxes)
    if len(words) != len(boxes) or any(not text or not .9 <= conf <= 1. for text, conf in words):
        return ''
    return _clean(''.join(t for t, _ in words))


def _glyph(mask):
    x,y,w,h = cv2.boundingRect(mask)
    small = cv2.resize(mask[y:y+h,x:x+w].astype(np.float32),(20,20),interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(small,(3,3),.8)


@lru_cache(maxsize=1)
def _coin_glyphs():
    # Build references from locally installed typefaces. Pillow ships with
    # RapidOCR. Missing optional fonts disable this fallback only.
    from PIL import ImageFont
    samples = []
    for name in ('msjhbd.ttc','msjh.ttc','msyhbd.ttc','simhei.ttf','NotoSansSC-VF.ttf'):
        for size in (22,24,44,52):
            try:
                font = ImageFont.truetype(name,size)
            except OSError:
                continue
            for text in ('銅幣','金幣'):
                pair = []
                for c in text:
                    mask = font.getmask(c,mode='L')
                    a = np.asarray(mask,dtype=np.uint8).reshape(mask.size[::-1])
                    pair.append(_glyph((a>90).astype(np.uint8)))
                samples.append((text,pair))
    return samples


def _resolve_coins(img,boxes,message):
    # PP-OCR may return just 不足 at .99 confidence for 銅幣不足. Never use
    # that suffix without checking both adjacent glyphs at the missing slot.
    if not boxes or _SHORTAGE.match(message):
        return message
    m = re.fullmatch(r'(.*?)[铜金鋼]?币?(不足.*|不够.*)',message)
    if not m or not _SHORTAGE.match(m[1]+'铜币'+m[2]):
        return message
    patch = recovery._crop(img,*boxes[0])
    mask = ((patch[:,:,1]>115)|(patch[:,:,2]>142)).astype(np.uint8)
    cols = np.flatnonzero(mask.any(axis=0))
    k = img.shape[0]/1369
    start = len(m[1])
    runs = np.split(cols,np.flatnonzero(np.diff(cols)>max(1,round(3*k)))+1)
    # The comma after 嗨呀 survives in the pixels but not the normalized
    # text. Skip that one narrow punctuation mark, never a full character.
    if (m[1]=='嗨呀' and len(runs)>start and len(runs[start])<13*k
            and cv2.boundingRect(mask[:,runs[start][0]:runs[start][-1]+1])[3]<20*k):
        start+=1
    if len(runs)<start+2:
        return message
    pair = []
    for run in runs[start:start+2]:
        if not 22*k <= run[-1]-run[0]+1 <= 65*k:
            return message
        pair.append(_glyph(mask[:,run[0]:run[-1]+1]))
    for text,refs in _coin_glyphs():
        if all(cv2.matchTemplate(a,b,cv2.TM_CCOEFF_NORMED)[0,0] >= .75
               for a,b in zip(pair,refs)):
            return m[1]+_clean(text)+m[2]
    return message


def _cancel(img, lobby, y):
    """The blue button must itself read Cancel or Close, never Confirm."""
    for x in (1503, 1053):
        b, g, r = cv2.split(recovery._crop(img, x, y, 150, 33).astype(np.int16))
        if ((b > 90) & (b-r > 35) & (b-g > 20)).mean() < .76:
            continue
        if _message(img, lobby, [(x,y,104,36)]) in ('取消','关闭'):
            return x,y
    return None


def _close(img, x, y):
    """The gray X is well outside the affirmative button region."""
    patch = cv2.resize(recovery._crop(img,x,y,35,35), (70,70))
    b,g,r = cv2.split(patch.astype(np.int16))
    mark = (r>72) & (r<142) & (b-r>5) & (b-r<40) & (g>r) & (b>g)
    i,j = np.indices(mark.shape)
    expected = (np.abs(np.abs(i-34.5)-np.abs(j-34.5))<9) & (np.maximum(abs(i-34.5),abs(j-34.5))<=25)
    return (mark & expected).sum() / (mark | expected).sum() > .62


def _dialog(img, lobby, size):
    small = size == 'small'
    box = (1280,648,470,158) if small else (1280,660,650,241)
    boxes = _lines(img, box)
    message = _resolve_coins(img,boxes,_message(img,lobby,boxes))
    match = _SHORTAGE.match(message)
    rank=bool(_REJECTED.fullmatch(message))
    if not (match or rank) or any(v in message for v in ('铜之间','金之间','玉之间','王座之间','三人','友人场','活动场','勾玉')):
        return None
    y = 876 if small else 1007
    point = _cancel(img,lobby,y)
    cross = (1724,448) if small else (1890,306)
    if not point and _close(img,*cross):
        point = cross
    if not point:
        # Only the complete non-transactional notice with one centered,
        # visually verified Confirm control may use a gold button.
        if rank or not small or not _INFO.fullmatch(message[match.end():]) or not recovery.modal_shape(img):
            return None
        if not recovery._matches(img, recovery._RETRY[-1:]):
            return None
        for side in (-1,1):
            if (recovery._gold(recovery._crop(img,1280+side*310,y,98,30)).mean() > .08
                    or (recovery._crop(img,1280+side*100,y,39,22)[:,:,1] < 115).mean() > .05):
                return None
        point = (1280,y)
    h,w = img.shape[:2]
    label=FUNDS if match and lobby.room=='银之间' else DENIED
    return label, (round(w/2+(point[0]-1280)*h/1369), round(point[1]*h/1369))


def _toast(img, lobby):
    # Centered, short-lived notice on a dark stripe. Never click a toast.
    b,g,r = cv2.split(recovery._crop(img,1280,684,520,58)[::3,::3])
    if ((b<115) & (g<90) & (r<90)).mean() < .74:
        return None
    boxes = _lines(img,(1280,684,520,58),toast=True)
    if not boxes or abs(boxes[0][0]-1280)>75 or boxes[0][2]<55:
        return None
    menu = [v.text for v in _room_layout(img,getattr(lobby,'_engine',None))]
    ranked=(len(menu)>=3 and menu[0]=='段位场' and lobby.room in menu
            and all(room in ROOM_TIERS for room in menu[1:]))
    if not ranked and menu != [lobby.room,'四人东','四人南','三人东']:
        return None
    message = _resolve_coins(img,boxes,_message(img,lobby,boxes))
    match = _SHORTAGE.match(message)
    if match and _INFO.fullmatch(message[match.end():]):
        return (FUNDS if lobby.room=='银之间' else DENIED), None
    if _REJECTED.fullmatch(message):
        return DENIED,None
    return None


def detect(img, lobby):
    """Return (FUNDS, safe dismiss point or None for a toast), or no result."""
    if (not _valid(img) or getattr(lobby,'room',None) != '银之间'
            or getattr(lobby,'mode',None) not in ('四人东','四人南')):
        return None
    return entry_notice(img,lobby)


def entry_notice(img,lobby):
    """Only for a recent, verified attempt in the named ranked room."""
    if (not _valid(img) or lobby.room not in ROOM_TIERS
            or lobby.mode not in ('四人东','四人南')):
        return None
    try:
        size = _panel(img)
        return _dialog(img,lobby,size) if size else _toast(img,lobby)
    except (ValueError, TypeError, AttributeError, RuntimeError, OSError, ImportError, cv2.error):
        return None


def back_from_silver(img, lobby):
    """Locate the silver mode menu's Back button after a switch to bronze."""
    if (not _valid(img) or getattr(lobby,'room',None) != '铜之间'
            or getattr(lobby,'mode',None) not in ('四人东','四人南')):
        return None
    try:
        if _panel(img):
            return None
        menu = _room_layout(img)
        if [v.text for v in menu] != ['银之间','四人东','四人南','三人东']:
            return None
        return _back(img,lobby,menu[0])
    except (ValueError, TypeError, AttributeError, RuntimeError, OSError, cv2.error):
        return None
    return None


def _back(img,lobby,heading):
    h,w=img.shape[:2]
    k=h/1369
    x=round(1280+(heading.x-w/2)/k)-204
    y=round(heading.y/k)-2
    if (recovery._gold(recovery._crop(img,x-80,y,14,30)).mean() < .12
            or recovery._gold(recovery._crop(img,x,y,60,30)).mean() < .1):
        return None
    if _message(img,lobby,[(x,y,60,32)]) == '返回':
        return round(w/2+(x-1280)*k),round(y*k)
    return None


def mode_back(img, source, *, locked=False):
    """Verify the selected heading and Back. Never press a disabled game row."""
    if not _valid(img) or _panel(img) or recovery.modal_shape(img):
        return None
    if locked:
        # Refused four-player rows are marked with orange text. Avoid
        # running another menu recognizer on every normal game frame.
        h,w=img.shape[:2]
        row=510 if source.mode=='四人东' else 718
        y=round(row*h/1369)
        d=round(25*h/1369)
        b,g,r=cv2.split(img[y-d:y+d,round(.49*w):round(.93*w):2].astype(np.int16))
        if ((r>142)&(r-g>55)&(g-b>8)).mean()<.007:
            return None
    heading=source.mode_heading(img)
    if not heading or heading.text!=source.room or not heading.anchored:
        return None
    if locked:
        k=h/1369
        x=round(1280+(heading.x-w/2)/k)-14
        y=round(heading.y/k)+(168 if source.mode=='四人东' else 376)
        b,g,r=cv2.split(recovery._crop(img,x,y,85,24).astype(np.int16))
        if ((r>142)&(r-g>55)&(g-b>8)).mean()<.08:
            return None
        lines=source._fixed_words(img,[(x,y,90,27),(x,y,104,31)])
        if (len(lines)!=2 or _clean(lines[0][0]) not in _LOCKED or
                _clean(lines[1][0])!=_clean(lines[0][0]) or min(v for _,v in lines)<.92):
            return None
    return _back(img,source,heading)
