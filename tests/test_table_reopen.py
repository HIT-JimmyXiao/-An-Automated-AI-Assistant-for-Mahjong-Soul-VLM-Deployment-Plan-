"""Lifecycle tests with mocked desktop calls and a private, invisible Qt host."""
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

import background
import table_link as link


class LookupTests(unittest.TestCase):
    def test_same_title_does_not_mask_the_real_host(self):
        u=Mock()
        u.FindWindowExW.side_effect=[101,102]
        with patch.object(link.C.windll,'user32',u),patch.object(link,'_identity',side_effect=[None,(102,55,1.)]):
            self.assertEqual(link.table_id(),(102,55,1.))
            self.assertEqual(u.FindWindowExW.call_args.args[1].value,101)
            u.SendMessageTimeoutW.assert_not_called()

    def test_changing_window_order_cannot_loop_or_accept_foreign_window(self):
        u=Mock()
        u.FindWindowExW.side_effect=[101,102,101]
        with patch.object(link.C.windll,'user32',u),patch.object(link,'_identity',return_value=None):
            self.assertIsNone(link.table_id())
            self.assertEqual(u.FindWindowExW.call_count,3)


class ReopenTests(unittest.TestCase):
    def setUp(self):
        self.ident = (101, 55, 1.)
        self.now = 0.
        self.user = Mock()
        for key, value in [('table_id', Mock(return_value=self.ident)),
                           ('_launch', Mock()), ('_host_exists', Mock(return_value=False)),
                           ('_message', Mock(return_value=link.ACK)),
                           ('monotonic', lambda: self.now), ('sleep', self.advance)]:
            p = patch.object(link, key, value)
            setattr(self, key, p.start())
            self.addCleanup(p.stop)
        p = patch.object(link.C.windll, 'user32', self.user)
        p.start()
        self.addCleanup(p.stop)
        self.user.IsIconic.return_value = False
        self.user.IsWindowVisible.return_value = True
        self.user.MonitorFromRect.return_value = 1
        def rect(h, ref):
            r = ref._obj
            r.left, r.top, r.right, r.bottom = -1710, 220, -30, 1130
            return True
        self.user.GetWindowRect.side_effect = rect

    def advance(self, seconds):
        self.now += seconds

    def test_unresponsive_or_minimized_host_does_not_enter_printwindow(self):
        self._message.return_value=None
        with patch.object(background,'getdc') as dc, patch.object(background,'render') as capture:
            with self.assertRaisesRegex(OSError,'等待牌桌恢复'):background.surface(101,0,0)
            self._message.assert_not_called()
            with self.assertRaisesRegex(OSError,'未响应'):background.surface(101,2560,1369)
            self._message.assert_called_once_with(101,0,0,0,180)
            dc.assert_not_called()
            capture.assert_not_called()

    def test_restore_waits_for_visibility_monitor_and_non_minimized_state(self):
        self.user.IsWindowVisible.side_effect = [False, True, True, True]
        self.user.IsIconic.side_effect = [True, False, False]
        self.user.MonitorFromRect.side_effect = [0, 1]
        self.assertTrue(link.open_table())
        self.assertEqual(self._message.call_count, 4)
        self.assertEqual(self._message.call_args.args[1:], (link.PLACE, 0, 0, 120))
        self.user.SetForegroundWindow.assert_called_once()
        self._launch.assert_not_called()

    def test_wait_for_closing_host_and_reopen(self):
        new = (111, 56, 2.)
        self.table_id.side_effect = [self.ident, None, None, None, new, new]
        self._message.side_effect = [link.CLOSING, link.ACK]
        self._host_exists.side_effect = [True, True, False]
        self.assertTrue(link.open_table())
        self._launch.assert_called_once()
        self.assertEqual(self.user.SetForegroundWindow.call_args.args[0].value, 111)

    def test_minimized_always_offers_restore(self):
        self.user.IsIconic.return_value=True
        self.assertTrue(link.parked())
        self.assertFalse(link.recall_active(self.ident))
        self._message.assert_not_called()

    def test_selected_legacy_table_comes_back_without_stealing_focus(self):
        self.user.MonitorFromRect.side_effect=[0,1]
        self.user.GetForegroundWindow.return_value=77
        self.assertFalse(link.recall_active(self.ident))
        self.user.GetForegroundWindow.return_value=self.ident[0]
        self.assertFalse(link.recall_active((101,55,2.)))
        self._message.assert_not_called()
        self.assertTrue(link.recall_active(self.ident))
        self.assertEqual(self._message.call_args.args[1:3],(link.PLACE,0))
        self.user.SetForegroundWindow.assert_not_called()
        self._launch.assert_not_called()

    def test_ack_without_movement_needs_native_repair_and_new_read(self):
        self.user.MonitorFromRect.side_effect=[0,0,1]
        with patch.object(link,'_move_into_view',return_value=True) as move:
            self.assertTrue(link.open_table())
        move.assert_called_once()
        self.assertEqual(move.call_args.args[0].value,self.ident[0])
        self.assertEqual(self._message.call_count,3)
        self._launch.assert_not_called()

    def test_repair_never_moves_a_replacement_window(self):
        self.user.MonitorFromRect.return_value=0
        self.table_id.side_effect=[self.ident,self.ident,(101,77,2.)]
        with patch.object(link,'_move_into_view') as move:
            with self.assertRaises(RuntimeError):link.open_table(timeout=.2)
        move.assert_not_called()
        self.user.SetWindowPos.assert_not_called()

    def test_manual_show_can_raise_table_when_focus_is_denied(self):
        self.user.SetForegroundWindow.return_value=0
        self.assertTrue(link.open_table())
        args=self.user.SetWindowPos.call_args.args
        self.assertEqual((args[0].value,args[1]),(self.ident[0],None))
        self.assertTrue(args[-1]&0x10)  # SWP_NOACTIVATE
        self._launch.assert_not_called()

    def test_duplicate_launch_retries_only_after_old_host_exits(self):
        self.table_id.side_effect = [None, None, None, self.ident, self.ident]
        self._launch.return_value.poll.return_value = link.DUPLICATE
        self._host_exists.side_effect = [False, True, False]
        self.assertTrue(link.open_table())
        self.assertEqual(self._launch.call_count, 2)

    def test_hung_host_and_startup_errors_are_bounded(self):
        self._message.return_value = None
        with self.assertRaisesRegex(RuntimeError, '未能显示'):
            link.open_table(timeout=.5)
        self.assertLess(self.now, .63)
        self._launch.assert_not_called()
        self.user.SetForegroundWindow.assert_not_called()
        self.table_id.return_value = None
        self._launch.return_value.poll.return_value = 9
        with self.assertRaisesRegex(RuntimeError, '退出码 9'):
            link.open_table()
        self._launch.side_effect = FileNotFoundError('pythonw')
        with self.assertRaisesRegex(RuntimeError, '无法打开'):
            link.open_table()

    def test_no_parallel_launch_and_no_unbounded_respawn(self):
        self.table_id.return_value = None
        with link._opening, self.assertRaisesRegex(RuntimeError, '正在打开'):
            link.open_table()
        self._launch.assert_not_called()
        self._launch.return_value.poll.return_value = link.DUPLICATE
        with self.assertRaisesRegex(RuntimeError, '未能显示'):
            link.open_table(timeout=1.)
        self.assertEqual(self._launch.call_count, 2)

    def test_background_is_identity_bound_and_never_calls_foreground(self):
        self.assertFalse(link.park(expected=(101, 55, 5.)))
        self._message.assert_not_called()
        self.user.IsIconic.return_value = True
        self.assertTrue(link.keep_rendering(self.ident))
        self.assertEqual(self._message.call_args.args[1:], (link.PLACE, 1, 0, 120))
        self.user.IsIconic.return_value = False
        self.user.MonitorFromRect.return_value = 0
        self.assertTrue(link.parked())
        self.assertTrue(link.park(False))
        self.user.SetForegroundWindow.assert_not_called()

    def test_legacy_hidden_host_uses_async_restore(self):
        self._message.return_value = 0
        self.user.IsWindowVisible.side_effect = [False, True]
        self.assertTrue(link.open_table())
        self.user.ShowWindowAsync.assert_called_once()
        self._launch.assert_not_called()

    def test_legacy_minimize_queues_move_without_placeholder_coordinates(self):
        self._message.return_value = 0
        self.user.IsIconic.return_value = True
        self.user.GetSystemMetrics.side_effect = {76: -2560, 78: 5120}.__getitem__
        self.assertTrue(link.keep_rendering(self.ident))
        self.user.ShowWindowAsync.assert_called_once()
        self.user.GetWindowRect.assert_not_called()
        self.assertLess(self.user.SetWindowPos.call_args.args[2], -7680)
        self.user.SetForegroundWindow.assert_not_called()

    def test_hidden_native_window_with_visible_qt_flag(self):
        from table_window import Table
        qt = Mock()
        qt.winId.return_value = self.ident[0]
        qt.testAttribute.return_value = False
        qt.isVisible.return_value = True
        self.user.IsWindowVisible.return_value = False
        Table._ensure_native_visible(qt)
        self.user.ShowWindow.assert_called_once()
        h, action = self.user.ShowWindow.call_args.args
        self.assertEqual((h.value, action), (self.ident[0], 8))
        self.user.IsWindowVisible.return_value = True
        Table._ensure_native_visible(qt)
        self.user.ShowWindow.assert_called_once()


