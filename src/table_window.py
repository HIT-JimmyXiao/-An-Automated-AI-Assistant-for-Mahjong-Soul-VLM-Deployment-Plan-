"""Separate, local left-screen view of the official international Chinese client.

The desk addresses only this host's verified render widget. The host never
requests a cursor move, keyboard event, foreground change or raw input.
"""
import ctypes as C
from ctypes import wintypes as W
import os,sys
from pathlib import Path
from qt_paths import configure_qt
configure_qt()
from PyQt5.QtCore import Qt, QEvent, QTimer, QUrl, QPoint, QPointF, pyqtSignal
from PyQt5.QtGui import QMouseEvent
from PyQt5.QtWidgets import QApplication
from PyQt5.QtWebEngineWidgets import QWebEnginePage, QWebEngineProfile, QWebEngineView

from table_link import (TITLE,TITLE_EN,TAP,ACK,PLACE,CLOSING,MUTEX,DUPLICATE,SCROLL_DOWN,SCROLL_UP,
                        _reachable,_move_into_view)
URL='https://game.maj-soul.com/1/'

class Page(QWebEnginePage):
    def javaScriptConsoleMessage(self,*args):
        pass  # Never forward web content or login messages to the reader log.

class Table(QWebEngineView):
    closed=pyqtSignal()

    def __init__(self,profile,language='zh'):
        super().__init__()
        self.closing=False
        self.home=None
        self._placing=False
        self._recall=QTimer(self)
        self._recall.setSingleShot(True)
        self._recall.timeout.connect(self._restore_selected)
        title=TITLE_EN if language=='en' else TITLE
        self.setWindowTitle(title)
        self.setPage(Page(profile,self))
        self.setContextMenuPolicy(Qt.NoContextMenu)
        self.busy=False
        self.titleChanged.connect(lambda _:self.setWindowTitle(title))

    def closeEvent(self,event):
        self.closing=True
        super().closeEvent(event)
        if event.isAccepted():self.closed.emit()
        else:self.closing=False

    def _ensure_native_visible(self):
        # SW_HIDE can leave Qt's internal visible flag set, making show()
        # a no-op. Repair that mismatch only on our own window's UI thread.
        if self.testAttribute(Qt.WA_DontShowOnScreen):return
        u=C.windll.user32
        h=W.HWND(int(self.winId()))
        if u.IsIconic(h):u.ShowWindow(h,4)  # SW_SHOWNOACTIVATE
        elif not u.IsWindowVisible(h):u.ShowWindow(h,8)  # SW_SHOWNA

    def _restore_selected(self):
        # Windows can activate the still-rendering HWND without moving it.
        if not self.closing and self.home is not None and not self._placing:
            self.place(False)

    def place(self,background):
        """Keep Qt's visibility and window state in sync with Windows."""
        if self.closing:return CLOSING
        screens=QApplication.screens()
        if not screens:return 0
        left=min(screens,key=lambda s:s.geometry().left())
        def reachable(rect):
            return any(s.availableGeometry().contains(rect.x()+64,rect.y()+8) for s in screens)
        nofocus=Qt.WA_ShowWithoutActivating
        prev=self.testAttribute(nofocus)
        self._recall.stop()
        self._placing=True
        self.setAttribute(nofocus,True)
        try:
            if background:
                if self.home is None:
                    self.home=(self.normalGeometry(),self.isMaximized())
                u=C.windll.user32
                h=W.HWND(int(self.winId()))
                before=W.RECT()
                u.GetClientRect(h,C.byref(before))
                ratio=self.devicePixelRatioF()
                # A minimized HWND has a zero-sized client. Qt still knows
                # the logical render size from before it was minimized.
                w=before.right or round(self.width()*ratio)
                hgt=before.bottom or round(self.height()*ratio)
                self.showNormal()
                self._ensure_native_visible()
                # Apply position and size in one native operation. During
                # WM_SIZE Qt's cached size may still say "maximized".
                r=W.RECT();client=W.RECT()
                if not u.GetWindowRect(h,C.byref(r)) or not u.GetClientRect(h,C.byref(client)):
                    return CLOSING
                outer_w=w+r.right-r.left-client.right
                outer_h=hgt+r.bottom-r.top-client.bottom
                x=u.GetSystemMetrics(76)-outer_w-96
                return ACK if u.SetWindowPos(h,None,x,r.top,outer_w,outer_h,0x14) else CLOSING
            if self.home is not None or not reachable(self.geometry()):
                rect,maximized=self.home or (self.normalGeometry(),True)
                self.showNormal()
                if not rect.isValid() or not reachable(rect):
                    rect=left.availableGeometry().adjusted(48,60,-48,-40)
                    maximized=True
                self.setGeometry(rect)
                if maximized:self.showMaximized()
            elif self.isMinimized():
                self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
                self.show()
            elif not self.isVisible():
                self.show()
            self._ensure_native_visible()
            if not self.testAttribute(Qt.WA_DontShowOnScreen):
                h=W.HWND(int(self.winId()))
                if not _reachable(h):
                    if not _move_into_view(h) or not _reachable(h):return 0
            self.home=None
            return ACK
        finally:
            self.setAttribute(nofocus,prev)
            self._placing=False

    def accepts(self):
        url=self.url()
        return (url.scheme()=='https' and url.host()=='game.maj-soul.com'
                and url.path().startswith('/1/') and self.isVisible() and not self.isMinimized())

    def tap(self,x,y):
        """Qt events carry local positions without any desktop mouse request."""
        if self.closing or self.busy or not self.accepts():return False
        ratio=self.devicePixelRatioF()
        local=QPoint(round(x/ratio),round(y/ratio))
        if not self.rect().contains(local):return False
        widget=self.focusProxy()
        if widget is None or not widget.isVisible():return False
        pt=widget.mapFrom(self,local)
        if not widget.rect().contains(pt):return False
        def send(kind,button,buttons):
            evt=QMouseEvent(kind,QPointF(pt),QPointF(local),QPointF(widget.mapToGlobal(pt)),
                            button,buttons,Qt.NoModifier)
            QApplication.sendEvent(widget,evt)
        def release():
            try:send(QEvent.MouseButtonRelease,Qt.LeftButton,Qt.NoButton)
            except RuntimeError:pass
            finally:self.busy=False
        self.busy=True
        send(QEvent.MouseMove,Qt.NoButton,Qt.NoButton)
        send(QEvent.MouseButtonPress,Qt.LeftButton,Qt.LeftButton)
        QTimer.singleShot(63,release)
        return True

    def scroll_rooms(self,x,y,direction):
        """A short local drag, never a tap on the partly visible fourth row."""
        if self.closing or self.busy or not self.accepts() or direction not in (-1,1):return False
        widget=self.focusProxy()
        if widget is None or not widget.isVisible():return False
        scale=self.devicePixelRatioF()
        start=QPoint(round(x/scale),round(y/scale))
        length=round(.245*min(self.height(),self.width()*9/16))
        if length<40:return False
        points=[start-QPoint(0,round(direction*length*i/8)) for i in range(9)]
        if not all(self.rect().contains(p) and widget.rect().contains(widget.mapFrom(self,p))
                   for p in points):return False
        def event(p,kind,button,buttons):
            pt=widget.mapFrom(self,p)
            QApplication.sendEvent(widget,QMouseEvent(kind,QPointF(pt),QPointF(p),
                QPointF(widget.mapToGlobal(pt)),button,buttons,Qt.NoModifier))
        def advance(i):
            try:
                if i<len(points):
                    event(points[i],QEvent.MouseMove,Qt.NoButton,Qt.LeftButton)
                    QTimer.singleShot(22,lambda:advance(i+1))
                    return
                event(points[-1],QEvent.MouseButtonRelease,Qt.LeftButton,Qt.NoButton)
            except RuntimeError:pass
            self.busy=False
        self.busy=True
        event(start,QEvent.MouseMove,Qt.NoButton,Qt.NoButton)
        event(start,QEvent.MouseButtonPress,Qt.LeftButton,Qt.LeftButton)
        QTimer.singleShot(22,lambda:advance(1))
        return True

    def nativeEvent(self,eventType,message):
        msg=W.MSG.from_address(int(message))
        # WA_ACTIVE / WA_CLICKACTIVE (taskbar or Alt+Tab) and SC_RESTORE.
        # Defer geometry changes until Qt has handled the native transition.
        if ((msg.message==0x0006 and (msg.wParam & 0xffff) in (1,2))
                or (msg.message==0x0112 and (msg.wParam & 0xfff0)==0xf120)):
            if getattr(self,'home',None) is not None and not self._placing and not self.closing:
                self._recall.start(0)
        if msg.message==PLACE:
            return True,self.place(bool(msg.wParam))
        if msg.message in (TAP,SCROLL_DOWN,SCROLL_UP):
            w,h=msg.wParam&65535,(msg.wParam>>16)&65535
            r=W.RECT()
            C.windll.user32.GetClientRect(W.HWND(msg.hWnd),C.byref(r))
            if (w,h)!=(r.right,r.bottom):return True,0
            x,y=msg.lParam&65535,(msg.lParam>>16)&65535
            if msg.message==TAP:sent=self.tap(x,y)
            else:sent=self.scroll_rooms(x,y,1 if msg.message==SCROLL_DOWN else -1)
            return True,ACK if sent else 0
        return super().nativeEvent(eventType,message)


