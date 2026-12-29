"""Read-only recognition of the single inactivity sign-out notice."""
import re
import unicodedata

import cv2
import numpy as np

import recovery


IDLE = '长时间未操作 · 确认下线提示'
_SIMPLIFIED = str.maketrans('於長時間統將線強', '于长时间统将线强')
_NOTICE = re.compile(r'由于您长时间未操作,?系统已(?:将|强制)您下线[。.]?')


def _message_boxes(img):
    """Find all message lines, retaining their full width and reading order."""
    k = img.shape[0] / 1369
    body = recovery._crop(img, 1280, 638, 485, 104)
    # White text on navy. Keep colored price/warning text in the mask too,
    # so neither extra wording nor a separate line is cropped out silently.
    ink = (body[:, :, 1] > 92) | (body[:, :, 2] > 128)
    rows = np.flatnonzero(ink.sum(axis=1) >= max(1, round(2*k)))
    if not rows.size:
        return []
    lines = np.split(rows, np.flatnonzero(np.diff(rows) > max(2, round(6*k))) + 1)
    if len(lines) > 2:
        return []
    boxes = []
    total_width = 0
    for line in lines:
        top, bottom = int(line[0]), int(line[-1])+1
        if not 19*k <= bottom-top <= 70*k:
            return []
        cols = np.flatnonzero(ink[top:bottom].any(axis=0))
        left, right = int(cols[0]), int(cols[-1])+1
        total_width += right-left
        cx = round(1280 + (left+right-body.shape[1])/(2*k))
        cy = round(638 + (top+bottom-body.shape[0])/(2*k))
        boxes.append((cx, cy, round((right-left)/(2*k))+12, round((bottom-top)/(2*k))+7))
    # Short generic confirmations and the ordinary retry prompt need no OCR.
    return boxes if total_width >= 450*k else []


def _read_notice(img, lobby, boxes):
    # Some fonts lose confidence when the crop ends close to a punctuation
    # mark. A second reading must still match every character at full confidence.
    previous = None
    for index in range(2):
        words = lobby._fixed_words(img, boxes)
        if len(words) != len(boxes) or any(not .85 <= score <= 1. for _, score in words):
            return False
        parts = [''.join(unicodedata.normalize('NFKC', s).split()).translate(_SIMPLIFIED)
                 for s, _ in words]
        message = ''.join(parts)
        if not all(parts) or not _NOTICE.fullmatch(message):
            return False
        if previous is not None and previous != message:
            return False
        if all(score >= .90 for _, score in words):
            return True
        if index == 0:
            previous = message
            boxes = [(x, y, dx+3, dy-1) for x, y, dx, dy in boxes]
    return False


def detect(img, lobby):
    """Return a proposed confirmation point without using the dimmed room title."""
    if not recovery.modal_shape(img):
        return None
    x, y, *_ = recovery._RETRY[-1]
    if not recovery._matches(img, recovery._RETRY[-1:]):
        return None
    # Reject adjacent controls and extra lettering on a longer action button.
    for side in (-1, 1):
        if recovery._gold(recovery._crop(img, x+side*310, y, 98, 30)).mean() > .08:
            return None
        if (recovery._crop(img, x+side*100, y, 39, 22)[:, :, 1] < 115).mean() > .05:
            return None
    boxes = _message_boxes(img)
    if not boxes:
        return None
    try:
        if not _read_notice(img, lobby, boxes):
            return None
    except (ValueError, TypeError, RuntimeError, OSError, cv2.error):
        return None
    h, w = img.shape[:2]
    return IDLE, (round(w/2), round(y*h/1369))