class QtLifecycleTests(unittest.TestCase):
    def test_private_host_close_and_reopen(self):
        # No OS lookup by production title, no real storage or webpage.
        name = 'Local\\RiichiDesk_Test_' + uuid4().hex
        for _ in range(2):
            run = subprocess.run([sys.executable, '-B', '-s', str(Path(__file__).resolve()),
                                  '--fixture', name], capture_output=True, timeout=15,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(run.returncode, 0, run.stderr[-600:])
            self.assertIn(b'fixture closed', run.stdout)


def fixture(name):
    from PyQt5 import sip
    from table_window import Table, Qt, QApplication, QTimer, QWebEngineProfile, _acquire
    assert name.startswith('Local\\RiichiDesk_Test_')
    with patch.object(link, 'MUTEX', name):
        assert not link._host_exists()
        handle = _acquire(name)
        assert handle and _acquire(name) is None and link._host_exists()
    app = QApplication([sys.argv[0]])
    class LocalTable(Table):
        def setWindowTitle(self, _):
            super().setWindowTitle(name)

    profile = QWebEngineProfile(app)
    assert profile.isOffTheRecord()
    t = LocalTable(profile)
    t.setAttribute(Qt.WA_DontShowOnScreen, True)
    t.setAttribute(Qt.WA_ShowWithoutActivating, True)
    t.setWindowFlag(Qt.WindowDoesNotAcceptFocus)
    t.move(-6000, -6000)
    t.resize(1200, 700)
    t.closed.connect(app.quit)
    t.show()
    t.setHtml("""<meta http-equiv="Content-Security-Policy" content="default-src 'none'"><title>local</title>""")
    hwnd = int(t.winId())
    def place(background):
        assert t.testAttribute(Qt.WA_DontShowOnScreen)
        return link._message(hwnd, link.PLACE, int(background), 0, 500)
    try:
        t.hide()
        assert place(False) == link.ACK and t.isVisible()
        t.showMaximized()
        before = t.size()
        assert place(True) == link.ACK and t.size() == before
        assert place(False) == link.ACK and t.isMaximized()
        t.showMinimized()
        assert t.isMinimized()
        assert place(True) == link.ACK and not t.isMinimized()
        assert t.home is not None
        assert place(False) == link.ACK and t.home is None
        # A parked table still renders. Taskbar and Alt+Tab can select it
        # without any change of show state or geometry from Windows.
        for msg,wp in ((6,1),(6,2),(0x112,0xf120)):
            assert place(True)==link.ACK
            link._message(hwnd,6,0,0,500)  # WA_INACTIVE
            app.processEvents()
            assert t.home is not None
            link._message(hwnd,msg,wp,0,500)
            app.processEvents()
            assert t.home is None and not t.isMinimized()
        QTimer.singleShot(200, t.close)
        QTimer.singleShot(5000, lambda: app.exit(9))
        assert app.exec_() == 0 and t.closing
        assert t.place(False) == link.CLOSING
    finally:
        sip.delete(t)
        sip.delete(profile)
    print('fixture closed')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--fixture':
        fixture(sys.argv[2])
    else:
        unittest.main()
