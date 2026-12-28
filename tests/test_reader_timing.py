"""Synchronous, isolated Reader tests. No window, model, real time or input."""
from copy import deepcopy
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

import numpy as np

import reader
from autoplay import Session
from engine import Board, parse


def own(draw='4s',y=405):
    b=Board(hand=parse('123456m789p45s33z'+draw),left=52,kyoku=1,indicators=['3z'])
    b._own_turn=True
    b._buttons={}
    b._raw_buttons={}
    b._prompt=False
    b._hand_points=[(20+30*i,y) for i in range(14)]
    return b


class ReaderTiming(unittest.TestCase):
    def setUp(self):
        self.worker=reader.Reader()
        self.results=[]
        self.worker.result.connect(lambda *args:self.results.append(args))
        self.now=100.
        self.elapsed=[]
        self.frames=[]
        self.sent=[]
        self.image=np.zeros((500,940,3),np.uint8)
        self.log=Mock()
        self.auto=Session('四人东',self.log)
        self.auto.verified_at=self.now
        self.capture=SimpleNamespace(hwnd=11,rect=(0,0,940,500),web=True,
                                     frame=self.frame,close=Mock())
        self.model=SimpleNamespace(read=self.read,device='test')
        self.analyze=Mock(side_effect=self.analysis)
        self.worker.event=SimpleNamespace(clear=lambda:None,set=lambda:None,wait=self.wait)
        self.root=MagicMock()
        self.tracker=reader.Tracker()
        self.analysis_delay=.060
        self.read_count=0
        for p in (patch('reader.Capture',return_value=self.capture),
                  patch('reader.Model',return_value=self.model),
                  patch('reader.Tracker',return_value=self.tracker),
                  patch('reader.analyze',self.analyze), patch('gpu_tree.enable'),
                  patch('reader.ROOT',self.root),
                  patch('reader.time',SimpleNamespace(monotonic=lambda:self.now)),
                  patch('autoplay.monotonic',side_effect=lambda:self.now),
                  patch('autoplay.client_id',return_value=(11,42,3)),
                  patch('autoplay.send_local',side_effect=self.tap),
                  patch('table_targets.prompt_fallback',return_value=('',None)),
                  patch.object(type(self.auto.lobby),'confirmed',True),
                  patch.object(self.auto,'fast_win',return_value=False),
                  patch.object(self.auto,'followup',return_value=False),
                  patch.object(self.auto,'menu')):
            p.start()
            self.addCleanup(p.stop)

    def frame(self):
        self.now+=.010
        return self.image

    def read(self,*args,**kwargs):
        self.now+=.020
        self.read_count+=1
        b=self.frames.pop(0)
        if isinstance(b,Exception):raise b
        return deepcopy(b)

    def analysis(self,b,style):
        self.now+=self.analysis_delay
        return dict(error='',options=[dict(action='切牌',label='切4索',discard='4s')])

    def tap(self,hwnd,point,size):
        self.sent.append((self.read_count,self.now,point))
        return True

    def wait(self,seconds=None):
        self.assertIsNotNone(seconds)
        self.elapsed.append(seconds)
        self.now+=seconds
        if not self.frames or len(self.elapsed)>50:self.worker.finish()

    def play(self,frames,automatic=True):
        self.frames=list(frames)
        self.worker.send('实时',None,'攻守期望',self.auto if automatic else None)
        self.worker.run()
        self.capture.close.assert_called_once()
        self.assertFalse(self.root.mock_calls,self.root.mock_calls)
        self.assertFalse(self.frames)

    def test_two_frames_plus_independent_frame_at_send(self):
        with patch.object(self.capture,'frame',wraps=self.frame) as capture:
            self.play([own(),own()])
        # Initial setup frame, model-ready first frame, second frame and
        # independent final check against the current local client surface.
        self.assertEqual(capture.call_count,4)
        self.assertEqual([f for f,_,_ in self.sent],[2])
        self.analyze.assert_called_once()
        self.assertEqual(sum(bool(r[3]) for r in self.results),1)
        timing=self.log.sent.call_args.args[1]['timing']
        self.assertEqual(timing['capture_ms'],10)
        self.assertEqual(timing['read_ms'],20)
        self.assertEqual(timing['source_analysis_ms'],60)
        self.assertEqual(timing['analysis_ms'],0.)
        self.assertTrue(timing['cache_hit'])
        self.assertEqual(timing['frame_ms'],30)
        self.assertGreater(timing['stable_ms'],timing['frame_ms'])

    def test_dialog_precedes_tiles_and_interrupts_preview(self):
        # Even a perfectly visible hand must wait for two new observations.
        with patch.object(self.auto, 'recover', side_effect=[False, True, False, False]):
            self.play([own(), own(), own()])
        self.assertEqual(self.read_count, 3)
        self.assertEqual([f for f,_,_ in self.sent], [3])
        self.assertEqual(self.auto.fast_win.call_count, 3)
        self.assertEqual(self.auto.followup.call_count, 3)
        self.assertEqual(self.analyze.call_count, 2)

    def test_manual_mode_has_no_recovery_input(self):
        with patch('autoplay.recovery.modal_shape',return_value=True), \
                patch('autoplay.recovery.detect') as detect:
            self.play([own(), own()],automatic=False)
        self.assertFalse(self.sent)
        detect.assert_not_called()

    def test_preview_does_not_commit_or_modify_result(self):
        b=own()
        b.rivers[2]=['2z']
        self.play([b])
        self.assertIsNone(self.tracker.prev)
        self.assertTrue(self.analyze.called)
        self.assertFalse(self.sent)
        self.assertFalse(self.log.sent.called)
        self.assertFalse(self.log.observed.called)
        self.assertEqual(self.results[-1][2].history[2],[])
        self.assertEqual(self.analyze.call_args.args[0].history[2],[('2z',False)])

    def test_new_hand_or_coordinates_replace_the_preview(self):
        self.play([own('3p'),own(),own(y=345),own(y=345)])
        self.assertEqual([f for f,_,_ in self.sent],[4])
        self.assertEqual(self.sent[0][2][1],345)
        self.assertEqual(self.analyze.call_count,2)

    def test_animation_needs_new_pair(self):
        self.play([own(),reader.WaitForTable('动画'),own(),own()])
        self.assertEqual([f for f,_,_ in self.sent],[4])

    def test_host_replacement_cannot_use_the_prior_frame(self):
        def capture():
            self.capture.client_key=(11,42,3. if self.read_count==0 else 4.)
            return self.frame()
        self.capture.frame=capture
        self.play([own(),own(),own()])
        self.assertEqual([f for f,_,_ in self.sent],[3])
        self.assertEqual(self.analyze.call_count,2)

    def test_retry_verifies_raised_tile_on_an_independent_read(self):
        self.play([own(),own()]+[own(y=345) for _ in range(5)])
        self.assertEqual(len(self.sent),2)
        first,second=self.sent
        self.assertGreaterEqual(second[1]-first[1],.35)
        self.assertLess(second[1]-first[1],.60)
        self.assertEqual([first[2][1],second[2][1]],[405,345])
        self.assertEqual(self.log.sent.call_args.args[4],1)

    def test_retry_cancels_if_draw_changes_at_independent_check(self):
        self.play([own(),own()]+[own(y=345) for _ in range(4)]+[own('6s',345)])
        self.assertEqual(len(self.sent),1)
        self.assertIsNone(self.auto.pair)

    def test_slow_preview_cannot_arm_a_click(self):
        self.analysis_delay=2.1
        self.play([own(),own(),own()])
        self.assertEqual([f for f,_,_ in self.sent],[3])

    def test_skip_needs_grace_and_two_new_frames(self):
        self.auto.skip_visible=True
        self.play([own() for _ in range(8)])
        self.assertEqual(len(self.sent),1)
        self.assertGreaterEqual(self.sent[0][1],self.auto.settle_until+.1)

    def test_fast_win_and_riichi_followup_precede_read(self):
        self.auto.fast_win.side_effect=[True,False,False]
        self.auto.followup.side_effect=[True,False]
        self.play([own()])
        self.assertEqual(self.elapsed[:2],[.10,.15])
        self.assertEqual(self.read_count,1)
        self.assertFalse(self.sent)

    def test_manual_mode_does_not_analyze_first_frame(self):
        self.play([own()],automatic=False)
        self.analyze.assert_not_called()
        self.assertEqual(self.elapsed,[.12])

    def test_idle_and_short_retry_budget(self):
        self.assertAlmostEqual(reader._delay(None,0,10,10),.58)
        self.assertAlmostEqual(reader._delay(self.auto,0,10,10),.23)
        self.auto.awaiting=('切4索',10.)
        self.assertLess(reader._delay(self.auto,0,10,10),.14)
        self.assertGreater(reader._delay(self.auto,0,10,10),.063)
        self.assertAlmostEqual(reader._delay(self.auto,0,11,11),.23)
        self.assertAlmostEqual(reader._delay(self.auto,1,11,11),2.)

    def test_finish_between_loop_check_and_clear_cannot_strand_reader(self):
        self.worker.event.clear=self.worker.finish
        self.worker.event.wait=Mock(side_effect=AssertionError('blocked after finish'))
        self.worker.run()
        self.worker.event.wait.assert_not_called()

    def test_stop_during_analysis_suppresses_dispatch(self):
        def stop(b,style):
            self.worker.finish()
            return self.analysis(b,style)
        self.analyze.side_effect=stop
        self.play([own()])
        self.assertTrue(self.auto.stopped.is_set())
        self.assertIsNone(self.auto.pair)
        self.assertFalse(self.sent)


if __name__=='__main__':
    unittest.main()
