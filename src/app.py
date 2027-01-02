"""RiichiDesk. Run this file or the launcher next to it."""
import sys,os,traceback,time
from pathlib import Path
from paths import ROOT,DOCS
from qt_paths import configure_qt
configure_qt()
sys.dont_write_bytecode=True
os.environ.setdefault('QT_SCALE_FACTOR_ROUNDING_POLICY','PassThrough')
from vision import dpi
dpi()
from PyQt5.QtWidgets import (QApplication,QDialog,QWidget,QHBoxLayout,QVBoxLayout,
    QGridLayout,QCheckBox,QLineEdit,QSpinBox,QFileDialog,QTextBrowser,QShortcut)
from i18n import choose,is_en,set_language
from ui_text import ui,QLabel,QPushButton,QComboBox
from play_cycle import PlayClock, INTERVALS, OPTIONS, ROOMS, REST_SECONDS
from game_text import translate
from PyQt5.QtGui import QIcon,QPixmap,QPainter,QColor,QFont,QKeySequence
from PyQt5.QtCore import Qt,QTimer,QSize,QRectF,QThread,QSettings
from panel import Panel,MINT,SOFT,AMBER,BG,TEXT
from engine import Board,compact,parse,parse_melds,PLAYERS,HONORS
from reference import Writer,demo,ev_text,win_text,waits_text,ranked_text,forecast
from engine import shan_name
from reader import Reader
CSS="""
QWidget{font-family:'Microsoft YaHei UI';font-size:13px;color:#eef4f8;background:#0e151e;}
QPushButton,QComboBox,QSpinBox,QLineEdit{background:#1e2d3c;border:1px solid #304255;border-radius:6px;padding:6px 9px;}
QPushButton:hover,QComboBox:hover,QLineEdit:focus{border-color:#69cbb2;background:#213d42;}
QPushButton:disabled{color:#778797;}
QPushButton#go{font-weight:bold;background:#6ce0bc;color:#0b2926;border:1px solid #6ce0bc;}
QPushButton#go:hover{background:#93ebd2;}
QPushButton#stop{background:#563a33;color:#ffd7b0;border-color:#855647;font-weight:bold;}
QPushButton#finish:checked{background:#594724;color:#ffe1a4;border-color:#d7a955;font-weight:bold;}
QToolTip{font-size:13px;color:#f7f8fa;background:#283e51;border:1px solid #55758e;padding:6px;}
QComboBox QAbstractItemView{background:#1e2d3c;selection-background-color:#296553;}
QTextBrowser{background:#f6f7f6;color:#172332;font-size:15px;border:0;padding:12px;}
"""
def button(name,fn,tip=''):
    q=QPushButton(name);q.clicked.connect(fn);q.setToolTip(tip);q.setCursor(Qt.PointingHandCursor)
    return q
def icon():
    pm=QPixmap(96,96);pm.fill(Qt.transparent);p=QPainter(pm);p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen);p.setBrush(QColor('#183f41'));p.drawRoundedRect(1,1,94,94,20,20)
    p.setBrush(QColor('#6ce0bc'));p.drawRoundedRect(22,15,52,66,8,8)
    p.setBrush(QColor('#123a3d'))
    for x,y in [(38,33),(58,33),(48,48),(38,63),(58,63)]:p.drawEllipse(x-5,y-5,10,10)
    p.end();return QIcon(pm)

class Editor(QDialog):
    def __init__(self,b,parent):
        super().__init__(parent);self.setWindowTitle(ui('校对与录入  ·  四人日麻'))
        self.original=b
        self.resize(787,474)
        v=QVBoxLayout(self);v.setSpacing(12)
        v.addWidget(QLabel('万 m　筒 p　索 s　东南西北白发中 1–7z　赤五 0m / 0p / 0s　　例　123m456p789s东东白白'))
        row=QHBoxLayout();v.addLayout(row)
        self.hand=QLineEdit(compact(b.hand));self.hand.setMinimumWidth(235)
        self.ind=QLineEdit(compact(b.indicators));self.ind.setMaximumWidth(118)
        for name,w in [('手牌',self.hand),('宝牌指示牌',self.ind)]:
            row.addWidget(QLabel(name));row.addWidget(w)
        self.left=QSpinBox();self.left.setRange(-1,70);self.left.setSpecialValueText(ui('未知'));self.left.setValue(b.left)
        row.addWidget(QLabel('余牌'));row.addWidget(self.left)
        row=QHBoxLayout();v.addLayout(row)
        for name,key in [('场风','round'),('自风','seat')]:
            q=QComboBox();q.addItems(list(HONORS[:4]));q.setCurrentIndex(getattr(b,key));setattr(self,key,q)
            row.addWidget(QLabel(name));row.addWidget(q)
        self.offer=QComboBox();self.offer.addItems(['无来牌','下家末张','对家末张','上家末张'])
        self.offer.setCurrentIndex(max(0,b.incoming));row.addWidget(QLabel('可鸣牌'));row.addWidget(self.offer)
        self.counters=[]
        for caption,count in [('本场',b.honba),('供托',b.sticks)]:
            ctr=QSpinBox();ctr.setRange(0,99);ctr.setValue(count);self.counters.append(ctr)
            row.addWidget(QLabel(caption));row.addWidget(ctr)
        row.addStretch(1)
        row.addWidget(QLabel('摸牌填在末尾'))
        grid=QGridLayout();v.addLayout(grid);self.cells=[]
        for i,heading in enumerate(('座位','牌河 · 按先后顺序','明副露 · 各组空格分开','被鸣走','立直')):
            grid.addWidget(QLabel(heading),0,i)
        for i,name in enumerate(PLAYERS):
            grid.addWidget(QLabel(name),i+1,0)
            river=QLineEdit(compact(b.rivers[i]));river.setMinimumWidth(231)
            calls=QLineEdit(' '.join(('!' if g[0] in b.ankans[i] else '')+compact(g) for g in b.melds[i]));calls.setMinimumWidth(160)
            taken=QLineEdit(compact(b.taken[i]));taken.setMaximumWidth(96)
            ready=QCheckBox();ready.setChecked(b.riichi[i])
            self.cells.append((river,calls,taken,ready))
            for j,item in enumerate(self.cells[-1]):grid.addWidget(item,i+1,j+1)
        hint=QLabel('待吃碰时把来牌填到该家牌河末尾并选来源。已鸣走的牌不再留河。暗杠用 !1111m 表示。')
        hint.setStyleSheet('color:#a7b8c9;');v.addWidget(hint)
        self.warn=QLabel('保存后分析静态局面，点「开始读屏」可返回实局。');self.warn.setStyleSheet('color:#f4c579;');v.addWidget(self.warn)
        bar=QHBoxLayout();bar.addStretch(1);bar.addWidget(button('取消',self.reject))
        save=button('保存并分析',self.submit);save.setObjectName('go');bar.addWidget(save);v.addLayout(bar)
    def submit(self):
        try:
            b=Board(hand=parse(self.hand.text()),indicators=parse(self.ind.text()),seat=self.seat.currentIndex(),
                round=self.round.currentIndex(),left=self.left.value(),scores=self.original.scores,kyoku=self.original.kyoku)
            for i,(river,calls,taken,ready) in enumerate(self.cells):
                b.rivers[i]=parse(river.text())
                for raw in calls.text().replace('，',' ').replace(',',' ').replace('/',' ').replace(';',' ').split():
                    g=parse(raw.lstrip('!'))
                    if not g:raise ValueError('请输入完整副露')
                    b.melds[i].append(g)
                    if raw.startswith('!'):b.ankans[i].append(g[0])
                b.riichi[i]=ready.isChecked();b.taken[i]=parse(taken.text())
            b.incoming=self.offer.currentIndex() or -1
            b.honba,b.sticks=[x.value() for x in self.counters]
            if b.hand==self.original.hand and b.melds==self.original.melds:b.banned=list(self.original.banned)
            if b.check():raise ValueError(b.check())
            self.out=b;self.accept()
        except ValueError as e:self.warn.setText(str(e))

