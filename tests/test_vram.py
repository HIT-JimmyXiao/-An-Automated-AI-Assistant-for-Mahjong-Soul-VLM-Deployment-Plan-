"""Offline NVML contract tests. The optional live check only reads a counter."""
import ctypes as C
import os
import unittest
from unittest.mock import Mock, patch

import vram


def _fn(name, callback):
    func = Mock(side_effect=callback)
    func.__name__ = name
    return func


def _fake_library(count=1):
    lib = Mock()
    lib.nvmlInit_v2 = _fn('init', lambda: 0)
    lib.nvmlShutdown = _fn('close', lambda: 0)

    def devices(dest):
        dest._obj.value = count
        return 0

    def handle(index, dest):
        dest._obj.value = 100
        return 0

    def read(device, dest):
        dest._obj.total = 8 << 30
        dest._obj.free = 5 << 30
        dest._obj.used = 3 << 30
        return 0

    lib.nvmlDeviceGetCount_v2 = _fn('count', devices)
    lib.nvmlDeviceGetHandleByIndex_v2 = _fn('index', handle)
    lib.nvmlDeviceGetHandleByPciBusId_v2 = _fn('pci', handle)
    lib.nvmlDeviceGetMemoryInfo = _fn('read', read)
    return lib


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.lib = _fake_library()
        self.load = Mock(return_value=self.lib)
        for name, value in (('_monitor', None), ('_retry_at', 0.), ('_system_dll', self.load),
                            ('os', Mock(name='FakeOS'))):
            context = patch.object(vram, name, value)
            context.start()
            self.addCleanup(context.stop)
        vram.os.name = 'nt'
        self.addCleanup(vram._shutdown)

    def test_memory_layout_and_reuse(self):
        self.assertEqual(C.sizeof(vram._Memory), 24)
        self.assertEqual(vram.free_vram(), 5 << 30)
        self.assertIsInstance(vram.free_vram(), int)
        self.assertEqual(self.lib.nvmlDeviceGetMemoryInfo.call_count, 2)
        self.lib.nvmlInit_v2.assert_called_once()
        self.lib.nvmlDeviceGetHandleByIndex_v2.assert_called_once()
        self.load.assert_called_once_with('nvml.dll')
        vram._shutdown()
        vram._shutdown()
        self.lib.nvmlShutdown.assert_called_once()

    def test_zero_is_valid(self):
        def zero(device, dest):
            dest._obj.total = 16 << 30
            dest._obj.free = 0
            return 0
        self.lib.nvmlDeviceGetMemoryInfo.side_effect = zero
        self.assertEqual(vram.free_vram(), 0)

    def test_invalid_count_or_stale_handle(self):
        self.assertEqual(vram.free_vram(), 5 << 30)
        self.lib.nvmlDeviceGetMemoryInfo.side_effect = lambda *args: 15
        self.assertIsNone(vram.free_vram())
        self.assertIsNone(vram.free_vram())
        self.lib.nvmlShutdown.assert_called_once()
        self.assertEqual(self.lib.nvmlDeviceGetMemoryInfo.call_count, 2)
        vram._retry_at = 0.
        self.load.return_value = _fake_library(count=0)
        self.assertIsNone(vram.free_vram())
        self.load.return_value.nvmlShutdown.assert_called_once()

    def test_impossible_free_bytes(self):
        def invalid(device, dest):
            dest._obj.total = 32
            dest._obj.free = 64
            return 0
        self.lib.nvmlDeviceGetMemoryInfo.side_effect = invalid
        self.assertIsNone(vram.free_vram())

    def test_missing_dll_and_non_windows(self):
        vram.os.name = 'posix'
        self.assertIsNone(vram.free_vram())
        self.load.assert_not_called()
        vram.os.name = 'nt'
        self.load.side_effect = OSError('unavailable')
        self.assertIsNone(vram.free_vram())
        self.assertIsNone(vram.free_vram())
        self.load.assert_called_once()

    def test_cuda_ordinal_can_differ_from_nvml(self):
        lib = _fake_library(count=2)
        cuda = Mock()

        def pci(dest, size, ordinal):
            self.assertEqual(ordinal, 0)
            dest.value = b'0000:62:00.0'
            return 0
        cuda.cuDeviceGetPCIBusId = _fn('bus', pci)
        self.load.side_effect = [lib, cuda]
        self.assertEqual(vram.free_vram(), 5 << 30)
        lib.nvmlDeviceGetHandleByIndex_v2.assert_not_called()
        self.assertEqual(lib.nvmlDeviceGetHandleByPciBusId_v2.call_args.args[0], b'0000:62:00.0')


@unittest.skipUnless(os.name == 'nt' and os.environ.get('CHECK_NVML'), 'Optional live NVML read')
class SystemTest(unittest.TestCase):
    def test_read(self):
        n = vram.free_vram()
        self.assertIsInstance(n, int)
        self.assertGreaterEqual(n, 0)
        print('Physical free: %.2f MiB' % (n / 2**20))


if __name__ == '__main__':
    unittest.main(verbosity=2)
