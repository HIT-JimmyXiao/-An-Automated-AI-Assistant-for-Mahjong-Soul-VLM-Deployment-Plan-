"""Local decision-to-window adapter. Only a live session can issue input.

No cursor positioning, foreground activation, game memory or network access.
Every action is gated on the same visible client and a new observation.
"""
import ctypes as C
from copy import deepcopy
from ctypes import wintypes as W
from time import monotonic
from typing import NamedTuple
import threading

import cv2
import recovery
import idle_notice
import room_fallback
from table_link import table_id,send_local
from engine import title, INDEX, same_river_faces
from actions import abort_choice, reactions
from lobby import Lobby, REWARD_ACTION, SUMMARY_ACTION, SUMMARY_STAGE, RANK_ACTION, POINTS_ACTION, ROOM_SCROLL

AFTER_SKIP_SECONDS = .80
WINS=('自摸','荣和')
RECOVERY_ACTIONS=(recovery.RECONNECT,recovery.RETURN,idle_notice.IDLE)


class RiichiAttempt(NamedTuple):
    # Snapshot the original full hand. Only the legal subset is bright in
    # the picker, so an ordinary board read cannot reconstruct the intent.
    board: object
    discard: str
    key: tuple
    report: dict
    seen: float
    ended: bool = False


def _notice(img,lobby):
    return recovery.detect(img,lobby) or idle_notice.detect(img,lobby)


def retry_delay(label,n):
    """Time after the last accepted local input, in seconds."""
    if label.startswith(('切','立直切')):
        return (.35,.70,1.,1.25)[min(n,3)]
    if label.startswith('立直'):
        return (.55,.80,1.05,1.25)[min(n,3)]
    if label in WINS:return .65 if n==0 else 1.
    return 1.05 if n==0 else 1.85


def retry_point(point,attempt,height):
    # Repeated identical hover positions may leave a tile unselected.
    # Remain well inside the same tile, including when it is raised.
    if attempt<2:return point
    dx,dy=((-1,1),(1,1),(0,-1),(0,0))[(attempt-2)%4]
    step=max(2,round(height*.007))
    return point[0]+dx*step,point[1]+dy*step


def _same_cut(last,key):
    """A highlight can change the reading of an old five in any river."""
    return bool(last and len(last)==len(key)==11 and last[:7]==key[:7]
                and last[8:10]==key[8:10] and not key[9]
                and key[-1].startswith('切') and last[-1].startswith('切')
                and len(last[7])==len(key[7])==4
                and all(same_river_faces(r,s) for r,s in zip(last[7],key[7])))


def _post_call(b,label):
    """Only carry a unique legal call which actually leaves blocked tiles."""
    if b.incoming<1 or not label.startswith(('吃','碰')):
        return None
    choices=[c for op,c,_,_ in reactions(b) if op==label[0]]
    if len(choices)==1 and any(INDEX[t] in choices[0].banned for t in choices[0].hand):
        return choices[0]
    return None


def _shorter_self_river(last,key):
    """The same discard turn with exactly one stale self-river tail removed."""
    return bool(last and len(last)==len(key)==11 and last[:7]==key[:7]
            and not last[9] and not key[9] and last[8]==key[8]
            and last[7][1:]==key[7][1:] and last[7][0]
            and last[7][0][:-1]==key[7][0] and last[-1].startswith('切')
            and key[-1].startswith('切'))


def client_id(grab, point=None):
    """Accept only the dedicated Qt host, independent of desktop z-order."""
    hwnd = grab.hwnd
    if not hwnd or not grab.rect:
        return None
    u = C.windll.user32
    h = W.HWND(hwnd)
    ident=table_id()
    if not ident or ident[0]!=hwnd:return None
    r, origin = W.RECT(), W.POINT()
    if (not u.IsWindowVisible(h) or u.IsIconic(h) or not u.IsWindowEnabled(h)
            or not u.GetClientRect(h,C.byref(r)) or not u.ClientToScreen(h,C.byref(origin))
            or (origin.x,origin.y,r.right,r.bottom) != grab.rect):
        return None
    if point:
        x,y = point
        if not 0<x<r.right or not 0<y<r.bottom:
            return None
    return ident


