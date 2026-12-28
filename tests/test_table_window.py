"""Exercise the Qt host with an offscreen, entirely local HTML button."""
import sys,time
from table_window import Table,QApplication,QWebEngineProfile,QTimer,Qt,C,W
from table_link import send_local
from PyQt5 import sip


def verify():
    QApplication.setAttribute(Qt.AA_DisableHighDpiScaling,True)
    app=QApplication([sys.argv[0]])
    class Fixture(Table):
        def setWindowTitle(self,_):
            super().setWindowTitle('RiichiDesk isolated input fixture')
        def accepts(self):return True
    profile=QWebEngineProfile(app)
    t=Fixture(profile)
    t.setAttribute(Qt.WA_DontShowOnScreen,True)
    t.setAttribute(Qt.WA_ShowWithoutActivating,True)
    t.move(-4100,-3900)
    t.resize(1000,650);t.show()
    t.setHtml('<title>idle</title><button style="position:absolute;left:100px;top:50px;width:160px;height:90px" onclick="document.title=\'accepted\'">local</button>')
    def pump(seconds):
        limit=time.monotonic()+seconds
        while time.monotonic()<limit:
            app.processEvents()
            time.sleep(.01)
    try:
        for _ in range(100):
            pump(.1)
            if t.title()=='idle':break
        pump(.25)
        handle=int(t.winId())
        assert t.windowTitle()=='RiichiDesk isolated input fixture'
        r=W.RECT()
        C.windll.user32.GetClientRect(W.HWND(handle),C.byref(r))
        size=(r.right,r.bottom)
        print('Initial:',t.title(),handle,size,t.focusProxy(),flush=True)
        assert not send_local(handle,(145,92),(size[0]-3,size[1]))
        assert send_local(handle,(145,92),size)
        for _ in range(40):
            pump(.05)
            if t.title()=='accepted' and not t.busy:break
        print('Result:',t.title(),flush=True)
        assert t.title()=='accepted'
    finally:
        t.close();sip.delete(t);sip.delete(profile)


if __name__=='__main__':verify()
