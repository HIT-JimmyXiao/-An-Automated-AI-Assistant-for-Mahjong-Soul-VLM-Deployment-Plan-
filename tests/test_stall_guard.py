"""Watchdog tests. All IPC, clocks, windows and processes are in memory."""
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import stall_guard as sg
from stall_guard import launch as _launch


PANEL = (41, 100.)
TABLE = (77, 42, 105.)
OTHER = (77, 42, 106.)  # Same handle and PID, different creation time.


class StallGuardTests(unittest.TestCase):
    def test_supervision_request_only_applies_to_same_stalled_panel_once(self):
        import json
        path=Mock()
        path.is_file.return_value=True
        path.stat.return_value.st_size=165
        folder=Mock()
        folder.__truediv__=Mock(return_value=path)
        def check(pid=41,created=10.,progress=100.,when=499.):
            path.read_text.return_value=json.dumps(dict(panel_pid=pid,panel_created=created,
                verified_progress_epoch=progress,requested_at=when))
            return sg.take_request(folder,41,10.,100.)
        with patch('stall_guard.Path',return_value=folder),patch('stall_guard.wall_clock',return_value=500.):
            self.assertFalse(check(pid=29))
            self.assertFalse(check(created=11.))
            path.unlink.assert_not_called()
            self.assertFalse(check(progress=90.))
            self.assertFalse(check(when=439.))
            self.assertFalse(check(when=501.))
            self.assertTrue(check())
            path.is_file.return_value=False
            self.assertFalse(check())
            self.assertEqual(path.unlink.call_count,4)

    def setUp(self):
        self.now = 1000.
        self.sleep_count = 0
        self.on_sleep = None
        self.patch(sg, 'time', SimpleNamespace(monotonic=lambda: self.now, sleep=self.sleep))
        self.keys = Mock(return_value=0)
        self.post = Mock(return_value=1)
        user = SimpleNamespace(GetAsyncKeyState=self.keys, PostMessageW=self.post)
        self.patch(sg, 'ctypes', SimpleNamespace(windll=SimpleNamespace(user32=user)))
        self.table = SimpleNamespace(HOST=sg.SRC / 'table_window.py', table_id=Mock(return_value=TABLE),
                                     _host_exists=Mock(return_value=False))
        modules = patch.dict(sys.modules, table_link=self.table)
        modules.start()
        self.addCleanup(modules.stop)

        # No fallback to a real PID, mapped page, OS command or window lookup.
        self.proc = Mock()
        self.proc.create_time.return_value = PANEL[1]
        self.proc.name.return_value = 'pythonw.exe'
        self.proc.cmdline.return_value = ['pythonw.exe', '-B', '-s', str(sg.PANEL)]
        self.proc.is_running.return_value = True
        self.process = Mock(return_value=self.proc)
        self.patch(sg, 'psutil', SimpleNamespace(Process=self.process, Error=sg.psutil.Error,
                                                 NoSuchProcess=sg.psutil.NoSuchProcess))
        generations = iter(range(1, 100))
        self.patch(sg, 'os', SimpleNamespace(getpid=lambda: PANEL[0],
                                             urandom=lambda n: bytes([next(generations)]) * n))
        self.patch(sg, 'mmap', SimpleNamespace())
        self.patch(sg, 'subprocess', SimpleNamespace())
        self.patch(sg, 'channel', Mock(side_effect=AssertionError('Unexpected shared channel')))
        self.launch = self.patch(sg, 'launch', Mock())
        self.launch.return_value.poll.return_value = None
        self.page = bytearray(sg._RECORD.size)
        self.guard = sg.Guard(self.page)

    def patch(self, module, name, value):
        p = patch.object(module, name, value)
        self.addCleanup(p.stop)
        return p.start()

    def sleep(self, delay):
        self.sleep_count += 1
        self.assertLess(self.sleep_count, 500, 'watchdog wait did not finish')
        self.now += delay
        if self.on_sleep:
            self.on_sleep()

    def arm(self):
        self.guard.arm(TABLE, '铜之间', '四人南', True, False, False)
        return self.guard.token

    def poll(self, verified=''):
        return self.guard.poll(verified, True, True)

    def supervise(self, token):
        sg.supervise(self.page, token, PANEL, TABLE, 'bronze', 'south', True)

    def due(self, *, release=True):
        token = self.arm()
        self.now += 1800
        self.assertTrue(self.poll())
        if release:
            self.guard.release()
        self.launch.reset_mock()
        self.process.reset_mock()
        return token

    def test_new_worker_owns_page_before_parent_can_exit(self):
        from contextlib import nullcontext
        data=bytearray(1)
        self.patch(sg,'_ready',Mock(return_value=nullcontext(data)))
        worker=Mock()
        worker.poll.return_value=None
        self.patch(sg,'subprocess',SimpleNamespace(Popen=Mock(return_value=worker),CREATE_NO_WINDOW=0))
        def acknowledge():
            if self.sleep_count==4:data[0]=1
        self.on_sleep=acknowledge
        self.assertIs(_launch(sg.PANEL,'key','--rest'),worker)
        self.assertEqual(self.sleep_count,4)
        data[0]=0
        worker.poll.return_value=2
        with self.assertRaises(OSError):_launch(sg.PANEL,'key','--rest')

    def test_rest_after_both_closes_then_one_relaunch(self):
        self.assertTrue(self.guard.start_break(TABLE,'王座之间','四人东',False,True,True))
        token=self.guard.token
        self.assertEqual(self.launch.call_args.args[-1],'--rest')
        self.launch.reset_mock()
        status=self.patch(sg,'_rest_status',Mock())
        def close(pid, created, script, allowed, hwnd=0):
            self.assertTrue(allowed())
            self.now+=2
            if hwnd:self.table.table_id.return_value=None
            return True
        stops=self.patch(sg,'stop_bound',Mock(side_effect=close))
        def accelerate():
            if self.launch.called:self.guard.cancel()
            elif self.now<4500:self.now+=3599
        self.on_sleep=accelerate
        sg.supervise(self.page,token,PANEL,TABLE,'throne','east',False,rest=True)
        self.assertGreaterEqual(self.now,4604.)
        self.assertEqual(stops.call_count,2)
        status.assert_called_once()
        self.launch.assert_called_once_with(sg.PANEL,'--auto-east','--room','throne',
                                            '--lang','en','--resume',token.hex(),'--background')

    def test_cancel_rest_on_f8_manual_open_or_replacement(self):
        self.patch(sg,'_rest_status',Mock())
        for event in ['key','table','panel']:
            self.keys.return_value=0
            self.table.table_id.return_value=None
            token=self.arm()
            self.launch.reset_mock()
            def interrupt():
                if event=='key':self.keys.return_value=0x8000
                elif event=='table':self.table.table_id.return_value=TABLE
                else:self.guard.cancel()
            self.on_sleep=interrupt
            self.assertFalse(sg.wait_break(self.page,token,PANEL,False,False))
            self.launch.assert_not_called()

    def test_threshold_and_new_verified_discard_at_deadline(self):
        token = self.arm()
        self.now += 1799
        self.assertFalse(self.poll())
        self.assertFalse(sg.authorized(self.page, token.hex()))
        self.now += 1
        self.assertFalse(self.poll('discard-1'))
        self.now += 1799
        self.assertFalse(self.poll('discard-1'))
        self.now += 1
        self.assertTrue(self.poll('discard-1'))
        self.assertTrue(sg.authorized(self.page, token.hex()))
        self.assertFalse(self.poll('discard-2'))
        self.assertFalse(sg.authorized(self.page, token.hex()))
        self.launch.assert_called_once()

    def test_riichi_requires_a_new_low_in_the_same_hand(self):
        self.arm()
        board = SimpleNamespace(round=0, kyoku=2, honba=0, seat=1, left=39, riichi=[True] * 4)
        self.now += 1700
        self.guard.riichi(board)
        self.assertEqual(self.guard.deadline, self.now + 100)
        board.left = 38
        self.guard.riichi(board)
        expected = self.now + 1800
        self.assertEqual(self.guard.deadline, expected)
        self.now += 1799
        for left in (38, 39, 38, -1, 71):
            board.left = left
            self.guard.riichi(board)
        board.left = 34
        board.riichi[0] = False
        self.guard.riichi(board)
        board.riichi[0] = True
        board.honba = 1
        self.guard.riichi(board)
        self.assertEqual(self.guard.deadline, expected)
        self.assertFalse(self.poll())
        self.now += 1
        self.assertTrue(self.poll())

    def test_cancel_and_rearm_invalidate_an_expired_generation(self):
        old = self.due()
        self.guard.cancel()
        self.assertFalse(self.poll('late-discard'))
        self.assertFalse(sg.authorized(self.page, old.hex()))
        self.supervise(old)
        self.process.assert_not_called()
        self.launch.assert_not_called()
        new = self.due()
        self.assertNotEqual(new, old)
        self.assertFalse(sg.authorized(self.page, old.hex()))
        self.assertTrue(sg.authorized(self.page, new.hex()))
        self.supervise(old)
        self.process.assert_not_called()
        self.launch.assert_not_called()

    def test_worker_retry_changes_token_without_extending_deadline(self):
        self.launch.side_effect = [OSError('fixture'), Mock()]
        token = self.arm()
        deadline = self.guard.deadline
        self.now += 9
        self.assertFalse(self.poll())
        self.launch.assert_called_once()
        self.now += 1
        self.assertFalse(self.poll())
        self.assertEqual(self.launch.call_count, 2)
        self.assertNotEqual(token, self.guard.token)
        self.assertEqual(deadline, self.guard.deadline)

    def test_hung_panel_gets_grace_and_a_recheck(self):
        token = self.due(release=False)
        stop = self.patch(sg, 'stop_bound', Mock(return_value=False))
        self.supervise(token)
        self.assertGreaterEqual(self.now, self.guard.deadline + sg.GRACE)
        self.assertEqual(stop.call_args.args[:3], (*PANEL, sg.PANEL))
        self.launch.assert_not_called()

    def test_revocation_during_grace_aborts_handoff(self):
        token = self.due(release=False)
        self.on_sleep = self.guard.cancel
        self.supervise(token)
        self.process.assert_not_called()
        self.post.assert_not_called()
        self.launch.assert_not_called()

    def test_f8_prevents_handoff_and_replacement_authorization(self):
        token = self.due()
        self.keys.return_value = 0x8000
        self.supervise(token)
        self.assertFalse(sg.authorized(self.page, token.hex()))
        self.keys.assert_called_with(0x77)
        self.process.assert_not_called()
        self.post.assert_not_called()
        self.launch.assert_not_called()

    def test_f8_during_shutdown_prevents_a_forced_stop(self):
        token = self.due()
        self.on_sleep = lambda: setattr(self.keys, 'return_value', 0x8000)
        self.supervise(token)
        self.proc.terminate.assert_not_called()
        self.post.assert_not_called()
        self.launch.assert_not_called()

    def test_pid_reuse_wrong_script_or_wrong_executable_cannot_close_window(self):
        for created, program, path in ((106., 'pythonw.exe', self.table.HOST),
                                       (105., 'pythonw.exe', sg.PANEL),
                                       (105., 'other.exe', self.table.HOST)):
            with self.subTest(created=created, program=program, path=path):
                self.proc.create_time.return_value = created
                self.proc.name.return_value = program
                self.proc.cmdline.return_value = [program, str(path)]
                self.assertFalse(sg.stop_bound(TABLE[1], TABLE[2], self.table.HOST,
                                               lambda: True, TABLE[0]))
        self.post.assert_not_called()
        self.proc.terminate.assert_not_called()

    def test_hung_process_identity_is_checked_again_before_termination(self):
        self.assertTrue(sg.matches(self.proc, PANEL[1], sg.PANEL))
        self.on_sleep = lambda: setattr(self.proc.create_time, 'return_value', PANEL[1] + 1)
        self.assertFalse(sg.stop_bound(*PANEL, sg.PANEL, lambda: True))
        self.proc.terminate.assert_not_called()

    def test_cancellation_during_shutdown_prevents_forced_termination(self):
        token = self.due()
        self.on_sleep = self.guard.cancel
        self.supervise(token)
        self.proc.terminate.assert_not_called()
        self.post.assert_not_called()
        self.launch.assert_not_called()

    def test_unchanged_hung_process_can_be_stopped_after_timeout(self):
        start = self.now
        self.assertTrue(sg.stop_bound(*PANEL, sg.PANEL, lambda: True))
        self.assertGreaterEqual(self.now, start + sg.GRACE)
        self.proc.terminate.assert_called_once()
        self.proc.wait.assert_called_once()

    def test_foreign_table_before_or_during_handoff_aborts(self):
        token = self.due()
        stop = self.patch(sg, 'stop_bound', Mock(return_value=True))
        self.table.table_id.return_value = OTHER
        self.supervise(token)
        stop.assert_not_called()
        self.table.table_id.return_value = TABLE

        def changed_host(*args, **kwargs):
            self.table.table_id.return_value = OTHER
            return True

        stop.side_effect = changed_host
        self.supervise(token)
        stop.assert_called_once()
        self.assertEqual(stop.call_args.args[:3], (*PANEL, sg.PANEL))
        self.launch.assert_not_called()

    def test_cancel_after_panel_shutdown_does_not_touch_host(self):
        token = self.due()
        def stop_panel(pid, created, script, allowed):
            self.assertTrue(allowed())
            self.guard.cancel()
            return True
        stop = self.patch(sg, 'stop_bound', Mock(side_effect=stop_panel))
        self.supervise(token)
        stop.assert_called_once()
        self.launch.assert_not_called()

    def test_host_still_holds_its_mutex(self):
        token = self.due()
        self.table.table_id.return_value = None
        self.table._host_exists.return_value = True
        self.patch(sg, 'stop_bound', Mock(return_value=True))
        self.supervise(token)
        self.launch.assert_not_called()

    def test_startup_guard_does_not_take_over_an_unrelated_table(self):
        self.guard.arm(None, '银之间', '四人东', False, False, False)
        token = self.guard.token
        self.now += 1800
        self.guard.release()
        self.launch.reset_mock()
        self.process.reset_mock()
        sg.supervise(self.page, token, PANEL, None, 'silver', 'east', False)
        self.process.assert_not_called()
        self.post.assert_not_called()
        self.launch.assert_not_called()

    def test_success_carries_current_preferences_and_single_generation(self):
        token = self.arm()
        self.assertEqual(self.launch.call_args.args[1:], (token.hex(), *PANEL, *TABLE,
                                                         'bronze', 'south', 1))
        self.now += 1800
        self.assertTrue(self.poll())  # The user parked the table and switched languages.
        self.guard.release()
        self.launch.reset_mock()
        def stop(pid, created, script, allowed, hwnd=0):
            self.assertTrue(allowed())
            if hwnd:
                self.assertEqual((hwnd, pid, created, script), (*TABLE, self.table.HOST))
                self.table.table_id.return_value = None
            else:
                self.assertEqual((pid, created, script), (*PANEL, sg.PANEL))
            return True
        stops = self.patch(sg, 'stop_bound', Mock(side_effect=stop))
        self.on_sleep = self.guard.cancel  # Replacement consumes the generation.
        self.supervise(token)
        self.assertEqual(stops.call_count, 2)
        self.launch.assert_called_once_with(sg.PANEL, '--auto-south', '--room', 'bronze',
                                            '--lang', 'en', '--resume', token.hex(),
                                            '--cpu', '--background')
        self.assertFalse(sg.authorized(self.page, token.hex()))
        self.assertEqual(sg.resume_args('silver', 'east', False, False, False, token),
                         ['--auto-east', '--room', 'silver', '--lang', 'zh', '--resume', token.hex()])


if __name__ == '__main__':
    unittest.main()