def plan(b,report):
    """Pick an action only if the visual and legal sets agree."""
    buttons=getattr(b,'_buttons',{})
    points=getattr(b,'_hand_points',[])
    # The client can award situational wins missing from a static score.
    for win in ('自摸','荣和'):
        raw=getattr(b,'_raw_buttons',{})
        if win in raw and '跳过' in raw:
            loc=getattr(b,'_candidate_points',{}).get(win)
            if loc:return win,loc,None
    if (b.warnings or b.check() or b.missing or report.get('error') or len(points)!=len(b.hand)
            or not b.indicators or not b.kyoku or b.left<0):
        return '等待读清手牌、风位与余牌',None,None
    if '自摸' in buttons and report.get('win'):
        return '自摸',buttons['自摸'],None
    if report.get('win'):return '等待自摸按钮',None,None
    choices=report.get('options',[])
    for c in choices:
        if c['action']=='荣和':
            return '荣和' if '荣和' in buttons else '等待荣和按钮',buttons.get('荣和'),None
    if b.incoming>0:
        if '跳过' not in buttons or b._own_turn or len(buttons)<2:
            return '等待鸣牌按钮',None,None
        for c in choices:
            op=c['action']
            button='杠' if op.endswith('杠') else op
            if button not in buttons:continue
            # Multiple chi / aka choices need a separate combination picker.
            # Until a unique group is visible use the best unambiguous move.
            if sum(x['action']==op for x in choices)>1:continue
            return c['label'],buttons[button],None
        return '等待合法操作',None,None
    if len(b.hand)%3!=2 or not b._own_turn:
        return '等待轮到自己',None,None
    if getattr(b,'_prompt',False) and len(buttons)<2:
        return '等待识别操作提示',None,None
    if '流局' in buttons and '跳过' in buttons:
        if abort_choice(b):
            return '九种九牌 · 流局',buttons['流局'],None
        return '跳过流局',buttons['跳过'],None
    if b.riichi[0] and not buttons:
        return '已立直，等待客户端摸切',None,None
    for c in choices:
        op=c['action']
        if op=='立直':
            if '立直' in buttons:return c['label'],buttons['立直'],c['discard']
        elif op.endswith('杠'):
            if '杠' in buttons and sum(x['action'].endswith('杠') for x in choices)==1:
                return c['label'],buttons['杠'],None
        elif op=='切牌':
            if '跳过' in buttons:return '跳过操作提示',buttons['跳过'],None
            indexes=[i for i,t in enumerate(b.hand) if t==c['discard']
                     and INDEX[t] not in b.banned and i not in getattr(b,'_blocked_slots',())]
            if indexes:return c['label'],points[indexes[-1]],None
    return '等待明确的操作',None,None


