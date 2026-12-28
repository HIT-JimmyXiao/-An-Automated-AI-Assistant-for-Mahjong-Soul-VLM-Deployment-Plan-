"""Physical free bytes for CUDA device 0 on Windows, via NVIDIA's system NVML.

WDDM can expose a larger process budget through cuMemGetInfo. Consumers should
use the smaller available budget. This module never allocates GPU memory or
creates a CUDA context.
"""
import atexit
import ctypes as C
import os
from threading import Lock
from time import monotonic


class _Memory(C.Structure):
    # nvmlMemory_t (original ABI). The v2 struct has a different layout.
    _fields_ = [('total', C.c_uint64), ('free', C.c_uint64), ('used', C.c_uint64)]


def _system_dll(name):
    # LOAD_LIBRARY_SEARCH_SYSTEM32 keeps the working directory out of DLL search.
    return C.WinDLL(name, winmode=0x800)


def _call(fn, types, *args):
    fn.argtypes = types
    fn.restype = C.c_int
    status = fn(*args)
    if status:
        raise OSError(status, fn.__name__)


class _Monitor:
    def __init__(self):
        lib = self.lib = _system_dll('nvml.dll')
        self.device = C.c_void_p()
        self.info = _Memory()
        self.get = lib.nvmlDeviceGetMemoryInfo
        self.get.argtypes = [C.c_void_p, C.POINTER(_Memory)]
        self.get.restype = C.c_int
        _call(lib.nvmlInit_v2, [])
        try:
            count = C.c_uint()
            _call(lib.nvmlDeviceGetCount_v2, [C.POINTER(C.c_uint)], C.byref(count))
            if not count.value:
                raise OSError('No physical GPU')
            ptr = C.POINTER(C.c_void_p)
            if count.value == 1:
                _call(lib.nvmlDeviceGetHandleByIndex_v2, [C.c_uint, ptr], 0, C.byref(self.device))
            else:
                # CUDA and NVML ordinal order can differ. Resolve ordinal 0 by
                # PCI ID on systems where the caller already initialized CUDA.
                cuda = _system_dll('nvcuda.dll')
                bus = C.create_string_buffer(32)
                _call(cuda.cuDeviceGetPCIBusId, [C.c_char_p, C.c_int, C.c_int], bus, len(bus), 0)
                _call(lib.nvmlDeviceGetHandleByPciBusId_v2, [C.c_char_p, ptr], bus.value, C.byref(self.device))
            if not self.device.value:
                raise OSError('No NVML device handle')
        except Exception:
            self.close()
            raise

    def read(self):
        if self.get(self.device, C.byref(self.info)):
            raise OSError('NVML memory query failed')
        if not self.info.total or self.info.free > self.info.total:
            raise OSError('Invalid NVML memory counters')
        return self.info.free

    def close(self):
        try:
            _call(self.lib.nvmlShutdown, [])
        except (OSError, AttributeError):
            pass


_lock = Lock()
_monitor = None
_retry_at = 0.


@atexit.register
def _shutdown():
    global _monitor
    with _lock:
        if _monitor is not None:
            _monitor.close()
            _monitor = None


def free_vram():
    """Return a fresh device-wide free-byte count, or None if unavailable."""
    global _monitor, _retry_at
    if os.name != 'nt':
        return None
    with _lock:
        if _monitor is None and monotonic() < _retry_at:
            return None
        try:
            if _monitor is None:
                _monitor = _Monitor()
            return _monitor.read()
        except (OSError, AttributeError, C.ArgumentError):
            if _monitor is not None:
                _monitor.close()
                _monitor = None
            # Missing libraries and driver resets must not stall every frame.
            _retry_at = monotonic() + 10.
            return None
