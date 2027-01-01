"""Messaging protocol for the desk's own Qt window. No game process input."""
import ctypes as C
from ctypes import wintypes as W
import os
from pathlib import Path
import sys, subprocess, threading
from time import monotonic,sleep
import psutil
from i18n import is_en

TITLE='雀魂独立牌桌  ·  RiichiDesk'
TITLE_EN='Dedicated table  ·  RiichiDesk'
TAP=0x8000+0x425
ACK=0x4285
PLACE=TAP+1
SCROLL_DOWN=TAP+2
SCROLL_UP=TAP+3
CLOSING=ACK+1
MUTEX=r'Local\RiichiDesk_Left_Table_v1'
DUPLICATE=73
HOST=Path(__file__).with_name('table_window.py').resolve()
_opening=threading.Lock()


def _identity(hwnd):
    """A title alone never authorizes capturing or controlling a window."""
    u=C.windll.user32
    pid=W.DWORD()
    u.GetWindowThreadProcessId(W.HWND(hwnd),C.byref(pid))
    if not pid.value:return None
    try:
        proc=psutil.Process(pid.value)
        if proc.name().lower() not in ('pythonw.exe','python.exe'):return None
        if not any(Path(v).resolve()==HOST for v in proc.cmdline()[1:] if v.endswith('table_window.py')):
            return None
        return hwnd,pid.value,proc.create_time()
    except (OSError,psutil.Error):return None


def table_id():
    # An unrelated window with the same title can be in front of our host.
    # Look past it without querying or sending input to its UI.
    find=C.windll.user32.FindWindowExW
    find.restype=W.HWND
    seen=set()
    for title in ((TITLE_EN,TITLE) if is_en() else (TITLE,TITLE_EN)):
        hwnd=None
        while True:
            hwnd=find(None,W.HWND(hwnd),None,title)
            if not hwnd:break
            if hwnd in seen:return None
            seen.add(hwnd)
            ident=_identity(hwnd)
            if ident:return ident
    return None


def host_alive(target):
    """Only used to defer shutdown. Dispatch still needs a current table_id."""
    if not target:return False
    hwnd,pid,created=target
    owner=W.DWORD()
    C.windll.user32.GetWindowThreadProcessId(W.HWND(hwnd),C.byref(owner))
    if owner.value!=pid:return False
    try:return psutil.Process(pid).create_time()==created
    except psutil.NoSuchProcess:return False
    except (OSError,psutil.Error):return True


def _launch(*,resume=False,background=False):
    exe=Path(sys.executable).with_name('pythonw.exe')
    args=[str(exe),'-B','-s',str(HOST),'--lang','en' if is_en() else 'zh']
    options={}
    if resume:
        from uuid import uuid4
        args+=['--resume','background' if background else 'visible','--launch-id',uuid4().hex]
        startup=subprocess.STARTUPINFO()
        startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow=4  # SW_SHOWNOACTIVATE on the first native show.
        options['startupinfo']=startup
    return subprocess.Popen(args,cwd=HOST.parent,env=dict(os.environ),
                            creationflags=subprocess.CREATE_NO_WINDOW,**options)


def _host_exists():
    # The window can be absent while WebEngine starts or finishes closing.
    k=C.windll.kernel32
    k.OpenMutexW.restype=W.HANDLE
    handle=k.OpenMutexW(0x100000,False,MUTEX)  # SYNCHRONIZE
    if not handle:return False
    k.CloseHandle(W.HANDLE(handle))
    return True


def _reachable(h):
    """Require a visible title area on a real monitor, including staggered screens."""
    u=C.windll.user32
    r=W.RECT()
    if not u.IsWindowVisible(h) or u.IsIconic(h) or not u.GetWindowRect(h,C.byref(r)):
        return False
    if r.right-r.left<100 or r.bottom-r.top<60:return False
    # A tiny sliver of border on a neighbouring monitor is not a usable
    # window. Require the middle of the title bar to be on a real screen.
    x=(r.left+r.right)//2
    title=W.RECT(x-2,r.top+10,x+2,r.top+32)
    u.MonitorFromRect.restype=W.HANDLE
    return bool(u.MonitorFromRect(C.byref(title),0))


