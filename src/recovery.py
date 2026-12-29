"""Read-only recognition of two specific in-game recovery dialogs."""
import cv2
import numpy as np

from lobby import _glyph, _norm, _valid


RECONNECT = '连接异常 · 确认重试'
RETURN = '自动摸切 · 我回了'


def _crop(img, x, y, dx, dy):
    h, w = img.shape[:2]
    k = h / 1369
    return img[round((y-dy)*k):round((y+dy)*k),
               round(w/2+(x-1280-dx)*k):round(w/2+(x-1280+dx)*k)]


def _gold(region):
    b, g, r = cv2.split(region.astype(np.int16))
    return (r > 149) & (g > 102) & (r-b > 54) & (g-b > 23)


def modal_shape(img):
    """Cheap visual gate only. The shared dialog frame never authorizes a tap."""
    if not _valid(img):
        return False
    for x, y, dx, dy in ((1275, 486, 390, 44), (1280, 766, 421, 24)):
        b, g, r = cv2.split(_crop(img, x, y, dx, dy)[::4, ::8].astype(np.int16))
        navy = (b >= 39) & (b <= 83) & (g <= 59) & (r <= 46) & (b-r > 20) & (b-g > 10)
        if navy.mean() < .97:
            return False
    if _gold(_crop(img, 1280, 877, 157, 29)).mean() < .82:
        return False
    for x, y, dx, dy, axis in ((1280, 383, 464, 6, 1), (1280, 985, 464, 6, 1),
                               (770, 686, 6, 244, 0), (1797, 686, 6, 244, 0)):
        if _gold(_crop(img, x, y, dx, dy)).mean(axis=axis).max() < .95:
            return False
    return True


# Binary stroke masks, 12 x 12 per character. OCR can omit 異 and 認.
# Verify both complete phrases and every button glyph independently of OCR.
# Each tuple contains center, half-size, ink threshold and packed strokes.
_RETRY = (
    (1144, 642, 92, 27, 74, 'AAAAAAAAAQIQAABAL+b+fsf+D+dkf8QGb+L+ZkP4L+dEP8MIL8b+f+HwL+JkGYf8IQI8f+Zkf+Z8McZsAAAAAABAAAAAAAAA'),
    (1395, 642, 114, 27, 80, 'AAAAAAAAAAIYACEAAAIId+fqf+PwcOB+ZuSQf+AcB+bOf+P8AId8fuE0fsdoBmf+f0ZsAod+f+eUP4coV+fiX0P8UsdGDGMkf+fmAAAAAAAAAAAAAAAAAAAA'),
    (1280, 876, 52, 29, 64, 'AAAAAQAAH+M8N2O8J8d8e+M8f8Nce8MaM8f8A+f+A+IeAAAA'),
)
_AWAY = (
    (1064, 615, 228, 26, 66,
     'AAAAAAAAAAAAAAAAAAAAIYTiPCFgB+EMGUeeCKMSc8e+PaN+B+fcfefeaKfcf+H+JafaP/I2f+fee+fec8e+f6JeP4Phf+ee'
     'Ocfaf+P+EaLaJ+LYfef6GYfef6O+faIwL8LOfWbSecfaZufuGaKyP8bAf+f+OcbeJkaqGCeSb3T4f2aSa2eyJ+WyfmXabyWOT/eSTjeeIQAEAEBwEOAATQQGCAD4AAAAAAAAAAAAAAAAAAAA'),
    (1498, 615, 159, 26, 64,
     'AAAAAAAAAAAAAAAAI8IwA0BAfIJsf8Z+d8A+P+ecf+AM+2f+f+YGf+d+YMI2L+YycOfqL+f8I2fuf2f+fqP+YAI27WbcYGfqb+YAImL+bcf+faJ8YCPmI4bYYGfaL+f+JOZuT/cOH2Z8AAAMSCAGP8QESCAAAAAAAAAAAAAA'),
    (859, 669, 23, 26, 90, 'AAIAI2eyIyIyIyIiOiBGAAAA'),
    (1283, 882, 79, 29, 64, 'AAAAAABgAAAwHoB8H4PgPuAwHwP8BgP4P8BgP4PsAgO4P8Agf6H4BgGOAADgAGAABAAAAAAA'),
)


def _matches(img, parts):
    h, w = img.shape[:2]
    k = h / 1369

    def by_char(mask):
        return mask.reshape(12, -1, 12).sum(axis=(0, 2))

    for index, (x, y, dx, dy, threshold, code) in enumerate(parts):
        # Sample pixel centers at fractional coordinates on small clients.
        transform = np.float32([[k, 0, w/2+(x-dx-1280+.5)*k-.5],
                                [0, k, (y-dy+.5)*k-.5]])
        g = cv2.warpAffine(img, transform, (2*dx, 2*dy),
                           flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)[:, :, 1]
        ink = cv2.subtract(224, g) if index == len(parts)-1 else cv2.subtract(g, 38)
        ref = _glyph(code, 12) > 0
        mask = cv2.resize(ink, ref.shape[::-1], interpolation=cv2.INTER_AREA) > threshold
        errors = by_char(mask ^ ref) / by_char(ref)
        if errors.max() > .30 or errors.mean() > .20:
            return False
    return True


_CHINESE = str.maketrans('請試換', '请试换')


def detect(img, lobby):
    """Return a canvas-local suggestion. Caller must reconfirm before sending."""
    if not modal_shape(img) or lobby.mode not in ('四人东', '四人南'):
        return None
    h, w = img.shape[:2]
    k = h / 1369
    if w/2 < 1156*k:  # The room title must be entirely in view.
        return None
    # Only the away notice has a gray close mark. Never target that mark.
    close = (_crop(img, 1724, 448, 30, 30).min(axis=2) > 73).mean()
    if close < .04:
        name, parts = RECONNECT, _RETRY
        boxes = [(1394, 642, 121, 32), (1280, 876, 61, 32)]
        expected = [('请刷新重试',), ('确认', '确')]
    elif .28 < close < .46:
        name, parts = RETURN, _AWAY
        boxes = [(1499, 615, 173, 29), (870, 670, 45, 26), (1283, 882, 91, 36)]
        expected = [('已切换成自动摸',), ('切',), ('我回了',)]
    else:
        return None
    if not _matches(img, parts):
        return None
    try:
        lines = lobby._fixed_words(img, [(274, 267, 150, 24), *boxes])
        room = getattr(lobby, 'room', '银之间')
        allowed = [(room + lobby.mode,), *expected]
        if len(lines) != len(allowed):
            return None
        # An inactive table is dimmed. At small sizes OCR sometimes reads
        # 東 as 束. A tighter, high-contrast reread must spell the exact room.
        if (h < 720 and .80 <= lines[0][1] < .90
                and _norm(lines[0][0]) in (room + lobby.mode, room + '四人束')):
            high = cv2.addWeighted(img, 4., img, 0., -185)
            check = lobby._fixed_words(high, [(274, 267, 144, 23)])
            if len(check) != 1:
                return None
            lines = [check[0], *lines[1:]]
        if hasattr(lobby,'resolve_title'):
            lines = [lobby.resolve_title(img,lines[0]), *lines[1:]]
        for (text, confidence), choices in zip(lines, allowed):
            if not confidence >= .90 or _norm(text).translate(_CHINESE) not in choices:
                return None
    except (ValueError, TypeError, RuntimeError, OSError, cv2.error):
        return None
    x, y = parts[-1][:2]
    return name, (round(w/2 + (x-1280)*k), round(y*k))
