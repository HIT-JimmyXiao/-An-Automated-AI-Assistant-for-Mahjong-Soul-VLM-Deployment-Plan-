"""Map verified table detections to client pixels. No input or window control.

The normalised camera is 2560 x 1369. Points are properties of a single frame
and must never be re-used blindly after drawing, calling or resizing.
"""
import cv2
import numpy as np

from actions import own_kans, reactions
from engine import Board, INDEX, counts, waits, same_river_faces


def _map(src, edge, x, y):
    height, width = src.shape[:2]
    px, py = round((x - edge) * width / round(width * 1369 / height)), round(y * height / 1369)
    return (px, py) if 0 <= px < width and 0 <= py < height else None


def own_turn(a):
    """The gold bar next to the bottom score, independent of the 14th tile."""
    blue, green, red = cv2.split(a[632:645, 1230:1330])
    # Under the countdown pulse the marker fades almost to gray, but still
    # has red above blue across its entire width. Inactive bars are blue-gray.
    return bool(np.mean((red > 116) & (green > 93) & (cv2.subtract(red, blue) > 9)) > .56)


# A 14x8 summary of light strokes in the two observed Traditional Chinese
# "跳過" fonts. Unity/WebGL and the Windows client use different glyphs.
_SKIP_SHAPES = (np.array([
    (0, 0, 0x1810, 0x141c, 0x165c, 0x1124, 0x011c, 0),
    (0, 0x0a04, 0x0f0e, 0x1f22, 0x0f26, 0x1b26, 0x0102, 0),
])[:, :, None] >> np.arange(13, -1, -1)) & 1

_DRAW_SHAPE = (np.array((0, 0x0c18, 0x0c38, 0x2c1c, 0x2c74, 0x7d3c, 0, 0))
               [:, None] >> np.arange(15, -1, -1)) & 1
_KAN_SHAPE = (np.array((0, 0, 0x02c0, 0x0740, 0x07e0, 0x07c0, 0x0020, 0))
              [:, None] >> np.arange(15, -1, -1)) & 1
_WIN_SHAPE = (np.array((0,0,0x0300,0x0f00,0x0378,0x07f8,0x0fd8,0x0578,0,0,0,0))
              [:,None] >> np.arange(15,-1,-1)) & 1


def _win_banner(a,x):
    """The WebGL 和 has gold letters and a red base with equal B and G."""
    b,g,r=cv2.split(a[980:1097,x-122:x+122].astype(np.int16))
    base=(r-b>65)&(r-g>52)&(abs(g-b)<18)
    if base[-27:].mean()<.43 or base.sum()<6300:return False
    b,g,r=cv2.split(a[955:1091,x-96:x+96].astype(np.int16))
    ink=(r>202)&(g>108)&(r-b>83)&(g-b>42)
    if not 1800<=ink.sum()<=8800:return False
    bits=cv2.resize(ink.astype(np.uint8)*255,(16,12),interpolation=cv2.INTER_AREA)>81
    return np.count_nonzero(bits!=_WIN_SHAPE)<=18


def _skip(a, x):
    # Test the banner backing AND the arrangement of light writing. Animating
    # hands and sleeves have similar totals of dark, skin and white pixels.
    blue, green, red = cv2.split(a[970:1090, x-105:x+105].astype(np.int16))
    gray = (red < 105) & (abs(red-blue) < 10) & (abs(green-blue) < 10)
    if gray[-32:].mean() < .38:
        return False
    light = (blue > 126) & (green > 161) & (red > 115) & (green+red+blue > 464)
    bits = cv2.resize(light.astype(np.uint8)*255, (14, 8), interpolation=cv2.INTER_AREA) > 85
    err = np.count_nonzero(bits != _SKIP_SHAPES, axis=(1, 2))
    return bool(err.min() <= 14 and 12 <= bits.sum() <= 45)