def _move_into_view(h):
    """Recover a misplaced window using physical coordinates, even on staggered displays."""
    class Info(C.Structure):
        _fields_=[('size',W.DWORD),('screen',W.RECT),('work',W.RECT),('flags',W.DWORD)]
    u=C.windll.user32
    areas=[]
    @C.WINFUNCTYPE(W.BOOL,W.HANDLE,W.HDC,C.POINTER(W.RECT),W.LPARAM)
    def collect(m,dc,bounds,data):
        info=Info()
        info.size=C.sizeof(info)
        if u.GetMonitorInfoW(m,C.byref(info)):
            r=info.work
            if r.right>r.left and r.bottom>r.top:
                areas.append((r.left,r.top,r.right-r.left,r.bottom-r.top))
        return True
    if not u.EnumDisplayMonitors(None,None,collect,0) or not areas:return False
    x,y,w,height=min(areas)
    # Restore without focus and avoid blocking on a second GUI thread.
    if u.IsIconic(h) or u.IsZoomed(h) or not u.IsWindowVisible(h):
        u.ShowWindowAsync(h,4)
    return bool(u.SetWindowPos(h,None,x+8,y+8,w-16,height-16,0x4054))


def _place(ident,background):
    h=W.HWND(ident[0])
    result=_message(h,PLACE,int(background),0,120)
    if result!=0:return result  # None on timeout. Never fall through on a hung host.
    # A table opened before the upgrade does not handle PLACE. Preserve it
    # until it is closed, without blocking the desk's GUI on another thread.
    if table_id()!=ident:return CLOSING
    u=C.windll.user32
    if u.IsIconic(h) or not u.IsWindowVisible(h):
        if not u.ShowWindowAsync(h,4):return None
        if not background:return ACK
        # Queue the move after restoring. A minimized window's rectangle
        # can be a tiny placeholder at (-32000,-32000).
        x=u.GetSystemMetrics(76)-max(4096,u.GetSystemMetrics(78))-96
        return ACK if u.SetWindowPos(h,None,x,24,0,0,0x4015) else None
    if not background and _reachable(h):return ACK
    r=W.RECT()
    if not u.GetWindowRect(h,C.byref(r)):return None
    if not background:return ACK if _move_into_view(h) else None
    x=u.GetSystemMetrics(76)-(r.right-r.left)-48
    if not u.SetWindowPos(h,None,x,r.top,0,0,0x4015):return None
    return ACK


def _launched_here(child,ident):
    """Bind only our still-running child or its verified Windows venv interpreter."""
    if child.poll() is not None:return False
    _,pid,created=ident
    if pid==child.pid:return True
    # A Windows venv redirector may stay alive as the Python host's parent.
    # Require the exact command, including this launch's unique argument.
    if sys.prefix==sys.base_prefix:return False
    try:
        host=psutil.Process(pid)
        return (host.ppid()==child.pid and host.create_time()==created
                and host.cmdline()[1:]==child.args[1:] and child.poll() is None)
    except (OSError,psutil.Error):
        return False


def _resume_ready(ident,background):
    """A hidden or minimized HWND is not a rendering background table."""
    u=C.windll.user32
    h=W.HWND(ident[0])
    r=W.RECT()
    if not u.IsWindowVisible(h) or u.IsIconic(h) or not u.GetClientRect(h,C.byref(r)):
        return False
    if r.right<930 or r.bottom<500:return False
    if not background:return _reachable(h)
    return (u.GetWindowRect(h,C.byref(r)) and r.right>r.left and r.bottom>r.top
            and r.right<=u.GetSystemMetrics(76))  # SM_XVIRTUALSCREEN


def _resume_table(deadline,background):
    # Never adopt, move, restore or close a table that won a startup race.
    conflict='牌桌已更换 · 自动已停止，请重新启用'
    if table_id() or _host_exists():raise RuntimeError(conflict)
    if monotonic()>=deadline:raise RuntimeError('牌桌未就绪，请重试')
    child=_launch(resume=True,background=background)
    while monotonic()<deadline:
        code=child.poll()
        if code==DUPLICATE:raise RuntimeError(conflict)
        if code is not None:raise RuntimeError(f'独立牌桌启动失败，退出码 {code}')
        ident=table_id()
        if ident:
            if not _launched_here(child,ident):raise RuntimeError(conflict)
            if _resume_ready(ident,background):
                if table_id()!=ident or child.poll() is not None:raise RuntimeError(conflict)
                return ident
        sleep(.12)
    raise RuntimeError('牌桌未就绪，请重试')