class Session:
    def __init__(self,mode,log=None,*,room='银之间'):
        self.lobby=Lobby(mode,room)
        self.log=log
        self.river_check=None
        self.stopped=threading.Event()
        self.finish_after=threading.Event()
        self.finished=threading.Event()
        self._menu_gate=threading.Lock()
        self._menu_epoch=self._lobby_epoch=0
        self._end_candidate=None
        self._end_checked=-100.
        self.target=None
        self.geometry=None
        self.verified_at=-100.
        self.last_board_at=-100.
        self.pair=self.last=self.pending=None
        self.last_at=self.lobby_at=0.
        self.last_point=None
        self.retries=0
        self.status='等待识别'+room+' · '+mode
        self.count=self.confirmations=0
        self.awaiting=None
        self._discard_board=None
        self.post_call=None
        self.call_until=0.
        self.last_feedback=''
        self.unreadable=None
        self.skip_visible=False
        self.settle_until=0.
        self.prompt_number=0
        self._modal_candidate=None
        self._modal_check=0.
        self._modal_sent=None
        self.recoveries=0
        self.last_recovery=''
        self.awaiting_login=False
        self.room_switch=room_fallback.RoomSwitch()
        self.menu_step=self.menu_sent_at=''
        self.menu_attempt=0

    def recover(self,grab,img):
        """Handle an in-match connection or away notice before reading tiles."""
        if self.stopped.is_set():return True
        if self.room_switch.active and self.room_switch.handle(self,grab,img,monotonic()):
            return True
        if not recovery.modal_shape(img):
            self._modal_candidate=None
            self._modal_check=0.
            if self._modal_sent and self.bind(grab):
                self._modal_changed()
            return False
        # The hand and prompt behind a modal are obsolete, even if the OCR
        # cannot identify its wording. Never dismiss an unknown dialog.
        self.pair=self.pending=self.unreadable=None
        self.post_call=None
        self.skip_visible=False
        self._end_candidate=None
        self.lobby.reset_candidate()
        if not self.bind(grab):
            self._modal_candidate=None
            return True
        now=monotonic()
        if now<self._modal_check:return True
        prior=self._modal_candidate
        self._modal_candidate=None
        self._modal_check=now+.15
        result=_notice(img,self.lobby)
        if not result or result[0] not in RECOVERY_ACTIONS:
            self._modal_check=monotonic()+.65
            self.status=self.lobby.mismatch or '弹窗或交易待核，暂不操作'
            return True
        label,point=result
        if self.stopped.is_set() or monotonic()-now>4.:return True
        if self._modal_sent and self._modal_sent!=label:
            self._modal_changed()
        key=(result,self.target,self.geometry,img.shape)
        if not prior or prior[0]!=key or now-prior[1]>5.:
            self._modal_candidate=(key,now)
            self.status='复核 · '+label
            return True
        if self.send(grab,img,point,label,('恢复',label)):
            self._modal_sent=label
            self._modal_check=self.last_at+.42
            self.awaiting=None
            self.verified_at=self.last_board_at=-100.
            self.lobby.invalidate_table()
            if label==idle_notice.IDLE:self.awaiting_login=True
        return True

    def _modal_changed(self):
        self.confirmations+=1
        self.recoveries+=1
        self.last_recovery=self._modal_sent
        self.last_feedback='画面已变 · '+self._modal_sent
        self._modal_sent=None

    def settling(self,prompt,now):
        """Start the grace period when Skip vanishes, not on mouse down."""
        if self.skip_visible and not prompt:
            self.skip_visible=False
            self.settle_until=now+AFTER_SKIP_SECONDS
            self.prompt_number+=1
            self.pair=self.unreadable=None
        if now<self.settle_until:
            self.status='已跳过，等待新手牌稳定'
            self.pair=self.unreadable=None
            return True
        return False

    def fast_win(self,grab,img):
        """A confirmed room can have a legal win even during hand animation."""
        # Final results may leave a fully readable hand behind the overlay.
        if self.finish_after.is_set() and self._check_finish(grab,img):return True
        if (not self.lobby.confirmed or self.stopped.is_set()
                or monotonic()-self.verified_at>40):return False
        from table_targets import prompt_fallback
        name,point=prompt_fallback(img)
        if name not in WINS or not point:
            if self.unreadable and self.unreadable[0][1] in WINS:self.unreadable=None
            return False
        self.pending=self.pair=None
        return self.fallback(grab,img,(name,point))

    def fallback(self,grab,img,observed=None):
        # Never call from a guessed offer. Only an explicitly recognized
        # win or skip can proceed when the hand cannot be reconstructed.
        if not self.lobby.confirmed or not self.bind(grab):return False
        from table_targets import prompt_fallback
        name,point=observed or prompt_fallback(img)
        if not point:
            self.unreadable=None
            return False
        now=monotonic()
        if name=='跳过' and self.settling(True,now):return True
        # Identical skip banners may be offered on successive discards.
        # Only an observed release starts a new retry budget.
        key=('提示',name,point,self.prompt_number)
        prev=self.unreadable
        self.unreadable=(key,now)
        if prev and prev[0]==key and now-prev[1]<1.8:
            if self.send(grab,img,point,name,key) and self.log:
                self.log.sent(None,None,name,self.last_point,self.retries)
        else:self.status='复核操作提示 · '+name
        return True

    def check_discard(self,current=None,*,flush=False):
        """The hand shrinks a few frames before the river tile lands."""
        if self.river_check is None:return
        label,old,deadline,seen=self.river_check
        now=monotonic()
        river=tuple(current.rivers[0]) if current else ()
        eligible=(current is not None and len(river)==len(old)+1 and same_river_faces(old,river[:-1])
                  and not current.warnings and not current.missing and not current.check()
                  and not any('待校对' in note or '自家牌河' in note or '自家第' in note
                              for note in current.notes))
        if eligible and seen and seen[-1]==river[-1]:
            self.log.observed(label,current)
            self.river_check=None
        elif flush or (now>=deadline and not (eligible and seen is None and now<deadline+1.5)):
            self.log.observed(label,None)
            self.river_check=None
        else:
            self.river_check=(label,old,deadline,river if eligible else None)

    def receipt(self,current=None,screen=None):
        self.check_discard(current)
        if self.awaiting is None:return
        label,sent,hand,rivers,buttons,crop,p=self.awaiting
        if monotonic()-sent<.20:return
        changed=False
        if current is not None and hand:
            changed=(tuple(current.hand)!=hand or tuple(current.rivers[0])!=rivers
                     or (buttons and not label.startswith('立直') and not getattr(current,'_prompt',False)))
            if label.startswith('切') and tuple(current.hand)==hand and len(current.rivers[0])<=len(rivers):
                # Removing an OCR artifact is not evidence of a completed tap.
                changed=False
        if not hand and screen is not None and screen.shape[:2]==p:
            small=cv2.resize(screen,(160,90),interpolation=cv2.INTER_AREA)
            changed=cv2.absdiff(crop,small).mean()>22
        if label.startswith('跳过') and current is not None:
            changed=not getattr(current,'_prompt',False)
        if changed:
            self.confirmations+=1
            self.last_feedback='画面已变 · '+label
            self.awaiting=None
            self._discard_board=None
            if self.log:
                if hand and label.startswith(('切','立直')):
                    # The declaration animation can outlast an ordinary cut.
                    timeout=5. if label.startswith('立直') else 2.6
                    self.river_check=(label,rivers,monotonic()+timeout,None)
                    self.check_discard(current)
                else:self.log.observed(label,current)
        elif monotonic()-sent>2.6:
            self.last_feedback='未确认 · '+label


    def stop(self):
        self.stopped.set()

    def set_finish_after(self,enabled):
        """Toggle once per UI request. A stopped session cannot resume."""
        with self._menu_gate:
            if self.stopped.is_set():return False
            if bool(enabled)!=self.finish_after.is_set():
                self._menu_epoch+=1
                self._end_candidate=None
                self._end_checked=-100.
                if enabled:self.finish_after.set()
                else:self.finish_after.clear()
            return True

    def _check_finish(self,grab,img):
        """Two distinct, timely observations on the same bound client."""
        with self._menu_gate:
            if self.stopped.is_set():return True
            if not self.finish_after.is_set():return False
            epoch=self._menu_epoch
            now=monotonic()
            if now-self._end_checked<.45:return self._end_candidate is not None
            self._end_checked=now
        # OCR runs outside the lock so the UI can cancel while it is running.
        marker=self.lobby.finish_marker(img,include_lobby=now-self.last_board_at>=1.6)
        if marker and not self.bind(grab):marker=None
        with self._menu_gate:
            if self.stopped.is_set() or epoch!=self._menu_epoch:return True
            if not marker or monotonic()-now>5.:
                self._end_candidate=None
                return False
            key=(marker,self.target,self.geometry,img.shape)
            old=self._end_candidate
            self._end_candidate=(key,now)
            if not old or key!=old[0] or now-old[1]>8.:
                self.status='已识别'+marker+'，等待第二帧确认'
                return True
            self.status=('本场已结束' if marker=='终局' else '已在大厅')+' · 自动打麻将已停止'
            self.stopped.set()
            self.finished.set()
            return True

    def _record(self,grab,board,report,label):
        if not self.log:return
        args=(board,report,label,self.last_point,self.retries)
        if not label.startswith(('切','立直切')):
            self.log.sent(*args)
            return
        x=self.last_point[0]-getattr(grab,'offset',(0,0))[0]
        slots=[i for i,(px,_) in enumerate(getattr(board,'_hand_points',()))
               if abs(px-x)<=max(3,grab.rect[3]*.02)]
        self.log.sent(*args,slot=slots[0] if len(slots)==1 else None)

    def blocked(self,reason):
        if self.log and (self.awaiting or self.post_call is not None):
            self.log.blocked(reason)

    def call_context(self):
        if self.post_call is not None and (self.stopped.is_set() or monotonic()>self.call_until):
            self.post_call=None
        # The call prediction has no measured river slots. Only after a
        # verified discard tap can the reader use the original full frame.
        original=self._discard_board
        if (self.post_call is not None and self.awaiting and original is not None
                and getattr(original,'_retry_slot',None) is not None
                and original.hand==self.post_call.hand and original.banned==self.post_call.banned
                and self.awaiting[0]==self.last[-1] and self.last[-1].startswith('切')):
            return original
        return self.post_call

    def _raised_retry(self,grab,b,key,point,model):
        """A raised target plus send()'s independent live read give two frames."""
        if (model is None or not self.awaiting or self.last!=key or self.retries
                or not key[-1].startswith('切') or self.awaiting[0]!=key[-1]
                or not b._own_turn or b.riichi[0] or b.incoming>=0 or b._buttons
                or getattr(b,'_prompt',False) or getattr(b,'_raw_buttons',{})
                or len(b.hand)<3 or len(b._hand_points)!=len(b.hand)):
            return False
        h=grab.rect[3]
        x=self.last_point[0]-getattr(grab,'offset',(0,0))[0]
        if abs(point[0]-x)>.012*h:return False
        floor=sorted(y for _,y in b._hand_points)[len(b.hand)//2]
        return (.024*h < floor-point[1] < .06*h and
                all(p==point or abs(p[1]-floor)<=.012*h for p in b._hand_points))

    def bind(self,grab):
        if self.stopped.is_set():return False
        ident=client_id(grab)
        if not ident or self.stopped.is_set():
            self.status='未找到可见的雀魂客户端'
            return False
        if self.target is None:self.target=ident
        if ident!=self.target:
            self.status='客户端已变更，请重新启用'
            return False
        geometry=(grab.rect,getattr(grab,'offset',(0,0)))
        if geometry!=self.geometry:
            if self.geometry is not None:
                self.pair=self.unreadable=self.pending=None
                self._discard_board=None
                self.post_call=None
            self.geometry=geometry
        return True

    def send(self,grab,img,point,label,key,model=None,*,menu_epoch=None,riichi=None):
        if not point or self.stopped.is_set():return False
        menu=key[0]=='菜单'
        restoring=key[0]=='恢复'
        if menu:
            with self._menu_gate:
                if menu_epoch is None:menu_epoch=self._menu_epoch
                if self.finish_after.is_set() or menu_epoch!=self._menu_epoch:return False
        now=monotonic()
        skipping=label.startswith('跳过')
        same_offer=self.skip_visible and skipping
        repeat=same_offer or (not skipping and key==self.last) or _shorter_self_river(self.last,key)
        if repeat and restoring and now-self.last_at<min(30.,2.5*(1+self.retries)):
            self.status='等待画面变化 · '+label
            return False
        if repeat and menu and self.retries>=1:
            # Entry steps are rechecked on the dispatch frame as well.
            # Keep their retry delay within the lobby's 35 s OCR context.
            verified_steps=(SUMMARY_ACTION,RANK_ACTION,POINTS_ACTION,REWARD_ACTION,
                            self.lobby.expected+' · 再来一场','确认匹配 · '+self.lobby.expected)
            if label in self.lobby.entry_steps or label in ROOM_SCROLL:
                delay=min(20,5*(self.retries+1))
            else:
                delay=min(60,10*(self.retries+1)) if label in verified_steps+room_fallback.ACTIONS else float('inf')
            if now-self.last_at<delay:
                self.status='等待菜单变化 · '+label
                return False
        if repeat and now-self.last_at<retry_delay(label,self.retries):
            self.status='等待画面变化 · '+label
            return False
        if now-self.last_at<.35:return False
        rect=grab.rect
        origin=getattr(grab,'offset',(0,0))
        current=grab.frame()
        def client_point():
            return point[0]+origin[0],point[1]+origin[1]
        def ok():
            return (not self.stopped.is_set() and grab.rect==rect
                    and getattr(grab,'offset',(0,0))==origin
                    and 0<point[0]<img.shape[1] and 0<point[1]<img.shape[0]
                    and self.target is not None and client_id(grab,client_point())==self.target)
        if not ok() or img.shape!=current.shape:
            self.status='窗口变化，重新识别'
            return False
        if restoring:
            if (label not in RECOVERY_ACTIONS
                    or _notice(current,self.lobby)!=(label,point)
                    or monotonic()-now>2.):
                self.status='目标移动，重新识别'
                return False
        elif menu and label in room_fallback.ACTIONS:
            if self.room_switch.probe(current,self.lobby)!=(label,point) or monotonic()-now>2.:
                self.status='目标移动，重新识别'
                return False
        elif recovery.modal_shape(current):
            self.pair=self.pending=self.unreadable=None
            self.status='弹窗或交易待核，暂不操作'
            return False
        if menu and label==REWARD_ACTION and self.lobby._reward_page(current)!=point:
            self.status='目标移动，重新识别'
            return False
        if menu and not self.lobby.recheck_queue(current,label,point):
            self.status='目标移动，重新识别'
            return False
        if menu and label in (SUMMARY_ACTION,RANK_ACTION,POINTS_ACTION):
            # The confirm button also appears on unrelated result pages.
            # Verify the headings, room, match end and button on this frame.
            words=self.lobby._finish_page(current,passive=True)
            expected={SUMMARY_ACTION:SUMMARY_STAGE,RANK_ACTION:'最终顺位',POINTS_ACTION:'段位分'}[label]
            if not (any(v.anchored and v.text==expected for v in words)
                    and any(v.anchored and v.text=='确认' and (v.x,v.y)==point for v in words)):
                self.status='目标移动，重新识别'
                return False
        if not menu and not restoring:
            # The skip slot is unchanged when a chi/pon offer changes to
            # a win. Recheck the whole banner row, not only the tap pixel.
            from table_targets import prompt_fallback
            if skipping and key[0]!='提示' and len(key)>9 and '立直' in key[9]:
                fresh,dest=prompt_fallback(current,allow_riichi_pass=True)
            else:
                fresh,dest=prompt_fallback(current)
            if label in WINS:
                if fresh not in WINS or not dest or max(abs(x-y) for x,y in zip(point,dest))>12:
                    self.status='和牌提示已变化，重新识别'
                    return False
            elif fresh in WINS:
                self.status='检测到和牌，停止上一步操作'
                return False
            elif key[0]=='立直选牌':
                from table_targets import riichi_probe
                pending=self.pending
                if not pending or key[1]!=pending.key or model is None:return False
                stage,slot=riichi_probe(current,pending.board,pending.discard,model)
                if (stage!='立直选牌' or not slot or monotonic()-now>1.
                        or max(abs(x-y) for x,y in zip(point,slot))>12):
                    self.status='目标移动，重新识别'
                    return False
            elif label.startswith('立直'):
                from table_targets import verify_riichi_button
                if not verify_riichi_button(current,key,point,model) or monotonic()-now>1.:
                    self.pair=None
                    self.status='手牌或轮次变化，取消重试'
                    return False
            elif (repeat or key[0]=='提示') and skipping and (fresh!='跳过' or not dest
                    or max(abs(x-y) for x,y in zip(point,dest))>12):
                self.status='跳过提示已变化，重新识别'
                return False
            elif label.startswith('切') and (repeat or self.call_context() is not None) and model is not None:
                from table_targets import verify_discard
                before=self._discard_board if self.awaiting and self.last==key else None
                if not verify_discard(current,key,point,model,before,post_call=self.call_context(),blocked=self.blocked) or monotonic()-now>1.:
                    if monotonic()-now>1.:self.blocked('stale')
                    self.pair=None
                    self.status='手牌或轮次变化，取消重试'
                    return False
            if len(key)>9 and '杠' in key[9] and label not in WINS:
                from table_targets import verify_kan_prompt
                if not verify_kan_prompt(img,current,key[9],label,point):
                    self.pair=None
                    self.status='目标移动，重新识别'
                    return False
        attempt=self.retries+1 if repeat else 0
        if key[0]=='立直选牌' and attempt%4 in (1,2):
            # Hover can lift a face by 60/1369 of the canvas. Aim inside the
            # overlap with its resting position, strictly in the same slot.
            for tile,(x,y) in zip(pending.board.hand,pending.board._hand_points):
                if (tile==pending.discard and abs(point[0]-x)<img.shape[0]*.022
                        and 0<y-point[1]<img.shape[0]*.055):
                    point=(point[0],min(y,point[1]+round(img.shape[0]*.034)))
                    break
        if label.startswith(('切','立直')) or label in WINS or skipping:
            point=retry_point(point,attempt,img.shape[0])
        x,y=point
        radius=max(12,img.shape[0]//32)
        crop=(slice(max(0,y-radius),y+radius),slice(max(0,x-radius),x+radius))
        if label not in WINS and cv2.absdiff(img[crop],current[crop]).mean()>12:
            self.status='目标移动，重新识别'
            return False
        # All inference, fresh-frame checks and retry offsets use canvas
        # coordinates. Translate exactly once at the Qt client boundary.
        ready=ok()
        if menu:
            # Include the actual menu dispatch in the toggle's critical section.
            # A toggle followed immediately by cancellation still revokes
            # proposals from the previous epoch, even after a fresh capture.
            with self._menu_gate:
                if (self.finish_after.is_set() or self.stopped.is_set()
                        or menu_epoch!=self._menu_epoch):return False
                if ready and not self.room_switch.before_send(self,label,monotonic()):return False
                if label in ROOM_SCROLL:
                    from table_link import send_scroll
                    sent=ready and send_scroll(grab.hwnd,client_point(),rect[2:],ROOM_SCROLL[label])
                else:
                    sent=ready and send_local(grab.hwnd,client_point(),rect[2:])
                if ready and not sent:
                    # Lost acknowledgements also need a verified unchanged
                    # menu before another entry attempt can be charged.
                    self.room_switch.sent(self.lobby,label,monotonic())
        else:
            sent=ready and not self.stopped.is_set() and send_local(grab.hwnd,client_point(),rect[2:])
            # A local timeout can still deliver the click. Inspect the next
            # frame before deciding which of the two steps needs repeating.
            if riichi and ready and not self.stopped.is_set():
                self.pending=riichi._replace(seen=monotonic())
        if not sent:
            self.status='窗口消息未送达'
            return False
        self.check_discard(flush=True)
        self.count+=1
        self.retries=attempt
        self.last_point=client_point()
        # A new attempt always needs two fresh observations. There is no
        # queued click that could be delivered after the turn has passed.
        self.pair=self.unreadable=None
        if skipping:
            self.skip_visible=True
        self.last=key
        self.last_at=monotonic()
        if menu:
            from time import strftime
            self.menu_step=label
            self.menu_sent_at=strftime('%Y-%m-%d %H:%M:%S')
            self.menu_attempt=attempt+1
            self.room_switch.sent(self.lobby,label,self.last_at)
            if self.log:self.log.menu(label,self.lobby.expected,attempt)
        self.status=('已发送 · ' if not attempt else f'重新确认后第 {attempt} 次重试 · ')+label
        if key[0] in ('菜单','提示'):
            self.awaiting=(label,self.last_at,(),(),(),cv2.resize(img,(160,90),interpolation=cv2.INTER_AREA),img.shape[:2])
        elif key[0]=='立直选牌':
            original=key[1]
            self.awaiting=(label,self.last_at,original[5],original[7][0],(),None,None)
        elif not restoring:
            self.awaiting=(label,self.last_at,key[5],key[7][0],key[9],None,None)
        return True

    def followup(self,grab,img,model):
        """Retry only the step still visible and independently recheck on send."""
        if not self.pending:return False
        if not self.lobby.confirmed or not self.bind(grab) or not self.pending:
            self.pending=None
            return False
        from table_targets import riichi_probe
        intent=self.pending
        stage,point=riichi_probe(img,intent.board,intent.discard,model)
        now=monotonic()
        if stage not in ('立直','立直选牌'):
            # Ignore a single faded turn marker or occluded frame. Never
            # interpret a missing highlight as proof of a successful cut.
            if not (stage=='结束' and intent.ended) and now-intent.seen<1.8:
                self.pending=intent._replace(ended=stage=='结束')
                self.status='等待立直可切牌亮起'
                return True
            self.pending=None
            self.pair=None
            self.status='立直选牌未确认，重新读桌'
            return False
        self.pending=intent._replace(seen=now,ended=False)
        self.last_board_at=now
        if not point:
            self.status='等待立直可切牌亮起'
            return True
        key=intent.key if stage=='立直' else ('立直选牌',intent.key)
        label=intent.key[-1] if stage=='立直' else '立直切'+title(intent.discard)
        if self.send(grab,img,point,label,key,model) and self.log:
            self._record(grab,intent.board,intent.report,label)
        return True

    def table(self,grab,img,b,report,model=None,*,prime=False):
        # A preview never posts input, acknowledges a previous click, or
        # combines with a stale observation. The next full read must agree.
        if prime:self.pair=None
        now=monotonic()
        if not self.bind(grab):return
        if b.kyoku and b.left>=0 and b.indicators:self.last_board_at=now
        if self.room_switch.active and b.kyoku and b.left>=0 and b.indicators and len(b.hand)%3 in (1,2):
            self.room_switch.clear()
        expected=self.call_context()
        if expected is not None:
            if (b.kyoku and (b.round,b.kyoku,b.seat,b.honba,b.left)!=
                    (expected.round,expected.kyoku,expected.seat,expected.honba,expected.left)
                    or len(b.rivers[0])>len(expected.rivers[0])):
                self.post_call=None
            elif b._own_turn and (b.hand!=expected.hand or b.banned!=expected.banned):
                self.blocked('hand')
                self.pair=None
                self.status='等待读清手牌、风位与余牌'
                return
        if getattr(b,'_river_recheck',False):
            self.blocked('river')
            self.pair=None
            self.status='等待复核 · 自家牌河'
            return
        if not prime:self.receipt(b,img)
        if self.settling(getattr(b,'_prompt',False),now):return
        if not self.lobby.confirmed or now-self.verified_at>40:
            if now-self.verified_at<1.3:return
            self.verified_at=now
            if not self.lobby.note_table(img):
                self.status=self.lobby.mismatch or '等待确认'+self.lobby.room+' · '+self.lobby.mode
                self.pair=self.pending=self.unreadable=None
                return
            self.awaiting_login=False
        label,point,discard=plan(b,report)
        self.status=label
        if not point:
            self.pair=None
            if not prime and getattr(b,'_prompt',False):self.fallback(grab,img)
            return
        self.unreadable=None
        key=(b.round,b.kyoku,b.seat,b.honba,b.left,tuple(b.hand),b.incoming,tuple(map(tuple,b.rivers)),
             tuple(b.riichi),tuple(sorted(b._buttons)),label)
        if self.awaiting and self.last!=key and _same_cut(self.last,key):
            key=self.last[:-1]+(label,)
        repaired=_shorter_self_river(self.last,key)
        if repaired:
            from melds import own_river_size
            if own_river_size(b)!=len(b.rivers[0]) or model is None:
                self.pair=None
                self.status='等待复核 · 自家牌河'
                return
        # A first press can raise a tile. Keep that legal target throughout
        # retries, even when correcting the inventory changes the ranking.
        if (self.awaiting and self.last and label.startswith('切') and not b._buttons
                and (repaired or self.last[:-1]==key[:-1])
                and self.awaiting[0]==self.last[-1] and self.awaiting[0].startswith('切')
                and label!=self.last[-1]):
            requested=next((c for c in report['options'] if c['action']=='切牌'
                            and c['label']==self.last[-1] and c['discard'] in b.hand
                            and INDEX[c['discard']] not in b.banned),None)
            if requested:
                slot=max(i for i,t in enumerate(b.hand) if t==requested['discard'])
                label,point=requested['label'],b._hand_points[slot]
                key=key[:-1]+(label,)
        old=self.pair
        self.pair=(key,point,now)
        raised=not prime and old is None and self._raised_retry(grab,b,key,point,model)
        if not raised and (prime or not old or key!=old[0] or now-old[2]>2.5
                           or max(abs(x-y) for x,y in zip(old[1],point))>12):
            self.status='复核 · '+label
            return
        intent=RiichiAttempt(deepcopy(b),discard,key,report,now) if discard else None
        # The raised tile may show a wait preview covering the river until
        # the second press. Retain the unoccluded evidence for this turn only.
        before=self._discard_board if self.awaiting and self.last==key else None
        call=_post_call(b,label)
        if self.send(grab,img,point,label,key,model,riichi=intent):
            if call is not None:
                self.post_call=call
                self.call_until=self.last_at+30.
            self._discard_board=None
            if label.startswith('切') and len(b.rivers[0])>6 and getattr(b,'_river_slots',()):
                self._discard_board=before if before is not None else deepcopy(b)
                if self.post_call is not None and point in b._hand_points:
                    self._discard_board._retry_slot=b._hand_points.index(point)
            self._record(grab,self._discard_board or b,report,label)

    def menu(self,grab,img):
        with self._menu_gate:
            if self.stopped.is_set():return
            epoch=self._menu_epoch
            armed=self.finish_after.is_set()
        self.pair=None
        if not self.bind(grab) or monotonic()-self.lobby_at<.65:return
        if armed and self._check_finish(grab,img):return
        if self.fallback(grab,img):return
        # An animated discard can hide a tile for a frame. Do not stall the
        # reader with whole-page OCR on the way to the next draw.
        if self.lobby.confirmed and monotonic()-self.last_board_at<1.6:
            self.status='等待牌桌动画结束'
            return
        self.lobby_at=monotonic()
        self.receipt(screen=img)
        if armed:
            self.status='等待本场终局 · 不再匹配'
            return
        if self._lobby_epoch!=epoch:
            self.lobby.reset_candidate()
            self._lobby_epoch=epoch
        if self.room_switch.blocked:
            self.status=self.room_switch.reason
            return
        observed_lobby=self.lobby
        self.status,point=observed_lobby.observe(img)
        if self.status in ('匹配中，等待牌桌','牌桌标题可见，等待发牌'):
            self.room_switch.clear()
        elif self.status in ('房间或模式未确认','等待段位场房间列表','等待明确的'+self.lobby.mode+'按钮'):
            self.room_switch.resume_locked(img,self.lobby,monotonic())
        if self.awaiting_login:
            if point:self.awaiting_login=False
            elif self.status in ('等待大厅、结算或发牌','弹窗或交易待核，暂不操作'):
                self.status='已下线 · 等待恢复登录'
        # The semi-transparent overlay changes very little of the full frame.
        # Two independent verified observations of the next step also prove
        # that the last result click landed, even when the pixel delta is small.
        if point and self.awaiting and not self.awaiting[2]:
            previous=self.awaiting[0]
            steps=(RANK_ACTION,POINTS_ACTION,REWARD_ACTION,SUMMARY_ACTION,
                   self.lobby.expected+' · 再来一场','确认匹配 · '+self.lobby.expected)
            if previous in steps and self.status in steps and steps.index(previous)<steps.index(self.status):
                self.confirmations+=1
                self.last_feedback='画面已变 · '+previous
                self.awaiting=None
        if point and not self.send(grab,img,point,self.status,('菜单',self.status),menu_epoch=epoch):
            observed_lobby.not_sent()
