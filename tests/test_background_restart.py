"""Unattended restarts with simulated hosts only. No desktop or process I/O."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import table_link as link


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.ident = (101, 55, 10.)
        self.child = SimpleNamespace(pid=55, poll=Mock(return_value=None),
                                     args=['pythonw.exe', '-B', '-s', str(link.HOST),
                                           '--lang', 'zh', '--resume', 'visible', '--launch-id', 'unique'])
        self.clock = 0.
        self.lookup = self.mock(link, 'table_id', side_effect=[None, self.ident, self.ident])
        self.exists = self.mock(link, '_host_exists', return_value=False)
        self.launch = self.mock(link, '_launch', return_value=self.child)
        self.place = self.mock(link, '_place')
        self.message = self.mock(link, '_message')
        self.process = self.mock(link.psutil, 'Process')
        self.mock(link, 'monotonic', side_effect=lambda: self.clock)
        self.mock(link, 'sleep', side_effect=self.advance)
        self.u = self.mock(link.C.windll, 'user32')
        self.u.IsWindowVisible.return_value = True
        self.u.IsIconic.return_value = False
        self.u.MonitorFromRect.return_value = 1
        self.u.GetSystemMetrics.return_value = -1920
        self.u.GetClientRect.side_effect = lambda h, r: self.rect(r, 0, 1200)
        self.u.GetWindowRect.side_effect = lambda h, r: self.rect(r, -1520, -300)

    def mock(self, obj, name, **kwargs):
        p = patch.object(obj, name, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    @staticmethod
    def rect(ptr, left, right):
        r = ptr._obj
        r.left, r.top, r.right, r.bottom = left, 0, right, 720
        return True

    def advance(self, seconds):
        self.clock += seconds

    def tearDown(self):
        self.u.SetForegroundWindow.assert_not_called()
        self.u.ShowWindowAsync.assert_not_called()
        self.u.SetWindowPos.assert_not_called()
        self.place.assert_not_called()
        self.message.assert_not_called()

    def test_visible_resume_returns_verified_identity(self):
        self.assertEqual(link.open_table(resume=True), self.ident)
        self.launch.assert_called_once_with(resume=True, background=False)
        self.assertEqual(self.lookup.call_count, 3)

    def test_background_waits_for_offscreen_rendering_client(self):
        self.lookup.side_effect = [None, None] + [self.ident]*6
        self.u.IsWindowVisible.side_effect = [False, True, True, True]
        self.u.IsIconic.side_effect = [True, False, False]
        rects = iter([(-2800, -1580), (-3240, -2020)])
        self.u.GetWindowRect.side_effect = lambda h, r: self.rect(r, *next(rects))
        self.assertEqual(link.open_table(resume=True, background=True), self.ident)
        self.launch.assert_called_once_with(resume=True, background=True)
        self.assertEqual(self.u.GetWindowRect.call_count, 2)

    def test_existing_table_or_mutex_never_adopted(self):
        for current in (self.ident, None):
            with self.subTest(current=current):
                self.lookup.side_effect = [current]
                self.exists.return_value = True
                with self.assertRaises(RuntimeError):
                    link.open_table(resume=True)
        self.launch.assert_not_called()

    def test_concurrent_manual_open_cannot_be_parked_or_adopted(self):
        self.lookup.side_effect = [None, (303, 88, 12.)]
        self.process.return_value.ppid.return_value = 900
        with self.assertRaises(RuntimeError):
            link.open_table(resume=True, background=True)
        self.u.GetWindowRect.assert_not_called()
        self.launch.assert_called_once()

    def test_changed_window_or_creation_time_aborts_at_last_check(self):
        for other in [(202, 55, 10.), (101, 55, 12.), None]:
            with self.subTest(replacement=other):
                self.lookup.side_effect = [None, self.ident, other]
                with self.assertRaises(RuntimeError):
                    link.open_table(resume=True)

    def test_duplicate_or_exited_child_does_not_trigger_another_launch(self):
        for code in (link.DUPLICATE, 0, 1):
            with self.subTest(code=code):
                self.lookup.side_effect = [None]
                self.launch.reset_mock()
                self.child.poll.return_value = code
                with self.assertRaises(RuntimeError):
                    link.open_table(resume=True)
                self.launch.assert_called_once()

    def test_timeout_never_accepts_incorrect_placement(self):
        self.lookup.side_effect = [None] + [self.ident]*6
        with self.assertRaises(RuntimeError):
            link.open_table(timeout=.5, resume=True, background=True)
        self.assertLess(self.clock, .63)
        self.launch.assert_called_once()

    def test_venv_redirector_requires_matching_parent_time_and_launch_id(self):
        redirected = (101, 66, 11.)
        proc = self.process.return_value
        with patch.object(link.sys, 'prefix', 'local-venv'):
            for pid, created, tag in [(77, 11., 'unique'), (55, 13., 'unique'),
                                      (55, 11., 'other'), (55, 11., 'unique')]:
                with self.subTest(parent=pid, created=created, tag=tag):
                    self.lookup.side_effect = [None, redirected, redirected]
                    proc.ppid.return_value = pid
                    proc.create_time.return_value = created
                    proc.cmdline.return_value = self.child.args[:-1] + [tag]
                    if (pid, created, tag) == (55, 11., 'unique'):
                        self.assertEqual(link.open_table(resume=True), redirected)
                    else:
                        with self.assertRaises(RuntimeError):
                            link.open_table(resume=True)


class StartupTests(unittest.TestCase):
    def test_launch_arguments_preserve_language_and_manual_behavior(self):
        with patch.object(link.subprocess, 'Popen') as spawn, patch.object(link, 'is_en', return_value=True):
            link._launch()
            plain, kwargs = spawn.call_args
            self.assertEqual(plain[0][1:], ['-B', '-s', str(link.HOST), '--lang', 'en'])
            self.assertNotIn('startupinfo', kwargs)
            ids = set()
            for background in (False, True):
                link._launch(resume=True, background=background)
                args, kwargs = spawn.call_args
                self.assertEqual(args[0][:6], plain[0])
                self.assertEqual(args[0][6:-1], ['--resume', 'background' if background else 'visible',
                                                  '--launch-id'])
                ids.add(args[0][-1])
                self.assertEqual(kwargs['startupinfo'].wShowWindow, 4)
                self.assertTrue(kwargs['startupinfo'].dwFlags & link.subprocess.STARTF_USESHOWWINDOW)
            self.assertEqual(len(ids), 2)

    def test_first_show_uses_requested_placement_without_activation(self):
        from table_window import _show_table, Qt
        from PyQt5.QtCore import QRect
        screen = Mock()
        screen.geometry.return_value = QRect(-1920, 0, 1920, 1080)
        screen.availableGeometry.return_value = QRect(-1920, 0, 1920, 1040)
        for mode in (None, 'visible', 'background'):
            with self.subTest(mode=mode):
                table = Mock()
                _show_table(table, screen, mode)
                rect = table.setGeometry.call_args.args[0]
                if mode is None:
                    table.setAttribute.assert_not_called()
                    table.showMaximized.assert_called_once_with()
                else:
                    table.setAttribute.assert_called_once_with(Qt.WA_ShowWithoutActivating, True)
                    table.show.assert_called_once_with()
                    table.showMaximized.assert_not_called()
                    names = [c[0] for c in table.method_calls]
                    self.assertLess(names.index('setAttribute'), names.index('winId'))
                    self.assertLess(names.index('setGeometry'), names.index('show'))
                if mode == 'background':
                    self.assertLess(rect.right(), -1920)
                    self.assertTrue(screen.availableGeometry().contains(table.home[0]))
                    table.place.assert_called_once_with(True)
                else:
                    self.assertTrue(screen.availableGeometry().contains(rect))
                    table.place.assert_not_called()
                table.activateWindow.assert_not_called()


if __name__ == '__main__':
    unittest.main()