class OpenTable(QThread):
    """Waiting for the previous WebEngine host to exit must not block F8 or the UI."""
    error=''
    resume=False
    background=False
    opened=None
    def run(self):
        try:
            from table_link import open_table
            if self.resume:
                self.opened=open_table(resume=True,background=self.background)
            elif not open_table():self.error='牌桌没有就绪，请重新打开'
        except Exception as exc:
            self.error=str(exc) or '未能打开独立牌桌'


class Window(QWidget):
    def __init__(self,cpu=False,folder=None,guard=None):
        super().__init__();self.setWindowTitle(ui('雀魂读牌台  ·  RiichiDesk'));self.setWindowIcon(icon())
        self.guard=guard
        import psutil
        self.panel_created=psutil.Process().create_time()
        from watch_check import logon_id
        self.logon_id=logon_id()
        self.heartbeat_epoch=0
        self.next_watch_check=0.
        self.restarting=False
        self.resting=False
        self.break_until=None
        hours=QSettings('RiichiDesk','Desktop').value('break_hours',6)
        self.play_clock=PlayClock(next((h for h in INTERVALS if str(h)==str(hours)),6))
        self.resume_background=False
        self.writer=Writer(folder);self.reader=Reader(cpu);self.reader.result.connect(self.on_result)
        self.tag=-1;self.src='暂停';self.data=None;self.b=None;self.rep=None;self.closing=False
        self.auto=None;self.auto_signature=None
        self.opener=None;self.start_when_ready=False;self.host_missing_since=None
        self.stop_reason=''
        self.last_ok=0;self.last_write=0;self.written='';self.last_frame='';self.history=None
        self.setStyleSheet(CSS)
        body=QVBoxLayout(self);body.setContentsMargins(14,8,14,8);body.setSpacing(5)
        bar=QHBoxLayout();bar.setSpacing(6);body.addLayout(bar)
        logo=QLabel('雀魂读牌台');logo.setStyleSheet('font-size:17px;font-weight:600;color:#f3f8f8;')
        bar.addWidget(logo);bar.addStretch(1)
        self.language=button(choose('English','中文'),self.switch_language,'English / 简体中文')
        self.language.setAccessibleName('English / 简体中文')
        bar.addWidget(self.language)
        self.wind=QComboBox();self.wind.addItems(['场风自动','东场','南场','西场','北场'])
        self.wind.setMinimumWidth(91);self.wind.setToolTip('自动识别东场与南场，延长局可手动指定')
        self.wind.currentIndexChanged.connect(self.apply_wind);bar.addWidget(self.wind)
        self.style_box=QComboBox();self.style_box.addItems(['攻守期望','期望得点','自摸期望']);self.style_box.setMinimumWidth(94)
        self.update_style_tip();self.style_box.currentIndexChanged.connect(self.recalc)
        bar.addWidget(self.style_box)
        self.go=button('开始读屏',self.toggle,'只读可见的雀魂游戏客户区 · 本窗口按空格也可切换')
        bar.addWidget(self.go)
        self.copybtn=button('复制快照',self.copy,'复制当前快照到本地剪贴板，由你决定是否粘贴')
        self.expand=button('全部方案',self.options,'比较所有切牌与每种鸣牌后的合法弃牌')
        for item in [self.expand,button('校对',self.edit,'手动输入、改牌和风位'),button('读图',self.load_file,'选择裁到游戏客户区的 PNG 或 JPG'),
                     button('示例',self.sample,'打开静态演示局面'),button('规则',self.guide,'日麻规则与役种一览'),self.copybtn]:bar.addWidget(item)
        self.line=QLabel();self.line.setMinimumWidth(100)
        from PyQt5.QtWidgets import QSizePolicy
        self.line.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.line.setStyleSheet('font-size:12px;color:#93b3c7;')
        body.addWidget(self.line)
        self.panel=Panel();body.addWidget(self.panel,1)
        foot=QHBoxLayout();body.addLayout(foot)
        self.footer=QLabel()
        self.footer.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.footer.setStyleSheet('color:#8fa8bd;font-size:11px;')
        foot.addWidget(self.footer,1)
        self.break_note=QLabel('定时休息')
        self.break_note.setStyleSheet('color:#83d8bd;font-size:12px;')
        self.break_box=QComboBox()
        self.break_box.addItems(['每 6 小时休息 1 小时','每 8 小时休息 1 小时','关闭定时休息'])
        self.break_box.setToolTip('仅累计自动对局时间。到时打完本场，关闭牌桌和读牌台，1 小时后自动恢复。休息期间按 F8 取消恢复。')
        self.break_box.setCurrentIndex(INTERVALS.index(self.play_clock.hours))
        self.break_box.currentIndexChanged.connect(self.change_break)
        self.break_box.activated.connect(lambda i: QSettings('RiichiDesk','Desktop').setValue('break_hours',INTERVALS[i]))
        foot.addWidget(self.break_note);foot.addWidget(self.break_box)
        files=button('查看牌表文件',self.openfiles,'打开当前快照目录和 34 种牌的 CSV 表')
        files.setStyleSheet('border:0;color:#83d8bd;background:transparent;font-size:12px;padding:1px 2px;');foot.addWidget(files)
        ops=QHBoxLayout();ops.setSpacing(9);body.addLayout(ops)
        self.room=QComboBox();self.room.addItems([r+' · '+m for r,m in OPTIONS])
        self.room.setToolTip('连续 3 次进场失败后逐级降房。金、玉、王座仅支持四人东。')
        self.adopt_btn=button('接管当前房间',self.adopt_room,'切换至当前房间并继续自动对局，保留本场结束后停止设置。')
        self.adopt_btn.hide()
        self.auto_btn=button('自动打麻将',self.toggle_auto,'仅向独立牌桌内部发送点击，按 F8 停止。Steam 窗口只读。使用违规辅助有账号处罚风险。')
        self.host_btn=button('打开独立牌桌',self.open_host,'打开或找回独立牌桌。首次需你在游戏内登录。')
        self.bg_btn=button('转到后台',self.background,'将独立窗口移到屏幕外继续渲染。无需留出左屏，点此可恢复。')
        self.finish_btn=button('本场结束后停止',self.toggle_finish,'延时停止 · 打完本场，包括连庄和延长局。终局后不再匹配，再点一次取消。')
        self.finish_btn.setObjectName('finish');self.finish_btn.setCheckable(True)
        self.finish_btn.setMinimumWidth(121)
        self.auto_note=QLabel();self.auto_note.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.auto_note.setStyleSheet('color:#f4c579;font-size:12px;')
        ops.addWidget(self.auto_note,1)
        for item in (self.host_btn,self.bg_btn,self.room,self.adopt_btn,self.finish_btn,self.auto_btn):ops.addWidget(item)
        self.watch=QTimer(self);self.watch.timeout.connect(self.poll_auto);self.watch.start(90)
        self.timer=QTimer(self);self.timer.timeout.connect(self.check_age);self.timer.start(800)
        self.hotkey=QShortcut(QKeySequence('Space'),self);self.hotkey.activated.connect(self.toggle)
        self.reader.start()
        screen=max(QApplication.screens(),key=lambda s:s.geometry().left())
        self.winId();self.windowHandle().setScreen(screen)
        a=screen.availableGeometry();h=max(662,min(1016,a.height()-62));w=max(733,round((h-96)*932/792)+32)
        def place():
            # Qt may apply the second screen's DPI again on first exposure.
            # Restore logical size after the Windows screen-change event.
            if self.isMaximized() or self.isMinimized():return
            self.resize(w,h)
            self.move(a.x()+max(0,(a.width()-w)//2),a.y()+max(0,(a.height()-h-31)//2))
        place()
        # Qt cancels child timers when their owning panel is destroyed.
        self.placement=QTimer(self)
        self.placement.setSingleShot(True)
        self.placement.timeout.connect(place)
        self.placement.start(240)
        self.copy_reset=QTimer(self)
        self.copy_reset.setSingleShot(True)
        self.copy_reset.timeout.connect(lambda:self.copybtn.setText('复制快照'))
        self.pause()
    def style_name(self):return self.style_box.currentData()
    def update_style_tip(self):
        self.style_box.setToolTip(choose(
            '攻守期望兼顾打点、和牌、有效听牌和放铳。对手频繁副露时，更重视速度。\n期望得点和自摸期望仍按两摸计算。',
            'Balanced weighs payout, wins, live waits and deal-in risk. Frequent calls by opponents favor faster hands.\nPoints EV and Tsumo EV use two draws.'))
    def switch_language(self):
        code=choose('en','zh')
        set_language(code)
        QSettings('RiichiDesk','Desktop').setValue('language',code)
        self.setWindowTitle(ui('雀魂读牌台  ·  RiichiDesk'))
        self.language.setText(choose('English','中文'))
        for cls in (QLabel,QPushButton,QComboBox):
            for item in self.findChildren(cls):item.retranslate()
        self.update_break_note()
        self.update_style_tip()
        # Redraw and refresh exports without resubmitting a hand or restarting autoplay.
        self.panel.update()
        if self.rep and self.b and not self.rep.get('error') and (
                self.src!='实时' or time.monotonic()-self.last_ok<5):
            self.writer.csv_last=''
            self.writer.publish(self.src,self.b,self.rep,self.style_name())
            self.update_info(self.b,self.rep,self.last_device)
    def notice(self,text,tip=None):
        self.auto_note.setText(text)
        self.auto_note.setToolTip(tip or text)
    def open_host(self,*,resume=False):
        if self.opener is not None or self.closing:return
        self.host_btn.setEnabled(False);self.bg_btn.setEnabled(False)
        self.host_btn.setText('正在打开…')
        self.notice('正在打开或找回独立牌桌…')
        self.opener=OpenTable(self)
        self.opener.resume=resume
        self.opener.background=self.resume_background
        self.opener.finished.connect(self.host_ready)
        self.opener.start()
    def host_ready(self):
        from table_link import table_id,host_alive,parked
        error=self.opener.error
        resume,opened=self.opener.resume,self.opener.opened
        self.opener.deleteLater();self.opener=None
        if self.closing:return
        self.host_btn.setEnabled(True);self.bg_btn.setEnabled(True)
        self.host_btn.setText('打开独立牌桌')
        ident=table_id()
        if resume and ident and opened!=ident:
            self.transition('实时',reason='牌桌已更换 · 自动已停止，请重新启用')
            return
        if (self.auto and self.auto.target and ident!=self.auto.target
                and (ident or not host_alive(self.auto.target))):
            self.transition('实时',reason='牌桌已更换 · 自动已停止，请重新启用')
        if error or not ident:
            if self.start_when_ready and (not self.guard or ident):self.transition('实时')
            error=error or '牌桌未就绪，请重试'
            if self.start_when_ready:error+=' · 等待自动重启'
            self.host_btn.setToolTip(error)
            self.notice(error)
            return
        self.host_btn.setToolTip('打开或找回独立牌桌')
        self.bg_btn.setText('显示牌桌' if parked() else '转到后台')
        if self.start_when_ready:
            self.begin_auto(ident)
        elif not self.auto:
            self.notice(self.stop_reason or '独立牌桌已打开 · 自动已关闭')
    def background(self):
        from table_link import park,parked,table_id
        ident=table_id()
        if not ident:
            self.notice('请先打开独立牌桌');return
        # A restore request must never race the next status tick into hiding
        # the very window the user is trying to bring back.
        if self.bg_btn.text()==ui('显示牌桌') or parked():self.open_host();return
        if not park(True,expected=ident):self.notice('牌桌未响应，请点「打开独立牌桌」重试')
        else:self.bg_btn.setText('显示牌桌')
    def apply_wind(self,index):
        self.reader.wind=index-1
        if self.src in ('实时','截图'):self.recalc()
    def toggle_auto(self,*,resume=False):
        if self.auto or self.start_when_ready:
            self.transition('实时');return
        from table_link import table_id
        ident=table_id()
        if ident and resume:
            self.transition('实时',reason='牌桌已更换 · 自动已停止，请重新启用')
            return
        if not ident or self.opener is not None:
            self.start_when_ready=True
            self.room.setEnabled(False);self.auto_btn.setText('取消启动  F8')
            self.arm_guard(ident)
            self.open_host(resume=resume)
            return
        self.begin_auto(ident)
    def begin_auto(self,ident,*,finish_after=False):
        from autoplay import Session
        from decision_log import DecisionLog
        self.style_box.setCurrentIndex(0);self.wind.setCurrentIndex(0)
        room,mode=self.room.currentData().split(' · ')
        session=Session(mode,DecisionLog(self.writer.folder,keep=4096),room=room)
        session.target=ident
        if finish_after:session.set_finish_after(True)
        self.transition('实时',auto=session)
    def adopt_room(self):
        from table_link import table_id
        prior=self.auto
        if not prior or prior.stopped.is_set() or not prior.lobby.mismatch:return
        title=prior.lobby.seen_title
        if title!=self.adopt_btn.property('tableTitle') or prior.target!=table_id():return
        choice=self.room.findData(title[:-3]+' · '+title[-3:])
        if choice<0:return
        self.room.setCurrentIndex(choice)
        self.begin_auto(prior.target,finish_after=prior.finish_after.is_set())
        self.poll_auto()
    def toggle_finish(self,checked):
        # Do not restart the reader or discard an in-progress call or riichi.
        if checked:self.play_clock.pending=False
        if self.guard and checked:self.guard.cancel()
        if self.auto:self.auto.set_finish_after(checked)
        self.poll_auto()
    def change_break(self,index):
        clock=self.play_clock
        clock.hours=INTERVALS[index]
        if clock.pending and not clock.due:
            clock.pending=False
            if self.auto:self.auto.set_finish_after(False)
        if not clock.hours:clock.reset()
        self.update_break_note()
        self.poll_auto()
    def update_break_note(self):
        clock=self.play_clock
        label='定时休息'
        if clock.pending:label='本场后休息'
        elif self.auto and clock.hours and not self.auto.finish_after.is_set():
            label='距休息 '+clock.remaining()
        if self.break_note.text()!=ui(label):self.break_note.setText(label)
    def start_break(self):
        from table_link import table_id,parked
        session=self.auto
        if (self.guard and session.target and session.target==table_id()
                and self.guard.start_break(session.target,session.lobby.room,session.lobby.mode,
                                           self.reader.cpu,parked(),is_en())):
            self.resting=self.restarting=True
            self.break_until=time.time()+REST_SECONDS
            self.close()
        else:
            self.transition('实时',reason='休息计时器未启动，自动已停止')
    def arm_guard(self,ident):
        if not self.guard:return
        from table_link import parked
        room,mode=self.room.currentData().split(' · ')
        self.guard.arm(ident,room,mode,self.reader.cpu,parked() if ident else self.resume_background,is_en())
    def check_guard(self):
        g=self.guard
        if not g:return False
        from stall_guard import STOP_KEY,take_request
        if g.worker and g.worker.poll()==STOP_KEY:
            self.transition('实时')
            return True
        session=self.auto
        if session and (session.finish_after.is_set() or session.stopped.is_set()):
            if g.token:g.cancel()
            return False
        if not (session or self.start_when_ready):return False
        if not g.token:self.arm_guard(session.target if session else None)
        verified=session.log.last_verified if session and session.log else ''
        if time.monotonic()>=self.next_watch_check:
            self.next_watch_check=time.monotonic()+1.
            if (take_request(self.writer.folder,os.getpid(),self.panel_created,g.progress_epoch)
                    and verified==g.last_verified and g.worker and g.worker.poll() is None):
                g.deadline=time.monotonic()
        # A new panel starts with no verified discards. Never create a
        # restart loop on launch or shorten the ordinary in-game timeout.
        if (session and verified and verified==g.last_verified
                and not self.play_clock.pending and session.lobby.rank_stalled()
                and g.worker and g.worker.poll() is None):
            g.deadline=time.monotonic()
        if not g.poll(verified,g.background,is_en()):return False
        from table_link import table_id
        target=session.target if session else None
        if table_id() not in (None,target):
            self.transition('实时',reason='牌桌已更换 · 自动已停止，请重新启用')
            return True
        if session and session.log and session.log.last_verified!=verified:return False
        self.restarting=True
        g.release()
        self.close()
        return True
    def note_progress(self):
        self._progress_at=time.monotonic()
        self._progress_time=time.strftime('%Y-%m-%d %H:%M:%S')
        self._stalled=False
    def poll_auto(self):
        if not (self.auto or self.start_when_ready):return
        import ctypes
        if ctypes.windll.user32.GetAsyncKeyState(0x77)&0x8000:
            self.transition('实时');return
        session=self.auto
        if session:
            if getattr(session.room_switch,'blocked',False):
                self.transition('实时',reason=session.room_switch.reason)
                return
            if session.finished.is_set():
                if self.play_clock.pending and session.finish_after.is_set():self.start_break()
                else:self.transition('实时',reason=session.status)
                return
            if session.room_switch.switched:
                selected=self.room.findData(session.lobby.room+' · '+session.lobby.mode)
                if selected>=0 and self.room.currentIndex()!=selected:
                    self.room.setCurrentIndex(selected)
                    if self.guard:self.guard.cancel()
            clock=self.play_clock
            clock.observe(session,time.monotonic())
            if (clock.due and not session.finish_after.is_set() and not session.stopped.is_set()
                    and session.set_finish_after(True)):
                clock.pending=True
            self.update_break_note()
        if self.check_guard():return
        if not self.auto:
            self.publish_auto()
            return
        armed=self.auto.finish_after.is_set()
        manual=armed and not self.play_clock.pending
        self.finish_btn.setChecked(manual)
        self.finish_btn.setText('取消预约' if manual else '本场结束后停止')
        if self.auto.confirmations!=self._progress_changes:
            self._progress_changes=self.auto.confirmations
            self.note_progress()
            self._last_action=self._progress_time
        self._stalled=time.monotonic()-self._progress_at>=90
        seen=self.auto.lobby.seen_title
        can_adopt=bool(self.auto.lobby.mismatch and seen and (seen[:-3],seen[-3:]) in OPTIONS)
        if self.adopt_btn.property('tableTitle')!=seen:
            self.adopt_btn.setProperty('tableTitle',seen)
            if can_adopt:self.adopt_btn.setText('接管'+seen)
        self.adopt_btn.setVisible(can_adopt)
        msg=('本场后休息' if self.play_clock.pending else '本场后停' if armed else '自动中')+'  ·  '+self.auto.status
        if self.auto.lobby.mismatch:msg=self.auto.lobby.mismatch
        elif self._stalled:msg='90 秒未见进展 · '+msg
        counts=choose(f'发送 {self.auto.count} / 画面变化 {self.auto.confirmations}',
                      f'Sent {self.auto.count} / Screen changes {self.auto.confirmations}')
        hint=''
        if self.guard and self.guard.token:
            hint='\n'+choose('连续 30 分钟无出牌进展时重启牌桌和读牌台','Restart both windows after 30 minutes without verified play')
            if self._stalled:msg=choose('预计重启 ','Restart at ')+self.guard_time()+' · '+msg
            if not self.guard.worker or self.guard.worker.poll() is not None:
                msg='重启监控未就绪 · '+msg
        self.notice(msg,msg+'\n'+counts+'   '+self.auto.last_feedback+hint)
        self.publish_auto()
    def guard_time(self):
        deadline=time.time()+self.guard.deadline-time.monotonic()
        return time.strftime('%H:%M:%S',time.localtime(round(deadline)))
    def publish_auto(self):
        import json
        session=self.auto
        state=dict(enabled=bool(session), mode=session.lobby.mode if session else '',
                   break_hours=self.play_clock.hours,play_seconds=int(self.play_clock.seconds),
                   break_pending=self.play_clock.pending,resting=self.resting,break_until=self.break_until,
                   sent=session.count if session else 0,changes=session.confirmations if session else 0,
                   finish_after=bool(session and session.finish_after.is_set()),
                   status=session.status if session else self.stop_reason or '已关闭',last=session.last_feedback if session else '')
        if self.guard:
            active=bool(self.guard.token and self.guard.worker and self.guard.worker.poll() is None)
            now=int(time.time())
            if not 0<=now-self.heartbeat_epoch<15:self.heartbeat_epoch=now
            allowed=bool(self.guard.token and not self.closing and not self.restarting
                         and (self.start_when_ready or (session and not session.stopped.is_set()
                             and not session.finish_after.is_set() and not session.finished.is_set())))
            if (self.start_when_ready or self.restarting) and not session:
                state['room'],state['mode']=self.room.currentData().split(' · ')
            state.update(panel_pid=os.getpid(),panel_created=self.panel_created,logon_id=self.logon_id,
                         heartbeat_epoch=self.heartbeat_epoch,verified_progress_epoch=self.guard.progress_epoch,
                         watchdog_pid=int(self.guard.worker.pid) if active and isinstance(self.guard.worker.pid,int) else 0,
                         background=bool(getattr(self.guard,'background',False)),cpu=bool(self.reader.cpu),
                         language='en' if is_en() else 'zh',target=session.target if session else None,
                         restarting=self.restarting,resume_allowed=allowed)
            state.update(watchdog=active,watchdog_waiting=self.start_when_ready,
                         watchdog_deadline=self.guard_time() if active else None)
        if session:
            state.update(room=session.lobby.room,seen_title=session.lobby.seen_title,
                         bronze_fallback=session.room_switch.switched and session.lobby.room=='铜之间',
                         room_failures=getattr(session.room_switch,'failures',0),menu_step=session.menu_step,
                         menu_sent_at=session.menu_sent_at,menu_attempt=session.menu_attempt,
                         room_mismatch=bool(session.lobby.mismatch),room_verified=session.lobby.confirmed,
                         last_board_change=self._last_board_change,last_action_change=self._last_action,
                         last_verified_discard=session.log.last_verified if session.log else '',
                         last_progress=self._progress_time,stalled=self._stalled,
                         recovery_changes=session.recoveries,last_recovery=session.last_recovery)
        if self.resting:
            state.update(enabled=False,resume_allowed=False,watchdog=False,watchdog_waiting=False,
                         restarting=False,break_pending=False,play_seconds=0,watchdog_deadline=None,
                         status='休息中 · 按 F8 取消恢复')
        if self.auto_signature==state:return
        try:
            self.writer.put('自动状态.json',json.dumps(dict(time=time.strftime('%Y-%m-%d %H:%M:%S'),**state),ensure_ascii=False,indent=2))
            self.auto_signature=state
        except OSError:pass
    def transition(self,src,data=None,auto=None,reason=''):
        if self.guard:self.guard.cancel()
        if self.auto:self.auto.stop()
        self.start_when_ready=False;self.host_missing_since=None;self.stop_reason=reason
        self.auto=auto
        if not auto:self.play_clock.reset()
        self.update_break_note()
        if auto and not auto.finish_after.is_set():self.arm_guard(auto.target)
        self.adopt_btn.hide()
        self._progress_changes=0
        self._progress_board=None
        self._last_board_change=self._last_action=''
        self.note_progress()
        self.publish_auto()
        self.auto_btn.setText('停止自动  F8' if auto else '自动打麻将')
        self.auto_btn.setObjectName('stop' if auto else '')
        self.auto_btn.style().unpolish(self.auto_btn);self.auto_btn.style().polish(self.auto_btn)
        self.room.setEnabled(not auto);self.style_box.setEnabled(not auto)
        self.finish_btn.setEnabled(bool(auto));self.finish_btn.setChecked(bool(auto and auto.finish_after.is_set()))
        self.finish_btn.setText('本场结束后停止')
        self.notice(reason or ('自动已关闭   ·   段位场使用违规辅助有账号处罚风险' if not auto else '核对雀魂窗口…'))
        self.footer.setText('余局收益与放铳风险为估计值 · 悬停候选看计算明细' if self.style_name()=='攻守期望' else '原两摸算法 · 未扣放铳损失')
        self.src=src;self.data=data;self.rep=None;self.last_ok=0;self.written='';self.last_write=0
        self.wind.setEnabled(not auto and src in ('实时','截图','暂停'))
        self.tag=self.reader.send(src,data,self.style_name(),auto);self.copybtn.setEnabled(False);self.expand.setEnabled(False)
        live=src=='实时'
        self.go.setText('暂停读屏' if live else '开始读屏')
        self.go.setObjectName('stop' if live else 'go')
        self.go.style().unpolish(self.go);self.go.style().polish(self.go)
        txt='已暂停 · 点击开始读屏或打开示例' if src=='暂停' else '正在读取…'
        self.line.setText(txt);self.panel.show_board(self.b if src=='暂停' else None,None,txt,self.style_name())
        self.writer.publish('已暂停' if src=='暂停' else '正在确认',style=self.style_name())
    def toggle(self):
        if self.src=='实时':self.pause()
        else:self.transition('实时')
    def pause(self):self.transition('暂停')
    def sample(self):self.transition('示例',demo())
    def recalc(self):
        if self.src!='暂停':self.transition(self.src,self.data)
    def edit(self):
        original=self.src;data=self.data
        b=self.b or Board()
        self.pause()
        d=Editor(b,self)
        if d.exec_()==QDialog.Accepted:self.transition('手动',d.out)
        elif original!='暂停':self.transition(original,data)
    def load_file(self):
        if self.auto:self.transition('实时')
        f,_=QFileDialog.getOpenFileName(self,ui('打开游戏截图'),'',ui('图片 (*.png *.jpg *.jpeg *.bmp *.webp)'))
        if f:self.transition('截图',f)
    def openfiles(self):os.startfile(str(self.writer.folder))
    def options(self):
        from expectation import sortkey
        from html import escape
        r=self.rep
        if not r or r.get('error'):return
        rows=[c for c in r['options'] if c['action'] in ('切牌','待摸','跳过','立直')]
        for branch in r['branches']:rows.extend(branch['choices'])
        rows.sort(key=sortkey)
        d=QDialog(self);d.setWindowTitle(ui('全部方案')+'  ·  '+ui(self.style_name())+'  ·  '+ui('静态快照')+' '+time.strftime('%H:%M:%S'))
        d.resize(948,min(715,self.screen().availableGeometry().height()-75))
        v=QVBoxLayout(d);view=QTextBrowser(d)
        smart='utility' in r['best']
        intro='估值 = 88% 余局毛期望 + 12% 两摸期望 + 和牌偏好 + 牌效修正 − 加权放铳损失 − 立直棒净支出 + 终盘听牌奖励。损失列按加权前显示。' if smart else '两次自摸机会内的自摸、荣和贡献点数相加得到期望得点。'
        if is_en():
            intro=('Utility blends long-horizon gross EV (88%) and two-draw EV (12%) with hand shape, win preference, and endgame tenpai. Weighted deal-in losses and the net riichi cost are deducted. The cost column is unweighted.' if smart else
                   'Expected points include both tsumo and ron opportunities over the next two draws.')
        if smart:
            intro+=choose(' 速度偏好已计入排序，优先有活张的听牌和有收益的立直。对手副露越频繁，越重视抢先和牌。速度分不计入期望得点。',
                          ' Ranking favors live waits and worthwhile riichi, with more urgency when opponents call often. Speed adjustments are excluded from points EV.')
        body=['<h3>'+choose('所有合法操作与后续弃牌','Legal moves and follow-up discards')+'</h3>',
              '<p>'+intro+'</p>',
              '<table width="100%" cellspacing="1" cellpadding="6"><tr bgcolor="#daebe6">']
        headers=['方案','估值','余局和率','和牌均值','两摸期望','放铳损失','向听','役种与有效牌'] if smart else ['方案','期望点','自摸 / 点','荣和 / 点','听牌率','期末向听','危险','有效牌']
        for name in headers:body.append('<th>'+ui(name)+'</th>')
        body.append('</tr>')
        for i,c in enumerate(rows):
            values=[c['label'],ev_text(c),f"{c['tsumo2']:.2%} / {c['ev_tsumo']:.2f}" if c['ev'] is not None else '—',
                f"{c['ron2']:.2%} / {c['ev_ron']:.2f}" if c['ev'] is not None else '—',f"{c['ready2']:.1%}",
                f"{c['expected_shanten']:.3f}",str(c['risk']) if c['discard'] else '—',waits_text(c)]
            if smart:
                values=[c['label'],ranked_text(c),forecast(c),f"{c['projected_value']:,.0f}",ev_text(c),
                        f"{c['deal_loss']:.0f}",str(c['shanten']),' · '.join(c['routes'])+'　'+waits_text(c)]
            color='#c4f2dd' if not i else '#eaf0f1' if i%2 else '#ffffff'
            widths=(16,8,12,12,8,9,7,28)
            cells=[]
            for k,x in enumerate(values):
                val=escape(translate(x)).replace(' → ','→')
                if k in (2,3):val=val.replace(' / ','<br>')
                cells.append(f'<td width="{widths[k]}%" valign="middle">'+val+'</td>')
            body.append('<tr bgcolor="'+color+'">'+''.join(cells)+'</tr>')
        body.append('</table><p>'+choose('这是打开时的快照。放铳估计来自牌河、副露、立直与巡目，尚未通过牌谱校准。','Snapshot at opening time. Deal-in risk uses discards, calls, riichi and turn count. It has not been calibrated on match logs.')+'</p>')
        view.setHtml(''.join(body));v.addWidget(view);d.exec_()
    def guide(self):
        d=QDialog(self);d.setWindowTitle(ui('四人日麻  ·  规则与役种'));d.resize(805,min(685,self.screen().availableGeometry().height()-70))
        v=QVBoxLayout(d);view=QTextBrowser(d);view.setOpenExternalLinks(True)
        view.setMarkdown((DOCS/choose('RULES.md','RULES_EN.md')).read_text(encoding='utf-8'))
        v.addWidget(view);d.exec_()
    def copy(self):
        if self.rep and not self.rep.get('error') and (self.src!='实时' or time.monotonic()-self.last_ok<5):
            QApplication.clipboard().setText(self.writer.last)
            self.copybtn.setText('快照已复制');self.copy_reset.start(1400)
    def on_result(self,tag,msg,b,r,device):
        if tag!=self.tag or self.closing:return
        now=time.monotonic()
        ok=bool(b and r and not r.get('error'))
        self.b=b;self.rep=r;self.copybtn.setEnabled(ok);self.expand.setEnabled(bool(ok and r.get('options')))
        self.last_device=device
        if ok:
            self.last_ok=now
            if self.auto and b.kyoku and b.left>=0:
                # Opponents can keep playing while our client is blocked.
                board=(b.round,b.kyoku,b.honba,b.left,tuple(map(len,b.rivers)))
                if board!=self._progress_board:
                    self._progress_board=board
                    self._last_board_change=time.strftime('%Y-%m-%d %H:%M:%S')
                    if self.auto.lobby.confirmed and b.riichi[0]:
                        self.note_progress()
                        if self.guard and not (b.warnings or b.missing or b.check()):self.guard.riichi(b)
            if self.written!=b.signature() or now-self.last_write>1.5:
                self.writer.publish(self.src,b,r,self.style_name());self.written=b.signature();self.last_write=now
            self.update_info(b,r,device)
        else:
            self.last_ok=0
            if self.written!=msg:
                self.writer.publish('暂无建议 · '+msg,style=self.style_name());self.written=msg
            self.line.setStyleSheet('color:#eac18a;font-size:12px;')
            self.display_line(device,msg,msg)
        self.panel.show_board(b,r,msg,self.style_name())

    def display_line(self,device,note,tip):
        self.line.setToolTip(tip)
        stamp=time.strftime('%H:%M:%S') if self.src=='实时' else ''
        self.line.setText('  ·  '.join(x for x in [self.src,device,stamp,note[:115]] if x))

    def update_info(self,b,r,device):
        s=r.get('search',{})
        if self.style_name()=='攻守期望':
            name=s.get('device') or choose('牌形','Shape')
            caption=choose('决策','Search')+' · '+name
            if s.get('trials'):
                caption+=choose(f"  /  {s['policies']} 条策略 × {s['trials']:,} 路径  /  每条计分抽样 {s['samples']:,}  /  {s['ms']} ms",
                                f"  /  {s['policies']} policies × {s['trials']:,} paths  /  {s['samples']:,} scores per policy  /  {s['ms']} ms")
            else:caption+='  /  '+(s.get('reason') or choose('当前采用计分和概率枚举','Enumerated scores and probabilities'))
            self.footer.setText(caption+choose('   ·   余局和率与风险为估计值','   ·   Estimated win rate and risk'))
            tip=self.footer.text()
            if s.get('trials'):
                tip+=choose(f"\n{s['branches']} 个候选，额外比较 {s['flush_policies']} 条染手策略，最多 {s['depth']} 摸",
                            f"\n{s['branches']} actions, {s['flush_policies']} extra flush strategies, up to {s['depth']} draws")
                tip+=choose(f"\n决策缓存 {s['mib']} MiB，计算前空闲 {s['free_mib']} MiB，预留 {s['reserve_mib']} MiB",
                            f"\nCache {s['mib']} MiB, free before search {s['free_mib']} MiB, reserve {s['reserve_mib']} MiB")
            self.footer.setToolTip(tip)
        note=ui('已确认' if self.src=='实时' else '静态快照')
        if b.events:note+='   '+'  '.join(translate(e['text']) for e in b.events)
        if r.get('notes'):note+='   '+' · '.join(map(translate,r['notes'][:2]))
        elif self.src in ('实时','截图'):note+=choose('    单牌最低模型分 ','    Lowest tile confidence ')+f'{b.confidence:.0%}'
        if self.writer.error:note=self.writer.error
        self.line.setStyleSheet('color:#eac18a;font-size:12px;' if r.get('notes') else 'color:#81cfb6;font-size:12px;')
        self.display_line(device,note,' · '.join(map(translate,r['notes'])) if r.get('notes') else note)
    def check_age(self):
        from table_link import parked,keep_rendering,table_id,host_alive,recall_active
        if self.auto and not self.auto.stopped.is_set() and not self.closing:
            target=self.auto.target
            if target and table_id()!=target:
                # A closing process and its replacement must never share a queue.
                now=time.monotonic()
                if self.host_missing_since is None:self.host_missing_since=now
                if now-self.host_missing_since>1.2 and not host_alive(target):
                    if self.guard and self.guard.token and not table_id():
                        self.auto.status='牌桌已关闭 · 等待自动重启'
                    else:self.transition('实时',reason='牌桌已关闭或更换 · 自动已停止')
            else:
                self.host_missing_since=None
                if self.opener is None:keep_rendering(target)
        background=parked()
        if background and self.opener is None and recall_active(self.auto.target if self.auto else None):
            background=False
        if self.guard and self.guard.token and self.auto and self.host_missing_since is None:
            self.guard.background=background
        self.bg_btn.setText('显示牌桌' if background else '转到后台')
        if self.src=='实时' and self.last_ok and time.monotonic()-self.last_ok>5:
            self.on_result(self.tag,'画面已超时，等待重新确认',None,None,'')
    def closeEvent(self,event):
        if not self.closing:
            if self.guard and not self.restarting:self.guard.cancel()
            self.closing=True;self.timer.stop();self.watch.stop()
            self.placement.stop();self.copy_reset.stop()
            self.reader.finish();self.writer.publish('已关闭')
            self.start_when_ready=False
            self.setWindowTitle(ui('雀魂读牌台 · 正在关闭…'))
            self.setEnabled(False)
            self.notice('正在关闭读牌台…')
            from table_link import parked,park
            if not self.restarting and parked():park(False)
            self.auto=None;self.publish_auto()
        if self.reader.isRunning() or (self.opener and self.opener.isRunning()):
            event.ignore();QTimer.singleShot(100,self.close)
        else:event.accept();QApplication.instance().quit()

def panel_lock(*,resume=False):
    """A second launch during shutdown waits until the old panel releases its lock."""
    import ctypes as C
    from ctypes import wintypes as W
    kernel=C.WinDLL('kernel32',use_last_error=True)
    kernel.CreateMutexW.restype=W.HANDLE
    u=C.windll.user32
    u.FindWindowW.restype=W.HWND
    deadline=time.monotonic()+10
    while True:
        handle=kernel.CreateMutexW(None,False,r'Local\RiichiDesk_Desktop_v1')
        if not handle:raise C.WinError(C.get_last_error())
        if C.get_last_error()!=183:return handle
        kernel.CloseHandle(W.HANDLE(handle))
        if resume:return None
        target=u.FindWindowW(None,'雀魂读牌台  ·  RiichiDesk') or u.FindWindowW(None,'Mahjong Soul  ·  RiichiDesk')
        if target:
            h=W.HWND(target)
            if u.IsIconic(h) or not u.IsWindowVisible(h):u.ShowWindowAsync(h,9)
            u.SetForegroundWindow(h)
            return None
        if time.monotonic()>deadline:
            u.MessageBoxW(None,ui('读牌台仍在启动或关闭，请稍后重试。'),'RiichiDesk',48)
            return None
        time.sleep(.12)

def main():
    import argparse
    arg=argparse.ArgumentParser(description='RiichiDesk · 雀魂读牌台')
    arg.add_argument('--lang',choices=['zh','en'],help='Interface language / 界面语言')
    arg.add_argument('--cpu',action='store_true',help='CPU only / 仅使用 CPU')
    arg.add_argument('--resume',help=argparse.SUPPRESS)
    arg.add_argument('--carry-play-seconds',type=int,help=argparse.SUPPRESS)
    arg.add_argument('--background',action='store_true',help=argparse.SUPPRESS)
    arg.add_argument('--room',choices=tuple(ROOMS.values()),default='silver',
                     help='Target ranked room / 目标段位房间')
    group=arg.add_mutually_exclusive_group();group.add_argument('--image');group.add_argument('--demo',action='store_true')
    group.add_argument('--paused',action='store_true')
    group.add_argument('--auto-east',action='store_true',help='Enable East autoplay / 四人东自动')
    group.add_argument('--auto-south',action='store_true',help='Enable South autoplay / 四人南自动')
    cfg=arg.parse_args()
    choice=(next(k for k,v in ROOMS.items() if v==cfg.room),'四人南' if cfg.auto_south else '四人东')
    if choice not in OPTIONS:arg.error('This room supports East only / 本房间仅支持四人东')
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling,True)
    app=QApplication([sys.argv[0]]);app.setStyle('Fusion');app.setStyleSheet(CSS)
    saved=QSettings('RiichiDesk','Desktop').value('language','zh')
    set_language(cfg.lang or ('en' if saved=='en' else 'zh'))
    from stall_guard import Guard,channel,authorized
    page=channel()
    handle=panel_lock(resume=bool(cfg.resume))
    if not handle:return 0
    if cfg.resume and not authorized(page,cfg.resume):return 0
    if cfg.resume:
        from watch_check import snapshot
        previous=snapshot()
    win=Window(cpu=cfg.cpu,guard=Guard(page))
    if cfg.resume:
        win.play_clock.restore(previous)
        win.break_box.setCurrentIndex(INTERVALS.index(win.play_clock.hours))
        win.setAttribute(Qt.WA_ShowWithoutActivating)
        win.resume_background=cfg.background
    elif cfg.carry_play_seconds is not None and (cfg.auto_east or cfg.auto_south):
        # Panel-only update with the existing client. Elapsed time grants no
        # permission to enable autoplay or change the saved break interval.
        win.play_clock.restore({'play_seconds':cfg.carry_play_seconds})
        win.setAttribute(Qt.WA_ShowWithoutActivating)
    win.show()
    if cfg.auto_east or cfg.auto_south:
        win.room.setCurrentIndex(OPTIONS.index(choice))
        win.toggle_auto(resume=bool(cfg.resume))
    elif cfg.demo:win.sample()
    elif cfg.image:win.transition('截图',str(Path(cfg.image).resolve()))
    elif not cfg.paused:win.toggle()
    return app.exec_()
if __name__=='__main__':
    try:sys.exit(main())
    except Exception:
        (ROOT/'live').mkdir(exist_ok=True)
        (ROOT/'live'/'error.log').write_text(traceback.format_exc(),encoding='utf-8')
        import ctypes
        ctypes.windll.user32.MessageBoxW(None,ui('启动失败，详情见 live\\error.log'),'RiichiDesk',16)
        raise
