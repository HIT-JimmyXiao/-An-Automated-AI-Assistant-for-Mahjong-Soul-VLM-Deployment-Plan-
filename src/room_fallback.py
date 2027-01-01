"""Count verified ranked entry failures. Never treat poll frames as attempts."""
import cv2

import funds_notice
from lobby import Lobby, ROOM_TIERS, _locate_gold, _CONFIRM_GOLD, _valid

BACK = '返回段位场 · 改选铜之间'
EXIT = '银之间终局 · 返回大厅'
CANCEL = '取消银之间再匹配'
ACTIONS = (funds_notice.FUNDS, funds_notice.DENIED, funds_notice.LOCKED, BACK, EXIT, CANCEL,
           '返回段位场', '返回大厅', '取消再匹配')
LIMIT = 3


def entry_actions(lobby):
    return (*lobby.entry_steps[1:], lobby.expected+' · 再来一场', '确认匹配 · '+lobby.expected)


class RoomSwitch:
    def __init__(self):
        self.switched = self.blocked = False
        self.reason = ''
        self.cooldown = 0.
        self.clear()

    def clear(self):
        self.source = self.pending = self.previous = None
        self.notice_pending = False
        self.until = self.sent_at = 0.
        self.failures = self.misses = 0

    @property
    def active(self):
        return bool(self.pending or self.source or self.blocked)

    def sent(self, lobby, label, now):
        if label not in entry_actions(lobby):
            return
        # Opening the mode page or the rematch question proves that any
        # retries of the preceding navigation button have succeeded.
        if label in (lobby.entry_steps[2], '确认匹配 · '+lobby.expected):
            if self.pending and self.pending != label:
                self.failures -= self.misses
                self.misses = 0
        self.source = lobby if lobby.room != '铜之间' else None
        self.pending = label
        self.notice_pending = False
        self.sent_at = now
        self.until = now+60
        self.previous = None

    def _lower(self, session, now, *, shortage=False):
        """Caller holds the menu gate and verified the latest frame."""
        old = session.lobby
        index = ROOM_TIERS.index(old.room)
        self.clear()
        session.pair = session.pending = session.unreadable = session.awaiting = None
        session.post_call = None
        session.verified_at = session.last_board_at = -100.
        if index == 0:
            self.blocked = True
            self.failures = LIMIT
            self.reason = '铜之间暂不可用，已暂停匹配'
        else:
            new = Lobby(old.mode, ROOM_TIERS[index-1])
            new._ocr = old._ocr
            session.lobby = new
            self.source = old
            self.switched = True
            self.until = now+90.
            self.reason = funds_notice.FUNDS if shortage else '进场失败，改选'+new.room
        session.status = self.reason
        self.cooldown = now+.65

    def before_send(self, session, label, now):
        """After two observations and fresh-frame recheck, under the gate.

        An unchanged page still offering the exact same action proves that
        the preceding click failed. Never send a fourth entry attempt.
        """
        if self.blocked:return False
        if label not in entry_actions(session.lobby) or not self.pending:
            return True
        if now > self.until:
            self.clear()
            return True
        retry = label == self.pending
        bounced = (self.pending in (session.lobby.entry_steps[2], '确认匹配 · '+session.lobby.expected)
                   and label in (session.lobby.entry_steps[1], session.lobby.expected+' · 再来一场'))
        if retry or bounced:
            if now-self.sent_at < 5.:return False
            self.failures += 1
            if retry:self.misses += 1
            else:self.misses = 0
            if self.failures >= LIMIT:
                self._lower(session,now)
                return False
        return True

    def resume_locked(self,img,lobby,now):
        """Recover a reader restarted in an explicitly disabled submenu.

        Its previous entry attempt is unknown. Back out with no penalty,
        then require three new attempts like a normal start.
        """
        if self.active:return
        try:
            if funds_notice.mode_back(img,lobby,locked=True):
                self.source=lobby
                self.until=now+60.
        except (OSError,ValueError,TypeError,RuntimeError,cv2.error):
            return

    def probe(self, img, lobby):
        if not _valid(img) or not (self.source or self.pending):
            return None
        source = self.source or lobby
        # A refused match may leave a notice, a disabled mode row, a replay
        # question, the original results screen, or a previous room submenu.
        if self.pending or self.notice_pending:
            notice = (funds_notice.detect(img,source) if source.room=='银之间'
                      else funds_notice.entry_notice(img,source))
            if notice:return notice
        try:
            if source is lobby:
                if not self.pending or self.pending in lobby.entry_steps[1:]:
                    point=funds_notice.mode_back(img,lobby,locked=True)
                    if point:return funds_notice.LOCKED,point
                return None
            if source._rematch(img):
                # Verify the actual negative control, never Cancel Match.
                h,w=img.shape[:2]
                x,y=round(w/2+223*h/1369),round(1007*h/1369)
                d=max(4,round(25*h/1369))
                b,g,r=cv2.split(img[y-d:y+d,x-3*d:x+3*d].astype('int16'))
                if ((b-r>35)&(b-g>18)&(b>85)).mean()>.68:
                    return (CANCEL if source.room=='银之间' else '取消再匹配'),(x,y)
                return None
            gold=_locate_gold(img,2276,1255,_CONFIRM_GOLD)
            if gold:
                words=source._finish_page(img,passive=True)
                if (len(words)==3 and {v.text for v in words}=={source.expected,'终局','再来一场'}
                        and all(v.anchored and not v.from_table for v in words)):
                    return (EXIT if source.room=='银之间' else '返回大厅'),gold
            if source.room=='银之间':
                point=funds_notice.back_from_silver(img,lobby)
                if point:return BACK,point
            point=funds_notice.mode_back(img,source)
            if point:return '返回段位场',point
        except (OSError,ValueError,TypeError,RuntimeError,cv2.error):
            return None
        return None

    def handle(self, session, grab, img, now):
        if self.blocked:
            session.status=self.reason
            return True
        if not self.active:return False
        if now>self.until or session.finish_after.is_set() or session.stopped.is_set():
            self.clear()
            return False
        if now<self.cooldown:return True
        epoch=session._menu_epoch
        result=self.probe(img, session.lobby)
        if not result:
            self.previous=None
            self.notice_pending=False
            return False
        label,point=result
        if label not in ACTIONS or (point is None and label not in (funds_notice.FUNDS,funds_notice.DENIED)):
            return False
        session.pair=session.pending=session.unreadable=None
        if not session.bind(grab):return True
        key=(result,epoch,session.target,session.geometry,img.shape)
        prior=self.previous
        if not prior or prior[0]!=key or not 0.<=now-prior[1]<5.:
            self.previous=key,now
            session.status='复核 · '+label
            return True
        if now-prior[1]<.08:return True
        self.previous=None
        if point:
            if not session.send(grab,img,point,label,('菜单',label),menu_epoch=epoch):
                return True
        else:
            fresh=grab.frame()
            if (fresh.shape!=img.shape or self.probe(fresh,session.lobby)!=result
                    or not session.bind(grab) or session.geometry!=key[3]):
                return True
        with session._menu_gate:
            if session.stopped.is_set() or session.finish_after.is_set() or session._menu_epoch!=epoch:
                return True
            session.status=label
            if self.pending:
                self.pending=None
                self.failures+=1
                self.source=session.lobby
                if self.failures>=LIMIT or label==funds_notice.FUNDS:
                    self._lower(session,now,shortage=label==funds_notice.FUNDS)
                else:
                    self.reason=session.status='进场失败，准备重试'
            self.notice_pending=label in (funds_notice.DENIED,funds_notice.FUNDS)
            self.until=now+90.
            self.cooldown=now+(.65 if not point else 1.3)
        return True