def _acquire(name):
    # Hold the kernel handle for the host's entire lifetime, including
    # WebEngine shutdown. Never share persistent storage between two hosts.
    k=C.WinDLL('kernel32',use_last_error=True)
    k.CreateMutexW.restype=W.HANDLE
    handle=k.CreateMutexW(None,False,name)
    err=C.get_last_error()
    if not handle:raise C.WinError(err)
    if err==183:
        k.CloseHandle(W.HANDLE(handle))
        return None
    return handle


def _show_table(table,screen,resume):
    """Start a resumed table without activating the user's desktop window."""
    if resume:
        table.setAttribute(Qt.WA_ShowWithoutActivating,True)
    table.winId();table.windowHandle().setScreen(screen)
    available=screen.availableGeometry()
    if not resume:
        table.setGeometry(available.adjusted(48,60,-48,-40))
        table.showMaximized()
        return
    # A native maximize can activate the window. Use a normal, nearly
    # full-screen client instead and park it before the first visible show.
    rect=available.adjusted(12,36,-12,-12)
    if resume=='background':
        table.home=(rect,True)
        rect=rect.translated(screen.geometry().left()-rect.right()-128,0)
    table.setGeometry(rect)
    table.show()
    if resume=='background':
        # Reapply parking in physical pixels after Qt has settled the DPI.
        table.place(True)


def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--lang',choices=('zh','en'),default='zh')
    parser.add_argument('--resume',choices=('visible','background'))
    parser.add_argument('--launch-id',help=argparse.SUPPRESS)
    args=parser.parse_args()
    handle=_acquire(MUTEX)
    if not handle:return DUPLICATE
    try:C.windll.user32.SetProcessDpiAwarenessContext(C.c_void_p(-4))
    except Exception:pass
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling,True)
    app=QApplication([sys.argv[0]])
    # The official client keeps its own sign-in state under the Windows user.
    profile=QWebEngineProfile('RiichiDesk_Table',app)
    folder=Path(os.environ['LOCALAPPDATA'])/'RiichiDesk'/'WebProfile'
    profile.setPersistentStoragePath(str(folder))
    profile.setCachePath(str(folder/'Cache'))
    table=Table(profile,args.lang)
    table.closed.connect(app.quit)
    screen=min(app.screens(),key=lambda s:s.geometry().left())
    _show_table(table,screen,args.resume)
    table.load(QUrl(URL))
    from PyQt5 import sip
    try:return app.exec_()
    finally:
        sip.delete(table)
        sip.delete(profile)

if __name__=='__main__':
    sys.exit(main())