def _action(a, x, full):
    # Fixed spacing from the skip banner. Each action needs both high-contrast
    # text in the upper half and a solid backing in the expected hue.
    B, G, R = cv2.split(a[980:1097, x-122:x+122].astype(np.int16))
    # WebGL 槓 can be redder than blue. Distinguish its single glyph from
    # the two glyphs of 流局 on a similar mauve backing.
    mauve = (B-G > 22) & (R-G > 22) & (abs(B-R) < 20) & (B > 88)
    base, pixels = mauve[-24:].mean(), mauve.sum()
    if base > .45 and pixels > 5800:
        blue, green, red = cv2.split(a[965:1093, x-112:x+112])
        strokes = ((blue > 155) & (red > 143) & (green > 121)).astype(np.uint8)
        bits = cv2.resize(strokes*255, (16, 8), interpolation=cv2.INTER_AREA) > 80
        halves = min(strokes[:, :112].sum(), strokes[:, 112:].sum())
        if (abs(x - 1347) <= 6 and halves > 1350
                and np.count_nonzero(bits != _DRAW_SHAPE) <= 15):
            return '流局'
        if (base > .55 and pixels > 8500 and halves > 900
                and np.count_nonzero(bits != _KAN_SHAPE) <= 7):
            return '杠'
    ink = (B > 115) & (G > 153) & (R > 104) & (B+G+R > 458)
    if ink[:96, 30:-30].sum() < 1080:
        return None
    chi = (G-B > 10) & (G-R > 27) & (G > 53) & (B < 90) & (R < 55)
    scores = {
        '吃': min(chi.sum()/4750, chi[:70].sum()/1150, chi[-27:].sum()/2750),
        '碰': ((B-G > 24) & (B-R > 62) & (B > 100) & (R < 90)).sum()/6600,
        '杠': ((B-G > 35) & (R-G > 28) & (B-R > 8) & (B > 95)).sum()/4400,
        '立直': ((R-B > 90) & (R-G > 52) & (G-B > 15)).sum()/5900,
        '自摸' if full else '荣和': ((R-B > 40) & (R-G > 61) & (B-G > 9)).sum()/4800,
    }
    first, second = sorted(scores, key=scores.get, reverse=True)[:2]
    if scores[first] < 1 or scores[first] < 1.32 * scores[second]:
        return None
    return first


def buttons(a, full):
    """Find all distinct, contiguous, confidently identified action banners."""
    # On WebGL rounding and dynamic resolution move the text by a few pixels.
    shift = next((s for s in (0, -6, 6, -10, 10) if _skip(a, 1715+s)), None)
    if shift is None:
        return {}
    out = {'跳过': (1715+shift, 1050)}
    # Check every slot before parsing optional adjacent calls. A missing
    # chi/pon label must never cause a visible win to become a pass.
    for x in (1347,980,613):
        if any(_win_banner(a,x+s) for s in dict.fromkeys((shift,0,-6,6))):
            out['自摸' if full else '荣和']=(x+shift,1050)
            return out
    for center in (1347, 980, 613):
        x = center+shift
        action = _action(a, x, full)
        if not action:
            break
        if action in out:
            # The player's avatar lies under the third slot. Never replace two
            # distinct, already confirmed actions with that duplicate.
            if center == 613:
                break
            return {'跳过': out['跳过']}
        out[action] = (x, 1050)
        if action == '流局':
            break
    return out


def _prompt_points(src):
    """Read all visible banners in canvas pixels, without inferring legality."""
    from vision import normalized, WaitForTable
    if not isinstance(src, np.ndarray) or src.ndim != 3 or src.shape[2] != 3:
        return {}
    try:
        a, edge = normalized(src)
    except WaitForTable:
        return {}
    raw = buttons(a, own_turn(a))
    return {name: _map(src, edge, *point) for name, point in raw.items()}


def verify_kan_prompt(before, current, offered, label, point):
    """A stable skip or pon pixel alone cannot verify a multi-action offer."""
    action = '杠' if label.startswith(('大明杠', '暗杠', '加杠', '杠')) else next(
        (name for name in ('跳过', '碰', '吃', '立直') if label.startswith(name)), None)
    if not {'杠', '跳过', action}.issubset(offered):
        return False
    old, new = _prompt_points(before), _prompt_points(current)
    if old.keys() != new.keys() or not set(offered).issubset(new):
        return False

    def near(p, q):
        return bool(p and q and max(abs(x-y) for x, y in zip(p, q)) <= 12)

    return near(point, new[action]) and all(near(old[k], new[k]) for k in old)


def prompt_fallback(src, *, allow_riichi_pass=False):
    """Resolve only an unambiguous win/skip pair on a confirmed table frame.

    No hand detection is needed. The caller is still responsible for checking
    room identity and matching a second frame before sending any input.
    """
    raw = _prompt_points(src)
    if len(raw) < 2:
        return '', None
    # Prefer a visible winning action over passing, even if the hand classifier
    # missed an occluded tile. Unknown colors cannot trigger any action.
    name = '自摸' if '自摸' in raw else '荣和' if '荣和' in raw else '跳过'
    # A transiently unreadable hand must not turn a riichi offer into Pass.
    # The ranked decision path can still choose to play damaten explicitly.
    if name == '跳过' and '立直' in raw and not allow_riichi_pass:
        return '', None
    dest = raw[name]
    return (name, dest) if dest else ('', None)


