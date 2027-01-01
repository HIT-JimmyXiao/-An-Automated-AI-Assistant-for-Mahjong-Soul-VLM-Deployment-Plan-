"""Read the room name on a centered WebGL table. No window or input access."""
from base64 import b64decode

import cv2
import numpy as np


def _unpack(code):
    # Four luminance levels, packed four pixels to a byte.
    values = np.frombuffer(b64decode(code), np.uint8)
    return ((values[:, None] >> (6, 4, 2, 0)) & 3).reshape(20, 20).astype(np.float32)


# Only the first printed character, not the surrounding table or player data.
_GLYPHS = {
    '铜': _unpack('AAAAAAAAAAAAAAAUAAAAAD0AWQAAfpbrgAC1kUeAAeVlZ4AB/2bngAKuZVeABW9qu4AAvm97gABuqrvAAJ5mp8AAb6QHwAC+ZBvAAKQQG4AAAAAFQAAAAAAAAAAAAAAAAAAAAA=='),
    '银': _unpack('AAAAAAAAAAAAAAAQAFAAAHlq9AAAuq/0AAHlbrAAAekv4AAC/S7gAAZub9AACr5vRQAVuW5vQAFqaukAAa9p9AAAb2i+QAL5Ka+QAZAuR+AAACkBQAAAAAAAAAAAAAAAAAAAAA=='),
}
_MODES = ('四人东', '四人南')
_UNKNOWN = ('', 0.)


def _crop(img, x, dx, dy):
    """WebGL positions are relative to the horizontal center, including letterboxing."""
    h, w = img.shape[:2]
    k = h / 1369
    m = np.float32([[k, 0, w/2 + (x-dx-1280+.5)*k-.5],
                    [0, k, (267-dy+.5)*k-.5]])
    return cv2.warpAffine(img, m, (2*dx, 2*dy), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)


def _contrast(patch):
    b, g, r = cv2.split(patch.astype(np.float32))
    gold = .75*r + .5*(g-b)
    lo, hi = np.percentile(gold, [15, 95])
    return (np.clip((gold-lo)/max(hi-lo, 1), 0, 1)*255).astype(np.uint8)


def _first_letter(img):
    patch = _crop(img, 153, 32, 34)
    b, g, r = cv2.split(patch.astype(np.int16))
    if ((r > 45) & (g > 30) & (r-b > 20) & (g-b > 8)).mean() < .055:
        return ''
    tile = cv2.resize(_contrast(patch), (28, 28), interpolation=cv2.INTER_AREA).astype(np.float32)
    scores = []
    for room, ref in _GLYPHS.items():
        match = cv2.matchTemplate(tile, ref, cv2.TM_CCOEFF_NORMED)
        scores.append((float(match[2:7, 2:7].max()), room))
    (best, room), (other, _) = sorted(scores, reverse=True)
    return room if best >= .86 and best-other >= .14 else ''


def _advanced_title(img,ocr):
    """Gold, Jade and Throne must agree across two full table-title crops."""
    from lobby import _norm, ROOM_TIERS
    patch=_crop(img,274,168,28)
    b,g,r=cv2.split(patch.astype(np.int16))
    if ((r>45)&(g>30)&(r-b>20)&(g-b>8)).mean()<.04:return _UNKNOWN
    # 王座之間 has one extra character. Neither 之間 nor the game type
    # alone identifies a room, even if the client just selected that room.
    normal=_crop(img,274,149,26)
    high=cv2.cvtColor(_contrast(patch),cv2.COLOR_GRAY2BGR)
    crops=[normal,patch,high]
    lines,_=ocr.text_rec(crops)
    if not lines or len(lines)!=len(crops):return _UNKNOWN
    valid={room+'四人东' for room in ROOM_TIERS[2:]}
    hits=[]
    for raw,score in lines:
        word=_norm(raw)
        if any(v in word for v in ('三人','四人南','友人场','比赛场',*ROOM_TIERS[:2])):
            return _UNKNOWN
        if word in valid and .85<=score<=1.:
            hits.append((word,float(score)))
    if len(hits)<2 or len({t for t,_ in hits})!=1:return _UNKNOWN
    name,confidence=max(hits,key=lambda pair:pair[1])
    if confidence<.93 or any(room in _norm(t) and room not in name
                             for t,_ in lines for room in ROOM_TIERS):
        return _UNKNOWN
    return name,confidence


def read_title(img, ocr):
    """Return normalized title and OCR score, or ('', 0.) on disagreement."""
    from lobby import _norm
    if (not isinstance(img, np.ndarray) or img.dtype != np.uint8 or img.ndim != 3
            or img.shape[2] != 3 or img.shape[0] < 480
            or not 1.70 <= img.shape[1]/img.shape[0] <= 2.45):
        return _UNKNOWN
    room = _first_letter(img)
    if not room:
        return _advanced_title(img,ocr)
    # The recognizer often drops 銅, or reads it as 鋼. Neither reading
    # identifies a room. The suffix must independently specify the mode.
    tail = _crop(img, 298, 124, 26)
    high = cv2.cvtColor(_contrast(tail), cv2.COLOR_GRAY2BGR)
    full = _crop(img, 274, 149, 26)
    crops = [tail, high]
    if img.shape[0] < 760:
        # Recover the thin final strokes at low resolution without ever
        # treating a near miss (e.g. 束) as an actual mode.
        ink = _contrast(_crop(img, 296, 124, 23))
        boost = cv2.addWeighted(ink, 2., ink, 0., -127)
        crops.append(cv2.cvtColor(boost, cv2.COLOR_GRAY2BGR))
    crops.append(full)
    lines, _ = ocr.text_rec(crops)
    if not lines or len(lines) != len(crops):
        return _UNKNOWN
    matches = []
    observed_modes = set()
    for i, (raw, score) in enumerate(lines):
        word = _norm(raw)
        if any(t in word for t in ('金之间', '玉之间', '王座之间', '三人', '友人场', '比赛场')):
            return _UNKNOWN
        if any(t != room and t+'之间' in word for t in _GLYPHS):
            return _UNKNOWN
        for mode in _MODES:
            if mode in word:
                observed_modes.add(mode)
            if word == '之间'+mode or (i == len(crops)-1 and word == room+'之间'+mode):
                if .85 <= score <= 1.:
                    matches.append((mode, float(score)))
    if len(matches) < 2 or len(observed_modes) != 1:
        return _UNKNOWN
    confidence = max(c for _, c in matches)
    return (room+'之间'+matches[0][0], confidence) if confidence >= .93 else _UNKNOWN
