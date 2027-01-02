"""Isolated controls, no production reader thread, host, input or status writes."""
import ctypes as C
import json
import sys
import time
import unittest
from unittest.mock import patch
import app
from PyQt5 import sip


class Fixture(app.Window):
    def setWindowTitle(self, _):
        super().setWindowTitle('RiichiDesk isolated controls fixture')


class DeskControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt=app.QApplication.instance() or app.QApplication(['desk-test'])

    def setUp(self):
        self.host=(321,203,4.)
        for name,target in (
                ('identity',patch('table_link.table_id',return_value=self.host)),
                ('alive',patch('table_link.host_alive',return_value=False)),
                ('launch',patch('table_link.open_table',return_value=True)),
                ('park',patch('table_link.park',return_value=True)),
                ('parked',patch('table_link.parked',return_value=False)),
                ('recall',patch('table_link.recall_active',return_value=False)),
                ('render',patch('table_link.keep_rendering')),
                ('f8',patch.object(C.windll.user32,'GetAsyncKeyState',return_value=0)),
                ('reader_start',patch.object(app.Reader,'start')),
                ('writer',patch('app.Writer'))):
            setattr(self,name,target.start())
            self.addCleanup(target.stop)
        self.w=Fixture()
        self.w.timer.stop()
        self.w.watch.stop()
        self.w.setAttribute(app.Qt.WA_DontShowOnScreen,True)
        self.w.writer.folder=app.ROOT/'live'/'verify'

    def tearDown(self):
        self.w.reader.finish()
        if self.w.opener:self.w.opener.wait(2000)
        sip.delete(self.w)

    def latest(self):
        return json.loads(self.w.writer.put.call_args.args[1])

    def complete_open(self):
        self.assertTrue(self.w.opener.wait(2000))
        self.qt.processEvents()
        self.assertIsNone(self.w.opener)
        self.assertTrue(self.w.host_btn.isEnabled())

    def install_guard(self):
        import stall_guard as sg
        process=patch.object(sg.psutil,'Process')
        process.start().return_value.create_time.return_value=1.
        self.addCleanup(process.stop)
        worker=patch('stall_guard.launch')
        launch=worker.start()
        self.addCleanup(worker.stop)
        launch.return_value.poll.return_value=None
        self.w.guard=sg.Guard(bytearray(sg._RECORD.size))
        return self.w.guard

    def due_break(self):
        g=self.install_guard()
        w=self.w
        w.break_box.setCurrentIndex(0)
        w.auto_btn.click()
        w.play_clock.seconds=6*3600
        w.poll_auto()
        self.assertTrue(w.auto.finish_after.is_set())
        self.assertTrue(self.latest()['break_pending'])
        self.assertFalse(self.latest()['resume_allowed'])
        self.assertFalse(w.finish_btn.isChecked())
        self.assertFalse(g.token)
        return w,g

    def test_rest_only_on_confirmed_finish(self):
        w,g=self.due_break()
        with patch.object(w,'close') as close:
            w.poll_auto()
            close.assert_not_called()
            w.auto.finished.set()
            w.auto.stopped.set()
            w.poll_auto()
            close.assert_called_once()
            self.assertTrue(w.restarting and w.resting and g.rest)
            w.auto=None
            w.publish_auto()
            s=self.latest()
            self.assertTrue(s['resting'])
            self.assertFalse(s['enabled'] or s['resume_allowed'] or s['watchdog'])
            self.assertGreater(s['break_until'],time.time()+3595)

    def test_stuck_standings_shorten_guard_only_after_verified_play(self):
        guard = self.install_guard()
        w = self.w
        w.auto_btn.click()
        with patch.object(w.auto.lobby, 'rank_stalled', return_value=True), \
                patch.object(w, 'close') as close, patch('stall_guard.take_request', return_value=False):
            self.assertFalse(w.check_guard())
            w.auto.log.last_verified = 'first verified discard'
            self.assertFalse(w.check_guard())
            w.play_clock.pending = True
            self.assertFalse(w.check_guard())
            w.play_clock.pending = False
            close.assert_not_called()
            self.assertTrue(w.check_guard())
            self.assertTrue(w.restarting)
            self.assertLessEqual(guard.deadline, time.monotonic())
            close.assert_called_once()

    def test_stop_after_match_revokes_even_an_expired_standings_timer(self):
        guard = self.install_guard()
        w = self.w
        w.auto_btn.click()
        w.auto.log.last_verified = guard.last_verified = 'verified'
        w.auto.set_finish_after(True)
        with patch.object(w.auto.lobby, 'rank_stalled', return_value=True), patch.object(w, 'close') as close:
            self.assertFalse(w.check_guard())
            self.assertFalse(guard.token)
            close.assert_not_called()

    def test_manual_finish_overrides_automatic_break(self):
        w,g=self.due_break()
        w.finish_btn.click()
        self.assertFalse(self.latest()['break_pending'])
        self.assertTrue(w.finish_btn.isChecked())
        w.break_box.setCurrentIndex(2)
        self.assertTrue(w.auto.finish_after.is_set())
        w.auto.finished.set()
        w.poll_auto()
        self.assertFalse(g.token or w.resting or w.auto)

    def test_change_interval_and_f8_win(self):
        w,g=self.due_break()
        w.break_box.setCurrentIndex(1)
        self.assertFalse(w.auto.finish_after.is_set())
        self.assertTrue(g.token)
        w.break_box.setCurrentIndex(0)
        self.assertTrue(w.play_clock.pending)
        self.f8.return_value=0x8000
        w.auto.finished.set()
        w.poll_auto()
        self.assertFalse(w.resting or g.token or w.auto)

    def test_verified_discard_beats_timeout_and_dialog_changes_do_not(self):
        g=self.install_guard()
        w=self.w
        w.room.setCurrentIndex(3)
        with patch.object(w,'close') as close:
            w.auto_btn.click()
            self.assertTrue(self.latest()['watchdog'])
            self.assertEqual(g.args[-3:],('bronze','south',0))
            g.deadline=time.monotonic()-1
            w.auto.log.last_verified='verified'
            w.poll_auto()
            close.assert_not_called()
            self.assertGreater(g.deadline-time.monotonic(),1799)
            g.deadline=time.monotonic()-1
            w.auto.confirmations+=1
            w.poll_auto()
            close.assert_called_once()
            self.assertTrue(w.restarting)

    def test_bronze_fallback_updates_restart_and_status_without_new_session(self):
        from lobby import Lobby
        g=self.install_guard()
        w=self.w
        w.room.setCurrentIndex(1)
        w.auto_btn.click()
        session=w.auto
        old=g.token
        session.lobby=Lobby('四人南','铜之间')
        session.room_switch.switched=True
        w.poll_auto()
        self.assertIs(session,w.auto)
        self.assertEqual(w.room.currentData(),'铜之间 · 四人南')
        self.assertTrue(self.latest()['bronze_fallback'])
        self.assertTrue(self.latest()['resume_allowed'])
        self.assertNotEqual(g.token,old)
        self.assertEqual(g.args[-3:-1],('bronze','south'))
        w.finish_btn.click()
        self.assertFalse(self.latest()['resume_allowed'])
        w.auto_btn.click()
        self.assertFalse(self.latest()['resume_allowed'])

    def test_request_for_current_generation_respects_new_discard(self):
        g=self.install_guard()
        w=self.w
        w.auto_btn.click()
        with patch('stall_guard.take_request',return_value=True),patch.object(w,'close') as close:
            w.auto.log.last_verified='actual discard'
            w.next_watch_check=0.
            w.poll_auto()
            close.assert_not_called()
            self.assertGreater(g.deadline,time.monotonic()+1700)
            w.next_watch_check=0.
            w.poll_auto()
            close.assert_called_once()
            self.assertTrue(w.restarting)

    def test_schedule_stop_disarms_guard_and_cancel_restarts_clock(self):
        g=self.install_guard()
        w=self.w
        w.auto_btn.click()
        old=g.token
        g.deadline=time.monotonic()-1
        with patch.object(w,'close') as close:
            w.finish_btn.click()
            self.assertFalse(self.latest()['watchdog'])
            self.assertIsNone(g.token)
            w.poll_auto()
            w.finish_btn.click()
            self.assertNotEqual(g.token,old)
            self.assertGreater(g.deadline-time.monotonic(),1799)
            w.auto_btn.click()
            self.assertIsNone(g.token)
            self.assertFalse(self.latest()['watchdog'])
            close.assert_not_called()

    def test_f8_wins_at_deadline_even_after_table_disappears(self):
        g=self.install_guard()
        w=self.w
        w.auto_btn.click()
        self.identity.return_value=None
        w.check_age()
        w.host_missing_since-=2
        w.check_age()
        self.assertTrue(g.token)
        g.deadline=time.monotonic()-1
        self.f8.return_value=0x8000
        with patch.object(w,'close') as close:
            w.poll_auto()
            close.assert_not_called()
            self.assertIsNone(g.token)
            self.assertIsNone(w.auto)

    def test_guard_does_not_claim_an_unrelated_replacement(self):
        g=self.install_guard()
        w=self.w
        w.auto_btn.click()
        self.identity.return_value=(321,203,6.)
        g.deadline=time.monotonic()-1
        with patch.object(w,'close') as close:
            w.poll_auto()
            close.assert_not_called()
            self.assertIsNone(g.token)
            self.assertIsNone(w.auto)

    def test_unavailable_table_can_be_canceled_while_awaiting_restart(self):
        g=self.install_guard()
        self.identity.return_value=None
        self.launch.side_effect=RuntimeError('启动超时')
        self.w.auto_btn.click()
        self.complete_open()
        self.assertTrue(self.w.start_when_ready and g.token)
        self.w.auto_btn.click()
        self.assertFalse(self.w.start_when_ready or g.token)

    def test_resume_binds_only_the_freshly_started_host(self):
        g=self.install_guard()
        self.identity.return_value=None
        self.w.resume_background=True
        self.launch.return_value=self.host
        self.w.toggle_auto(resume=True)
        self.identity.return_value=self.host
        self.parked.return_value=True
        self.complete_open()
        self.launch.assert_called_once_with(resume=True,background=True)
        # The button must be correct before the next periodic check_age.
        self.assertEqual(self.w.bg_btn.text(),'显示牌桌')
        self.assertEqual(self.w.auto.target,self.host)
        self.assertTrue(g.background and g.token)
        self.w.pause()
        self.assertIsNone(g.token)

    def test_show_button_wins_over_stale_parked_state(self):
        w=self.w
        for language,label in [('zh','显示牌桌'),('en','Show table')]:
            with self.subTest(language=language),patch('i18n._language',language):
                self.launch.reset_mock()
                self.park.reset_mock()
                self.parked.return_value=True
                w.check_age()
                self.assertEqual(w.bg_btn.text(),label)
                # The monitor probe changes between displaying the button
                # and clicking it. An explicit Show must never park again.
                self.parked.return_value=False
                w.bg_btn.click()
                self.park.assert_not_called()
                self.assertIsNotNone(w.opener)
                self.complete_open()
                self.launch.assert_called_once_with()
                self.assertEqual(w.bg_btn.text(),app.ui('转到后台'))
                self.assertIsNone(w.auto)

    def test_unreachable_table_is_restored_even_with_background_label(self):
        w=self.w
        self.assertEqual(w.bg_btn.text(),'转到后台')
        # A native hide or minimize just occurred, before the panel timer ran.
        self.parked.return_value=True
        w.bg_btn.click()
        self.park.assert_not_called()
        self.assertIsNotNone(w.opener)
        self.parked.return_value=False
        self.complete_open()
        self.launch.assert_called_once_with()
        self.assertEqual(w.bg_btn.text(),'转到后台')
        self.assertIsNone(w.auto)

    def test_taskbar_recall_updates_button_and_guard_without_restarting(self):
        guard=self.install_guard()
        w=self.w
        self.parked.return_value=True
        w.auto_btn.click()
        session,task,token=w.auto,w.reader.task,guard.token
        w.check_age()
        self.assertTrue(guard.background)
        self.assertEqual(w.bg_btn.text(),'显示牌桌')
        self.recall.reset_mock()
        self.recall.return_value=True
        w.check_age()
        self.recall.assert_called_once_with(self.host)
        self.assertEqual(w.bg_btn.text(),'转到后台')
        self.assertFalse(guard.background)
        self.assertEqual(guard.token,token)
        self.assertIs(w.auto,session)
        self.assertIs(w.reader.task,task)
        self.launch.assert_not_called()
        self.park.assert_not_called()

    def test_visible_table_can_park_and_return_without_changing_session(self):
        w=self.w
        w.auto_btn.click()
        w.finish_btn.click()
        session,task=w.auto,w.reader.task
        self.assertTrue(session.finish_after.is_set())
        def move(flag=True,expected=None):
            self.parked.return_value=flag
            return True
        self.park.side_effect=move
        w.bg_btn.click()
        self.park.assert_called_once_with(True,expected=self.host)
        self.assertTrue(self.parked.return_value)
        self.launch.assert_not_called()
        self.assertEqual(w.bg_btn.text(),'显示牌桌')
        self.assertIs(w.auto,session)
        self.assertIs(w.reader.task,task)
        self.assertTrue(session.finish_after.is_set())
        w.bg_btn.click()
        self.assertIsNotNone(w.opener)
        self.assertFalse(w.bg_btn.isEnabled())
        w.check_age()
        self.render.assert_not_called()
        self.recall.assert_not_called()
        self.parked.return_value=False
        self.complete_open()
        self.launch.assert_called_once_with()
        self.park.assert_called_once()
        self.assertTrue(w.bg_btn.isEnabled())
        self.assertEqual(w.bg_btn.text(),'转到后台')
        self.assertIs(w.auto,session)
        self.assertIs(w.reader.task,task)
        self.assertFalse(session.stopped.is_set())
        self.assertTrue(session.finish_after.is_set() and w.finish_btn.isChecked())
        self.assertTrue(self.latest()['finish_after'])

    def test_toggle_preserves_same_task_and_pending_action(self):
        w=self.w
        self.assertFalse(w.finish_btn.isEnabled())
        w.auto_btn.click()
        session=w.auto
        task=w.reader.task
        self.assertEqual(session.target,self.host)
        session.pending=('riichi','1m',time.monotonic()+1)
        for expected in (True,False,True):
            w.finish_btn.click()
            self.assertIs(task,w.reader.task)
            self.assertIs(w.auto,session)
            self.assertFalse(session.stopped.is_set())
            self.assertEqual(w.finish_btn.isChecked(),expected)
            self.assertEqual(self.latest()['finish_after'],expected)
            self.assertEqual(session.pending[1],'1m')
        session.status='本场已结束 · 自动打麻将已停止'
        session.stopped.set()
        session.finished.set()
        w.poll_auto()
        self.assertIsNone(w.auto)
        self.assertEqual(w.src,'实时')
        self.assertIsNone(w.reader.task[4])
        self.assertFalse(self.latest()['enabled'] or self.latest()['finish_after'])
        self.assertEqual(self.latest()['status'],session.status)
        self.assertFalse(w.finish_btn.isChecked() or w.finish_btn.isEnabled())
        w.auto_btn.click()
        self.assertFalse(w.auto.finish_after.is_set())
        self.assertIsNot(w.auto,session)
        self.launch.assert_not_called()

    def test_no_progress_warning_ignores_click_attempts(self):
        self.w.auto_btn.click()
        w=self.w
        w._progress_at-=91.
        w.auto.count+=1
        w.poll_auto()
        self.assertTrue(self.latest()['stalled'])
        self.assertIn('90 秒未见进展',w.auto_note.text())
        w.auto.confirmations+=1
        w.auto.recoveries+=1
        w.auto.last_recovery='自动摸切 · 我回了'
        w.poll_auto()
        self.assertFalse(self.latest()['stalled'])
        self.assertEqual(self.latest()['recovery_changes'],1)
        self.assertEqual(self.latest()['last_recovery'],'自动摸切 · 我回了')
        self.assertTrue(w.auto is not None and not w.auto.stopped.is_set())

    def test_f8_stops_even_when_armed(self):
        self.w.auto_btn.click()
        s=self.w.auto
        self.w.finish_btn.click()
        self.f8.return_value=0x8000
        self.w.poll_auto()
        self.assertTrue(s.stopped.is_set())
        self.assertIsNone(self.w.auto)
        self.assertFalse(self.latest()['enabled'])

    def test_room_change_requires_explicit_selection_and_same_host(self):
        w=self.w
        w.auto_btn.click()
        w.finish_btn.click()
        old=w.auto
        old.lobby.seen_title='铜之间四人东'
        w.poll_auto()
        self.assertEqual(self.latest()['room'],'银之间')
        self.assertTrue(self.latest()['room_mismatch'])
        self.assertIn('房间不符',w.auto_note.text())
        self.assertFalse(w.adopt_btn.isHidden())
        self.identity.return_value=(440,77,8.)
        w.adopt_btn.click()
        self.assertIs(old,w.auto)
        self.identity.return_value=self.host
        w.adopt_btn.click()
        self.assertTrue(old.stopped.is_set())
        self.assertTrue(w.auto.finish_after.is_set())
        self.assertFalse(w.auto.lobby.confirmed)
        self.assertEqual(self.latest()['room'],'铜之间')
        self.assertTrue(w.adopt_btn.isHidden())

    def test_throne_adoption_and_lower_tier_recovery(self):
        from lobby import Lobby
        g=self.install_guard()
        w=self.w
        w.auto_btn.click()
        w.auto.lobby.seen_title='王座之间四人东'
        w.poll_auto()
        w.adopt_btn.click()
        self.assertEqual(w.room.currentData(),'王座之间 · 四人东')
        self.assertEqual(g.args[-3:-1],('throne','east'))
        w.auto.lobby=Lobby('四人东','玉之间')
        w.auto.room_switch.switched=True
        w.poll_auto()
        self.assertEqual(g.args[-3:-1],('jade','east'))
        self.assertFalse(self.latest()['bronze_fallback'])
        w.auto.room_switch.blocked=True
        w.auto.room_switch.reason='铜之间暂不可用，已暂停匹配'
        w.poll_auto()
        self.assertFalse(w.auto or g.token or self.latest()['resume_allowed'])

    def test_unverified_table_changes_do_not_keep_automation_healthy(self):
        from engine import Board
        w=self.w
        w.auto_btn.click()
        w._progress_at-=96
        with patch.object(w,'update_info'),patch.object(w.panel,'show_board'):
            for left in (61,60):
                w.on_result(w.tag,'',Board(kyoku=1,left=left),{'error':''},'CPU')
        w.poll_auto()
        info=self.latest()
        self.assertTrue(info['last_board_change'])
        self.assertFalse(info['last_action_change'] or info['last_verified_discard'])
        self.assertTrue(info['stalled'])

    def test_explicit_open_is_single_and_does_not_start_play(self):
        self.w.host_btn.click()
        self.w.host_btn.click()
        self.complete_open()
        self.launch.assert_called_once()
        self.assertIsNone(self.w.auto)
        self.assertEqual(self.w.src,'暂停')

    def test_f8_while_starting_does_not_dispatch_late(self):
        self.identity.return_value=None
        self.w.auto_btn.click()
        self.assertTrue(self.w.start_when_ready)
        self.f8.return_value=0x8000
        self.w.poll_auto()
        self.identity.return_value=self.host
        self.complete_open()
        self.assertIsNone(self.w.auto)
        self.assertIsNone(self.w.reader.task[4])

    def test_auto_after_start_is_bound_to_new_identity(self):
        self.identity.return_value=None
        self.w.auto_btn.click()
        self.identity.return_value=self.host
        self.complete_open()
        self.assertEqual(self.w.auto.target,self.host)
        self.w.finish_btn.click()
        prior=self.w.auto
        self.identity.return_value=(321,204,6.)
        self.w.host_btn.click()
        self.complete_open()
        self.assertTrue(prior.stopped.is_set())
        self.assertFalse(self.latest()['enabled'])
        self.assertIn('更换',self.latest()['status'])

    def test_absent_window_resets_auto_but_background_does_not(self):
        self.w.auto_btn.click()
        self.parked.return_value=True
        self.w.check_age()
        self.assertEqual(self.w.bg_btn.text(),'显示牌桌')
        self.assertIsNotNone(self.w.auto)
        self.identity.return_value=None
        self.w.check_age()
        self.w.host_missing_since-=2
        self.alive.return_value=True
        self.w.check_age()
        self.assertIsNotNone(self.w.auto)
        self.alive.return_value=False
        self.w.check_age()
        self.assertIsNone(self.w.auto)
        self.assertFalse(self.latest()['enabled'])
        self.launch.assert_not_called()

    def test_delayed_callbacks_end_with_the_panel(self):
        other=Fixture()
        other.setAttribute(app.Qt.WA_DontShowOnScreen,True)
        other.reader.finish()
        other.copy_reset.start(210)
        self.assertTrue(other.placement.isActive())
        with patch.object(sys,'excepthook') as error:
            sip.delete(other)
            time.sleep(.30)
            self.qt.processEvents()
            error.assert_not_called()

    def test_launch_error_visible_and_can_retry(self):
        self.identity.return_value=None
        self.launch.side_effect=RuntimeError('启动超时')
        self.w.auto_btn.click()
        self.complete_open()
        self.assertIn('启动超时',self.w.auto_note.text())
        self.assertIsNone(self.w.auto)
        self.assertFalse(self.w.start_when_ready)
        self.launch.side_effect=None
        self.identity.return_value=self.host
        self.w.host_btn.click()
        self.complete_open()
        self.assertIsNone(self.w.auto)
        self.assertEqual(self.launch.call_count,2)


if __name__=='__main__':unittest.main()