def _hand_boxes(details):
    return sorted(((box, t, p) for area, box, t, p in details if area == 'hand'),
                  key=lambda v: v[0][0] + v[0][2]/2)


def _clear_hand(hand, boxes):
    if not boxes or hand != [t for box, t, p in boxes]:
        return False
    prev = None
    for j, ((x, y, w, h), tile, prob) in enumerate(boxes):
        if prob < .78 or not (94 <= w <= 132 and 143 <= h <= 197 and 1099 <= y <= 1198):
            return False
        center = x+w/2
        max_gap = 172 if j == len(boxes)-1 and len(boxes)%3 == 2 else 137
        if prev is not None and not 105 <= center-prev <= max_gap:
            return False
        prev = center
    return True


def attach(src, a, edge, board, details):
    """Attach non-serialised, frame-local input hints to a visual Board."""
    b = board
    b._hand_points, b._buttons = [], {}
    b._own_turn = own_turn(a)
    b._client_size = (src.shape[1], src.shape[0])
    b._candidate_points = {label: _map(src, edge, x, y)
                           for label, (x, y) in getattr(b, '_raw_buttons', {}).items()}
    if len(b._candidate_points) >= 2:
        b._buttons = {k: v for k, v in b._candidate_points.items()
                      if k in ('跳过', '荣和', '自摸') and v}
    if b.warnings or b.missing or b.check() or not b.kyoku or not b.indicators:
        return
    if '场风待校对' in b.notes or '自风待校对' in b.notes:
        return
    boxes = _hand_boxes(details)
    if not _clear_hand(b.hand, boxes):
        return
    points = [_map(src, edge, x+w/2, y+h/2) for (x, y, w, h), _, _ in boxes]
    if any(p is None for p in points):
        return
    b._hand_points = points
    # Keep the actual visible slots, before Tracker can fill an occluded row.
    # These normalized coordinates never enter Board.public() or the log.
    if b._own_turn and len(b.hand)%3 == 2:
        slots = sorted((round((y-690)/90), x+w/2, y+h/2, tile)
                       for area, (x,y,w,h), tile, _ in details if area == 0)
        b._river_slots = tuple((x,y,t) for _,x,y,t in slots)
    refresh_buttons(b)


def refresh_buttons(b):
    """Revalidate a visual offer after river history has established its owner."""
    raw = getattr(b, '_candidate_points', {})
    if not raw or not getattr(b, '_hand_points', None):
        return
    # A visual button only becomes an action if it agrees with the rules and
    # current seat. An unknown action never gets a coordinate by exclusion.
    allowed = {'跳过'}
    if len(b.hand)%3 == 2 and b._own_turn:
        if '流局' in raw:
            from actions import kyuushu
            if kyuushu(b):
                allowed.add('流局')
        if not b.riichi[0] and not b.open_hand() and b.left >= 4 and not b.banned:
            if (not b.scores or b.scores[0] >= 1000) and any(
                    waits(tuple(counts(b.hand[:j]+b.hand[j+1:])))[0] == 0 for j in range(len(b.hand))):
                allowed.add('立直')
        if any(own_kans(b)):
            allowed.add('杠')
        shanten, shape = waits(tuple(counts(b.hand[:-1])))
        if shanten == 0 and INDEX[b.hand[-1]] in shape:
            allowed.add('自摸')
    elif b.incoming in (1, 2, 3) and not b._own_turn:
        for action, _, _, _ in reactions(b):
            allowed.add('杠' if action.endswith('杠') else action)
    b._buttons = {label: dest for label, dest in raw.items() if label in allowed and dest}


