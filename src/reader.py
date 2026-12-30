from PyQt5.QtCore import QThread,pyqtSignal
from copy import deepcopy
import threading,time
from pathlib import Path
import traceback
import numpy as np
import cv2
from vision import Model, Tracker, Capture, WaitForTable, ROOT
from engine import analyze

def safe_analysis(b,style):
    reason=b.check() or ' · '.join(b.warnings[:2])
    if reason:return {'error':reason,'options':[],'best':None,'stock':b.stock(),'status':''}
    return analyze(b,style)


def _preview_discard(b,auto):
    """Only an unambiguous ordinary discard can use its first frame as a preview."""
    return (auto is not None and len(b.hand)%3==2 and getattr(b,'_own_turn',False)
            and not (b.missing or b.warnings or b.check() or b.riichi[0])
            and b.kyoku and b.left>=0 and b.indicators
            and not (getattr(b,'_prompt',False) or getattr(b,'_raw_buttons',{})
                     or getattr(b,'_buttons',{}))
            and len(getattr(b,'_hand_points',()))==len(b.hand)
            and not (auto.pending or auto.awaiting or auto.river_check or auto.skip_visible)
            and time.monotonic()>=auto.settle_until)


def _delay(auto,failures,start,now):
    """Use a short burst only around a pending confirmation or fresh tap."""
    spent=now-start
    if failures:return max(.05,2.-spent)
    if not auto:return max(.05,.58-spent)
    sent=auto.awaiting
    if sent and sent[0].startswith('切') and 0<=now-sent[1]<.90:
        # Qt releases the press after 63 ms. Don't re-read a held button.
        return max(.035,.105-spent,.095-(now-sent[1]))
    if auto.pair is not None or auto.unreadable is not None:
        return max(.035,.11-spent)
    if auto.river_check is not None:return max(.045,.16-spent)
    return max(.05,.23-spent)