def open_table(timeout=8.,*,resume=False,background=False):
    """Manual open returns True. Unattended restart returns the new host identity."""
    if not _opening.acquire(False):raise RuntimeError('正在打开独立牌桌，请稍候')
    try:
        deadline=monotonic()+timeout
        if resume:return _resume_table(deadline,background)
        child=None
        launches=0
        missed=None
        while monotonic()<deadline:
            ident=table_id()
            if ident:
                h=W.HWND(ident[0])
                if _place(ident,False)==ACK:
                    if _reachable(h):
                        if table_id()!=ident:continue
                        u=C.windll.user32
                        # An explicit open should also uncover an obscured table.
                        if not u.SetForegroundWindow(h) and table_id()==ident:
                            u.SetWindowPos(h,None,0,0,0,0,0x4053)  # HWND_TOP, no activation
                        return True
                    # Older Qt hosts can acknowledge placement without moving
                    # the native window. Allow one event turn before repairing.
                    if missed==ident and table_id()==ident:
                        _move_into_view(h)
                    missed=ident
                else:missed=None
            else:
                missed=None
                if child is not None:
                    code=child.poll()
                    if code is not None:
                        if code not in (0,DUPLICATE):
                            raise RuntimeError(f'独立牌桌启动失败，退出码 {code}')
                        child=None
                if child is None and launches<2 and not _host_exists():
                    child=_launch()
                    launches+=1
            sleep(.12)
        raise RuntimeError('独立牌桌未能显示，可能仍在启动或关闭，请稍后重试')
    except OSError as exc:
        raise RuntimeError(f'无法打开独立牌桌：{exc}') from exc
    finally:
        _opening.release()


def parked():
    ident=table_id()
    if not ident:return False
    h=W.HWND(ident[0])
    return not _reachable(h)


def recall_active(target=None):
    """Also handle taskbar activation of a host started before this upgrade."""
    u=C.windll.user32
    u.GetForegroundWindow.restype=W.HWND
    hwnd=u.GetForegroundWindow()
    if not hwnd or (target and hwnd!=target[0]):return False
    ident=table_id()
    if not ident or hwnd!=ident[0] or (target and target!=ident):return False
    h=W.HWND(hwnd)
    if u.IsIconic(h) or _reachable(h):return False
    return park(False,expected=ident) and _reachable(h)


def keep_rendering(target):
    """Only a running automatic session may convert minimize into background."""
    ident=table_id()
    if not ident or (target is not None and target!=ident):return False
    if not C.windll.user32.IsIconic(W.HWND(ident[0])):return False
    return park(True,expected=ident)


def park(flag=True,expected=None):
    """Keep the renderer active outside the virtual desktop, without focus."""
    ident=table_id()
    if not ident or (expected is not None and expected!=ident):return False
    return _place(ident,flag)==ACK


def _message(hwnd,message,wp,lp,timeout):
    send=C.windll.user32.SendMessageTimeoutW
    send.argtypes=[W.HWND,W.UINT,W.WPARAM,W.LPARAM,W.UINT,W.UINT,C.POINTER(C.c_size_t)]
    res=C.c_size_t()
    ok=send(hwnd,message,wp,lp,2,timeout,C.byref(res))
    return res.value if ok else None


def send_local(hwnd,point,size):
    x,y=map(int,point);w,h=map(int,size)
    if not 0<x<w<=65535 or not 0<y<h<=65535:return False
    return _message(hwnd,TAP,(h<<16)|w,(y<<16)|x,400)==ACK


def send_scroll(hwnd,point,size,direction):
    """Drag in the ranked list only. Old hosts ignore these message IDs."""
    x,y=map(int,point);w,h=map(int,size)
    if direction not in (-1,1) or not 0<x<w<=65535 or not 0<y<h<=65535:return False
    message=SCROLL_DOWN if direction==1 else SCROLL_UP
    return _message(hwnd,message,(h<<16)|w,(y<<16)|x,400)==ACK