def _wait_panel(src):
    """Find the gold top and bottom rails of the navy wait preview."""
    from vision import normalized, WaitForTable
    try:
        a, _ = normalized(src)
    except WaitForTable:
        return None
    # The panel widens with the number of waits. Its upper edge can move
    # when a warning is shown. Ignore the decorative leaves at the corners.
    blue, green, red = cv2.split(a[720:1100,920:1640].astype(np.int16))
    gold = (red > 150) & (green > 100) & (red > blue+60) & (green > blue+30)
    navy = (blue < 82) & (green < 55) & (red < 50) & (blue > red+14)
    rails = np.flatnonzero(gold[:,290:430].mean(axis=1) > .80)
    upper, lower = rails[rails < 150], rails[rails > 343]
    # Two wait tiles and their counters can mask most of the lower
    # rail. Require its centre, the complete upper span and both faces.
    if len(upper)>=5 and len(lower)<2:
        middle=np.flatnonzero(gold[350:370,330:390].mean(axis=1)>.92)+350
        if (len(middle)>=2 and 120<=upper[0]<=130 and 128<=upper[-1]<=137
                and 228<=middle[0]-upper[0]<=241
                and gold[upper,175:550].mean()>.94
                and navy[upper[-1]+1:upper[-1]+10,290:430].mean()>.48
                and navy[middle[0]-10:middle[0],330:390].mean()>.35
                and all(cv2.countNonZero(cv2.inRange(a[880:1015,x:x+98],
                        (172,172,172),(255,255,255)))>5800 for x in (1155,1306))):
            return (1056,720+upper[0],1504,720+middle[-1])
    if len(upper) < 3 or len(lower) < 2:
        return None
    top, bottom = upper[-1], lower[0]
    if (navy[top+1:top+10,290:430].mean() < .55 or
            navy[bottom-8:bottom,290:430].mean() < .55):
        return None
    # Bound the continuous rail at the center, not unrelated gold UI.
    band = gold[lower].mean(axis=0) >= .5
    left = 360 - np.argmax(np.r_[~band[359::-1],True])
    right = 360 + np.argmax(np.r_[~band[360:],True])
    if left > 265 or right < 455:
        return None
    # The right corner has a leaf extending past the panel. Use the
    # shorter half of the centered rail plus the beveled corner width.
    half = min(360-left, right-360)+26
    if cv2.countNonZero(cv2.inRange(a[880:1015,1280-half:1280+half],
                                   (172,172,172),(255,255,255))) < 3000:
        return None
    return (1280-half, 720+upper[0], 1280+half, 720+lower[-1])


def _selected_slot(before, b, index, height):
    """A hover can move from a different face to the intended discard."""
    old, new = before._hand_points, b._hand_points
    if len(old) != len(new) or len(new) != len(b.hand) or len(new) < 2:
        return False
    if any(abs(x-px) > .012*height for (x,_),(px,_) in zip(old,new)):
        return False
    baseline = float(np.median([y for _,y in old])) if len(old)>2 else max(y for _,y in old)
    def raised(row):
        slots = []
        for i,(_,y) in enumerate(row):
            lift = (baseline-y)/height
            if .024 < lift < .06:
                slots.append(i)
            elif abs(lift) > .012:
                return None
        return slots
    prior = raised(old)
    return prior is not None and len(prior) <= 1 and raised(new) == [index]


def _covered_wait(src, before, b, index):
    """Only the selected tenpai tile can explain a missing river under the HUD."""
    from melds import own_river_size
    old = getattr(before, '_river_slots', ())
    fresh = getattr(b, '_river_slots', ())
    if (not old or not 6 <= len(fresh) < len(old)
            or before._client_size != b._client_size
            or before.hand != b.hand
            or any(not same_river_faces(r,s)
                   for r,s in zip(before.rivers[1:],b.rivers[1:]))
            or before.indicators != b.indicators or before.melds != b.melds
            or before.riichi != b.riichi or INDEX[b.hand[index]] in before.banned or b.incoming >= 0
            or len(old) != own_river_size(b)
            or [t for _,_,t in old] != before.rivers[0]
            or [t for _,_,t in fresh] != b.rivers[0]):
        return False
    if (b.hand[index] in b.hand[index+1:]
            or not _selected_slot(before,b,index,src.shape[0])
            or waits(tuple(counts(b.hand[:index]+b.hand[index+1:])))[0] != 0):
        return False
    panel = _wait_panel(src)
    if not panel:
        return False
    left,top,right,bottom = panel
    j = 0
    for x,y,tile in old:
        if j < len(fresh) and abs(fresh[j][0]-x) <= 12 and abs(fresh[j][1]-y) <= 14:
            if not same_river_faces((tile,), (fresh[j][2],)):
                return False
            j += 1
        elif not (left <= x <= right and top <= y <= bottom):
            return False
    return j == len(fresh)


