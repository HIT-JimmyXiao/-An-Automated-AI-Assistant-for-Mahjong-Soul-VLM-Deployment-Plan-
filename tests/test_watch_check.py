"""One-shot watchdog checks, with no real windows, processes or journal writes."""
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, Mock, patch

import watch_check as watch


class RequestFormat(TestCase):
    def test_panel_accepts_only_the_same_stale_generation(self):
        with patch.object(watch, 'LIVE', MagicMock()) as folder, \
             patch.object(watch.os, 'replace') as replace, \
             patch.object(watch.time, 'time', return_value=3000.), \
             patch.object(watch.sg, 'wall_clock', return_value=3001.), \
             patch.object(watch.sg, 'Path', return_value=folder):
            path=folder/'watch_request.json'
            tmp=path.with_suffix.return_value
            state=dict(panel_pid=123,panel_created=2000.,verified_progress_epoch=2500.,
                       logon_id='private',target=[1,2,3])
            watch.request(state)
            replace.assert_called_once_with(tmp,path)
            raw=tmp.write_text.call_args.args[0]
            self.assertEqual(json.loads(raw),dict(panel_pid=123,panel_created=2000.,
                                                  verified_progress_epoch=2500.,requested_at=3000.))
            path.stat.return_value.st_size=len(raw)
            path.read_text.return_value=raw
            self.assertFalse(watch.sg.take_request(folder,123,2000.,3000.))
            self.assertTrue(watch.sg.take_request(folder,123,2000.,2500.))