class Reader(QThread):
    result=pyqtSignal(int,str,object,object,str)
    def __init__(self,cpu=False):
        super().__init__()
        self.cpu=cpu
        self.task=(0,'暂停',None,'攻守期望',None)
        self.event=threading.Event()
        self.ending=False
        self.device=''
        self.wind=-1
    def send(self,src,content,style,auto=None):
        if self.task[4] is not None:self.task[4].stop()
        tag=self.task[0]+1
        self.task=(tag,src,content,style,auto if src=='实时' else None)
        self.event.set()
        return tag
    def finish(self):
        if self.task[4] is not None:self.task[4].stop()
        self.ending=True;self.event.set()
    def run(self):
        from gpu_tree import enable
        enable(not self.cpu)
        model=None;grab=None;tracker=Tracker();prev=None;prevrep=None
        sig=None;last_tag=None;failures=0
        stable_since=None;source_analysis_ms=0.;client_key=None
        while True:
            # Read both predicates AFTER clearing. A finish racing this clear
            # is either seen here or leaves the event set for the next wait.
            self.event.clear()
            if self.ending:break
            tag,src,data,style,auto=self.task
            active=src=='实时'
            if tag!=last_tag:
                prev=None;sig=None;last_tag=tag;failures=0;stable_since=None
                if not active:tracker=Tracker()
            if not active and grab is not None:
                grab.close();grab=None
            if src=='暂停':
                self.event.wait();continue
            t=time.monotonic()
            preview=False
            try:
                if src in ('实时','截图'):
                    if active:
                        if grab is None:grab=Capture()
                        grab.require_table=auto is not None
                        img=grab.frame()
                    else:
                        img=cv2.imdecode(np.fromfile(data,dtype=np.uint8),cv2.IMREAD_COLOR)
                        if img is None:raise WaitForTable('读取图片失败 · 请选择完整的游戏截图')
                    capture_ms=(time.monotonic()-t)*1000
                    if model is None:
                        self.result.emit(tag,'正在加载本地识别模型…',None,None,'')
                        model=Model(self.cpu);self.device=model.device
                        if active:
                            t=time.monotonic()
                            img=grab.frame()
                            capture_ms=(time.monotonic()-t)*1000
                    if tag!=self.task[0] or self.ending:continue
                    if active and getattr(grab,'client_key',None)!=client_key:
                        # Preserve an ongoing hand when switching modes, but
                        # never carry the old client's rivers into a new one.
                        if client_key is not None:
                            tracker=Tracker();prev=sig=stable_since=None
                            if auto:auto.pair=auto.unreadable=auto.pending=None
                        client_key=getattr(grab,'client_key',None)
                    if auto and auto.recover(grab,img):
                        # A reconnect can skip turns. Rebuild the public board
                        # from fresh frames instead of replaying an old action.
                        if prev is not None or sig is not None:tracker=Tracker()
                        prev=sig=stable_since=prevrep=None
                        self.result.emit(tag,auto.status,None,None,self.device)
                        self.event.wait(.17);continue
                    if auto and auto.fast_win(grab,img):
                        self.event.wait(.10);continue
                    if auto and auto.followup(grab,img,model):
                        self.event.wait(.15);continue
                    try:
                        read_start=time.monotonic()
                        post=auto.call_context() if auto else None
                        web=active and getattr(grab,'web',False)
                        b=model.read(img,web=web,post_call=post) if post is not None else model.read(img,web=web)
                        read_ms=(time.monotonic()-read_start)*1000
                    except WaitForTable:
                        if auto:
                            auto.blocked('animation')
                            auto.menu(grab,img)
                        raise
                    if tag!=self.task[0] or self.ending:continue
                    if self.wind>=0:
                        b.round=self.wind
                        b.warnings=[item for item in b.warnings if item!='场风待校对']
                        b.notes=[item for item in b.notes if item!='场风待校对']
                    if auto and not b.kyoku and b.left<0 and not b.indicators and b.check():
                        auto.menu(grab,img)
                        raise WaitForTable(auto.status)
                    if active:
                        # A changing score, one missing public tile or a shadow over
                        # the same open group must not keep resetting hand confirmation.
                        key=(tuple(b.hand),b.incoming,b.rivers[b.incoming][-1] if b.incoming>0 else None,
                             b.riichi[0],b.seat,b.kyoku,b.round)
                        if prev!=key or b.warnings or len(b.hand)%3==0:
                            stable_since=t
                            if auto:auto.pair=None
                        if b.warnings or len(b.hand)%3==0:
                            prev=None
                        elif prev!=key and b.incoming<0:
                            prev=key
                            self.result.emit(tag,'牌面变化 · 等待第二帧确认',b,None,self.device)
                            if not _preview_discard(b,auto):
                                self.event.wait(.04 if auto else .12);continue
                            # Never commit a first-frame read to river/meld
                            # history or mutate a Board already sent to Qt.
                            preview=True
                            b=deepcopy(tracker).update(deepcopy(b))
                        else:
                            prev=key
                            b=tracker.update(b)
                else:b=data
                start=b.signature()+repr(b.warnings)+style
                cache_hit=start==sig
                if not cache_hit:
                    analysis_start=time.monotonic()
                    rep=safe_analysis(b,style)
                    source_analysis_ms=(time.monotonic()-analysis_start)*1000
                    prevrep=rep;sig=start
                else:rep=prevrep
                if tag!=self.task[0] or self.ending:continue
                failures=0
                now=time.monotonic()
                dt=now-t
                if active and dt>4:
                    if auto:auto.pair=None
                    self.result.emit(tag,'推理耗时较长 · 重新确认画面',None,None,self.device)
                    prev=None;continue
                if auto:
                    timing=dict(capture_ms=round(capture_ms,2),read_ms=round(read_ms,2),
                                analysis_ms=0. if cache_hit else round(source_analysis_ms,2),
                                source_analysis_ms=round(source_analysis_ms,2),cache_hit=cache_hit,
                                frame_ms=round(dt*1000,2),stable_ms=round((now-stable_since)*1000,2))
                    rep=dict(rep,timing=timing)
                    if not rep['error'] and dt<2.0:
                        if not preview:
                            auto.table(grab,img,b,rep,model)
                        elif _preview_discard(b,auto):
                            auto.table(grab,img,b,rep,model,prime=True)
                    else:
                        auto.pair=None
                        if rep['error'] and not preview and not auto.fallback(grab,img):
                            auto.status='等待复核 · '+rep['error'][:34]
                if not preview:
                    self.result.emit(tag,rep['error'],b,rep,self.device if src in ('实时','截图') else '离线')
            except WaitForTable as e:
                prev=None
                if auto:auto.pair=None
                if auto and (not grab or not grab.hwnd):auto.status=str(e)
                self.result.emit(tag,str(e),None,None,self.device)
            except Exception as e:
                failures+=1;prev=None
                if auto:auto.pair=None
                if auto:auto.status='正在重试 · '+str(e)[:42]
                try:(ROOT/'live'/'error.log').write_text(traceback.format_exc(),encoding='utf-8')
                except OSError:pass
                self.result.emit(tag,'分析失败 · '+str(e)[:57],None,None,self.device)
            if not active:
                if self.task[0]==tag:self.event.wait()
            else:
                # In a decision window promptly reconfirm the current slot.
                # Keep the skip grace period in Session independent of this cadence.
                self.event.wait(_delay(auto,failures,t,time.monotonic()))
        if grab is not None:grab.close()