def verify_discard(src,key,point,model,before=None,*,post_call=None,blocked=None):
    """Re-read the exact live hand and turn before a repeated discard."""
    from vision import WaitForTable
    from engine import title
    def reject(reason):
        if blocked:blocked(reason)
        return False
    try:
        b=(model.read(src,web=True,post_call=post_call) if post_call is not None
           else model.read(src,web=True))
    except WaitForTable:
        return reject('animation')
    if b._prompt or b._raw_buttons:return reject('prompt')
    if not b._own_turn or b.riichi[0]:return reject('turn')
    if (b.warnings or b.check()
            or not b._hand_points or len(b.hand)%3!=2 or b.missing
            or (b.round,b.kyoku,b.seat,b.honba,b.left,tuple(b.hand))!=key[:6]):
        return reject('hand')
    slots=[i for i,p in enumerate(b._hand_points)
           if max(abs(x-y) for x,y in zip(point,p))<=12]
    if (len(slots)!=1 or slots[0]!=getattr(b,'_covered_slot',slots[0])
            or '切'+title(b.hand[slots[0]])!=key[-1]
            or INDEX[b.hand[slots[0]]] in b.banned or slots[0] in getattr(b,'_blocked_slots',())):
        return reject('slot')
    if post_call is not None and (b.hand!=post_call.hand or b.banned!=post_call.banned
            or INDEX[b.hand[slots[0]]] in post_call.banned):
        return reject('hand')
    if same_river_faces(key[7][0],b.rivers[0]):return True
    if before is not None and same_river_faces(key[7][0],before.rivers[0]):
        if _covered_wait(src,before,b,slots[0]):return True
        if len(b.rivers[0])<len(before.rivers[0]):return reject('panel')
    return reject('river')


def verify_riichi_button(src, key, point, model):
    """Only repeat the declaration on a fresh, matching legal offer."""
    from vision import WaitForTable, normalized
    try:
        if model is None:
            # Banner-only callers already supplied two legal board reads.
            a, _ = normalized(src)
            if not own_turn(a):
                return False
            offered = _prompt_points(src)
        else:
            b = model.read(src, web=True)
            if (not b._own_turn or b.riichi[0] or b.warnings or b.missing or b.check()
                    or (b.round, b.kyoku, b.seat, b.honba, b.left, tuple(b.hand)) != key[:6]
                    or len(b.rivers[0]) > len(key[7][0])):
                return False
            offered = b._buttons
    except WaitForTable:
        return False
    dest = offered.get('立直')
    return bool(dest and '跳过' in offered and set(offered) == set(key[9])
                and max(abs(x-y) for x,y in zip(point, dest)) <= 12)


def riichi_probe(src, before, discard, model):
    """Distinguish a missed declaration, an active picker and a changed turn.

    The game dims every tile that cannot be discarded. The ordinary hand
    detector consequently sees only the bright subset. Require the back arrow,
    unchanged round, turn marker and a fresh tile classification at the same
    physical hand slot, including the red/ordinary five distinction.
    """
    from vision import normalized, read_center, regions, WaitForTable
    points = getattr(before, '_hand_points', ())
    if (discard not in before.hand or len(points) != len(before.hand)
            or getattr(before, '_client_size', None) != (src.shape[1], src.shape[0])
            or '立直' not in getattr(before, '_buttons', {})):
        return '结束', None
    try:
        a, edge = normalized(src)
    except WaitForTable:
        return '等待', None
    now = Board()
    read_center(a, now)
    B, G, R = cv2.split(a[1013:1133, 1825:1956].astype(np.int16))
    dark = (B < 82) & (G < 50) & (R < 45) & (B > R+16)
    golden = (R > 170) & (G > 116) & (R > B+70) & (G > B+24)
    arrow = dark.mean() >= .24 and golden.mean() >= .18
    if now.warnings or now.left < 0 or not now.kyoku:
        return ('立直选牌' if arrow else '等待'), None
    if now.riichi[0] or (now.seat, now.round, now.kyoku, now.left) != (
            before.seat, before.round, before.kyoku, before.left):
        return '结束', None
    if not own_turn(a):
        # A countdown pulse can hide the turn bar while the back arrow is
        # still present. Preserve intent here, but never authorize a click.
        return ('立直选牌' if arrow else '结束'), None
    raw = buttons(a, True)
    if raw:
        if '立直' in raw and '跳过' in raw and not {'自摸', '荣和'} & raw.keys():
            return '立直', _map(src, edge, *raw['立直'])
        return '等待', None
    if not arrow:
        return '等待', None
    for area, _, (x, y, w, h), _, _ in regions(a, edge):
        if area != 'hand':
            continue
        point = _map(src, edge, x+w/2, y+h/2)
        if not point:
            continue
        slots = [i for i, (px, py) in enumerate(points) if abs(point[0]-px) < src.shape[0]*.022]
        if len(slots) != 1 or before.hand[slots[0]] != discard:
            continue
        name, probability = model.predict([a[y:y+h, x:x+w]])[0]
        if name == discard and probability >= .78:
            return '立直选牌', point
    # A visible back arrow is evidence that we are still in the picker even
    # if animation has temporarily hidden the desired tile.
    return '立直选牌', None


def riichi_point(src, before, discard, model):
    """Return only a positively recognized discard, never the offer button."""
    stage, point = riichi_probe(src, before, discard, model)
    return point if stage == '立直选牌' else None
