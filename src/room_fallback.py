"""One-way switch to Bronze for this autoplay session after a Silver entry failure."""
import cv2
import funds_notice
from lobby import Lobby, _locate_gold, _CONFIRM_GOLD, _valid

BACK = '返回段位场 · 改选铜之间'
EXIT = '银之间终局 · 返回大厅'
CANCEL = '取消银之间再匹配'
ACTIONS = (funds_notice.FUNDS, BACK, EXIT, CANCEL)


class RoomSwitch:
    def __init__(self):
        self.source = None
        self.until = 0.
        self.switched = False
        self.previous = None
        self.cooldown = 0.

    def sent(self, lobby, label, now):
        if lobby.room == '银之间' and label in (
                '选择银之间', '银之间 · '+lobby.mode,
                lobby.expected+' · 再来一场', '确认匹配 · '+lobby.expected):
            self.source = lobby
            self.until = now+60
            self.previous = None
        elif lobby.room == '铜之间' and label not in ACTIONS:
            self.clear()

    def clear(self):
        self.source = self.previous = None
        self.until = 0.

    def probe(self, img, lobby):
        # A refused rematch can leave the original question, the results
        # screen, the Silver mode submenu, or the home/ranked room list.
        source = self.source
        if source is None or not _valid(img):
            return None
        notice = funds_notice.detect(img,source)
        if notice or not self.switched:
            return notice
        try:
            if source._rematch(img):
                # The complete rematch probe has already checked the room and
                # the Cancel text. Verify the actual blue control independently.
                h,w=img.shape[:2]
                x,y=round(w/2+223*h/1369),round(1007*h/1369)
                d=max(4,round(25*h/1369))
                b,g,r=cv2.split(img[y-d:y+d,x-3*d:x+3*d].astype('int16'))
                if ((b-r>35)&(b-g>18)&(b>85)).mean()>.68:
                    return CANCEL,(x,y)
                return None
            gold=_locate_gold(img,2276,1255,_CONFIRM_GOLD)
            if gold:
                words=source._finish_page(img,passive=True)
                if (len(words)==3 and {v.text for v in words}=={source.expected,'终局','再来一场'}
                        and all(v.anchored and not v.from_table for v in words)):
                    return EXIT,gold
            point=funds_notice.back_from_silver(img,lobby)
            if point:return BACK,point
        except (OSError,ValueError,TypeError,RuntimeError,cv2.error):
            return None
        return None

    def handle(self, session, grab, img, now):
        if self.source is None:return False
        if now>self.until or session.finish_after.is_set() or session.stopped.is_set():
            self.clear()
            return False
        if now<self.cooldown:return True
        epoch=session._menu_epoch
        result=self.probe(img, session.lobby)
        if not result:
            self.previous=None
            return False
        label,point=result
        if label not in ACTIONS or (point is None and label!=funds_notice.FUNDS):return False
        session.pair=session.pending=session.unreadable=None
        if not session.bind(grab):return True
        key=(result,epoch,session.target,session.geometry,img.shape)
        prior,self.previous=self.previous,(key,now)
        if not prior or prior[0]!=key or not .08<=now-prior[1]<5.:
            session.status='复核 · '+label
            return True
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
            if not self.switched:
                new=Lobby(session.lobby.mode,'铜之间')
                new._ocr=self.source._ocr
                session.lobby=new
                session.verified_at=session.last_board_at=-100.
                session.post_call=None
                self.switched=True
            session.status=label
            self.until=now+90.
            self.cooldown=now+(.65 if not point else 1.3)
        return True
