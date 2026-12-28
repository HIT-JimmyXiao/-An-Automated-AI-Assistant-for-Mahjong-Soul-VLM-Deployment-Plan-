"""Acquire a specific Windows client surface, independent of desktop z-order."""
import ctypes as C
from ctypes import wintypes as W
import numpy as np
import cv2

P=C.c_void_p
I=C.c_int
gdi=C.windll.gdi32
user=C.windll.user32


def _fn(lib,name,rtype,*args):
    f=getattr(lib,name)
    f.restype=rtype
    f.argtypes=list(args)
    return f


getdc=_fn(user,'GetDC',P,P)
release=_fn(user,'ReleaseDC',I,P,P)
newdc=_fn(gdi,'CreateCompatibleDC',P,P)
freedc=_fn(gdi,'DeleteDC',I,P)
dib=_fn(gdi,'CreateDIBSection',P,P,P,W.UINT,P,P,W.DWORD)
select=_fn(gdi,'SelectObject',P,P,P)
freeobj=_fn(gdi,'DeleteObject',I,P)
render=_fn(user,'PrintWindow',I,P,P,W.UINT)


def surface(hwnd,width,height):
    # PrintWindow is synchronous. Skip an unresponsive renderer instead of
    # entering a blocking capture while the host is busy shutting down.
    if width<=0 or height<=0:raise OSError('等待牌桌恢复')
    from table_link import _message
    if _message(hwnd,0,0,0,180) is None:raise OSError('独立牌桌暂未响应，等待恢复')
    source=getdc(hwnd)
    if not source:raise OSError('无窗口绘图表面')
    target=newdc(source)
    if not target:
        release(hwnd,source)
        raise OSError('无法创建窗口缓冲区')
    header=(C.c_int32*10)(40,width,-height,1|(32<<16))
    bits=P()
    obj=dib(source,C.byref(header),0,C.byref(bits),None,0)
    previous=None
    try:
        if not obj or not bits:raise OSError('无法分配画面')
        previous=select(target,obj)
        if not render(hwnd,target,3):raise OSError('独立窗口没有返回画面')
        gdi.GdiFlush()
        a=np.ctypeslib.as_array((C.c_ubyte*(4*width*height)).from_address(bits.value)).reshape(height,width,4)
        return cv2.cvtColor(a,cv2.COLOR_BGRA2BGR)
    finally:
        if previous:select(target,previous)
        if obj:freeobj(obj)
        freedc(target)
        release(hwnd,source)