class WatchCheck(TestCase):
    def setUp(self):
        self.s = dict(enabled=True, resume_allowed=True, finish_after=False, restarting=False,
                      panel_pid=111, panel_created=2000., watchdog_pid=112, logon_id='current',
                      target=[135,113,1990.], heartbeat_epoch=2999, verified_progress_epoch=2500.,
                      background=True, language='en', cpu=False, room='铜之间', mode='四人东')
        self.keys = Mock(return_value=0)
        self.mock(watch, 'ctypes', SimpleNamespace(windll=SimpleNamespace(
            user32=SimpleNamespace(GetAsyncKeyState=self.keys))))
        self.mock(watch, 'time', SimpleNamespace(time=lambda:3000.,monotonic=lambda:1000.,sleep=Mock()))
        self.mock(watch.psutil, 'boot_time', Mock(return_value=1000.))
        self.mock(watch, 'logon_id', Mock(return_value='current'))
        self.mock(watch, 'snapshot', Mock(side_effect=lambda: self.s.copy()))
        self.mock(watch, 'present', Mock(return_value=True))
        self.mock(watch.table_link, 'table_id', Mock(return_value=tuple(self.s['target'])))
        self.mock(watch.table_link, '_host_exists', Mock(return_value=False))
        self.page = bytearray(watch.sg._RECORD.size)
        self.mock(watch.sg, 'channel', Mock())
        watch.sg.channel.return_value.__enter__ = Mock(return_value=self.page)
        watch.sg.channel.return_value.__exit__ = Mock(return_value=False)
        self.mock(watch.sg, 'supervise', Mock())
        self.mock(watch, 'request', Mock())
        env = patch.dict(watch.os.environ,{})
        env.start()
        self.addCleanup(env.stop)

    def mock(self, obj, name, value):
        p = patch.object(obj,name,value)
        p.start()
        self.addCleanup(p.stop)

    def test_default_never_writes_or_relaunches(self):
        self.assertEqual(watch.check()['status'],'no_progress')
        watch.request.assert_not_called()
        watch.sg.channel.assert_not_called()

    def test_explicit_stop_and_progress_always_win(self):
        for fields, outcome in [
                ({'resume_allowed':False},'inactive'), ({'finish_after':True},'inactive'),
                ({'break_pending':True},'resting'), ({'resting':True},'resting'),
                ({'room':'王座之间','mode':'四人南'},'invalid_state'),
                ({'enabled':False},'inactive'), ({'logon_id':'changed'},'different_login'),
                ({'restarting':True},'handoff'), ({'target':None},'invalid_state'),
                ({'room':'unknown'},'invalid_state'), ({'panel_created':2900.},'starting'),
                ({'panel_created':900.},'invalid_time'),
                ({'verified_progress_epoch':2701.},'recent_progress'),
                ({'verified_progress_epoch':float('nan')},'invalid_state')]:
            with self.subTest(fields=fields), patch.dict(self.s,fields):
                self.assertEqual(watch.check(True)['status'],outcome)
        self.keys.return_value = 0x8000
        self.assertEqual(watch.check(True)['status'],'stop_key')
        watch.present.assert_not_called()
        watch.request.assert_not_called()
        watch.sg.channel.assert_not_called()

    def test_request_only_for_current_panel(self):
        self.s.update(verified_progress_epoch=2700.,stalled=False)
        self.assertEqual(watch.check(True)['status'],'restart_requested')
        watch.request.assert_called_once_with(self.s)
        watch.sg.channel.assert_not_called()

    def test_intervening_recovery_or_stop_prevents_request(self):
        for change in ({'resume_allowed':False},{'verified_progress_epoch':2999.},
                       {'watchdog_pid':140}, {'panel_created':2010.}, {'room':'银之间'}):
            watch.snapshot.side_effect=[self.s,dict(self.s,**change)]
            self.assertEqual(watch.check(True)['status'],'state_changed')
        watch.request.assert_not_called()
        watch.sg.channel.assert_not_called()

    def test_hung_or_dead_panel_defers_to_bound_guard(self):
        self.s.update(heartbeat_epoch=2800.)
        self.assertEqual(watch.check(True)['status'],'existing_guard')
        watch.request.assert_called_once()
        watch.request.reset_mock()
        watch.present.side_effect=lambda pid,*args:pid==112
        out=watch.check(True)
        self.assertEqual(out['status'],'existing_guard')
        self.assertEqual(out['wait_s'],watch.sg.TIMEOUT-500+watch.sg.GRACE)
        watch.request.assert_not_called()
        watch.sg.channel.assert_not_called()

    def test_different_host_or_generation_never_relaunches(self):
        watch.table_link.table_id.return_value=(135,113,1991.)
        with self.assertRaises(RuntimeError):
            watch.check(True)
        watch.table_link.table_id.return_value=None
        watch.present.return_value=False
        self.page[0]=1
        self.assertEqual(watch.check(True)['status'],'state_changed')
        self.page[0]=0
        watch.table_link._host_exists.return_value=True
        self.assertEqual(watch.check(True)['status'],'table_transition')
        watch.sg.supervise.assert_not_called()

    def test_missing_panel_and_worker_use_one_existing_handoff(self):
        watch.present.return_value=False
        def resume(page, token, panel, target, room, mode, cpu):
            self.assertEqual(watch.sg._RECORD.unpack(page),(token,1000.,True,True,True))
            self.assertEqual((panel,target),((111,2000.),(135,113,1990.)))
            self.assertEqual((room,mode,cpu),('bronze','east',False))
            self.s.update(panel_pid=201,panel_created=3000.)
        watch.sg.supervise.side_effect=resume
        self.assertEqual(watch.check(True)['status'],'restart_started')
        watch.sg.supervise.assert_called_once()
        watch.request.assert_not_called()

    def test_unconfirmed_launch_never_claims_success(self):
        watch.present.return_value=False
        self.assertEqual(watch.check(True)['status'],'restart_unconfirmed')
        watch.sg.supervise.assert_called_once()

    def test_missing_table_while_opening(self):
        self.s.update(enabled=False,watchdog_waiting=True,target=None)
        watch.table_link.table_id.return_value=None
        self.assertEqual(watch.check(True)['status'],'restart_requested')
