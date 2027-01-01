"""No OS or wall-clock dependencies."""
import unittest
from types import SimpleNamespace as NS
from play_cycle import PlayClock, OPTIONS, REST_SECONDS


class PlayClockTest(unittest.TestCase):
    def test_count_only_recent_confirmed_play_once(self):
        c=PlayClock()
        s=NS(last_board_at=20, lobby=NS(confirmed=True))
        for stamp in (20,21,21,24,60,61):
            s.last_board_at=stamp
            c.observe(s,stamp+.1)
        self.assertEqual(c.seconds,5)
        s.lobby.confirmed=False
        c.observe(s,62)
        s.lobby.confirmed=True
        s.last_board_at=64
        c.observe(s,64)
        c.observe(s,75)
        c.observe(None,80)
        self.assertEqual(c.seconds,5)
        self.assertEqual(c.remaining(),'6:00')

    def test_resume_then_complete_and_reset(self):
        self.assertEqual(REST_SECONDS,3600)
        for h in (6,8):
            c=PlayClock()
            state=dict(play_seconds=h*3600-1,break_hours=h)
            c.restore(state)
            self.assertEqual(c.remaining(),'0:01')
            s=NS(last_board_at=20,lobby=NS(confirmed=True))
            c.observe(s,20)
            self.assertFalse(c.due)
            s.last_board_at+=1
            c.observe(s,21)
            self.assertTrue(c.due)
            c.restore(dict(state,resting=True))
            self.assertEqual(c.seconds,0)
            self.assertEqual(c.hours,h)
            self.assertFalse(c.due)
        c.restore(dict(play_seconds=float('nan'),break_hours=0))
        self.assertFalse(c.due)
        self.assertEqual(c.seconds,0)
        with self.assertRaises(ValueError):PlayClock(9)

    def test_only_east_for_new_rooms(self):
        self.assertEqual([r for r,m in OPTIONS if m=='四人南'],['银之间','铜之间'])
        self.assertEqual({r for r,m in OPTIONS if m=='四人东'},
                         {'银之间','铜之间','金之间','玉之间','王座之间'})
