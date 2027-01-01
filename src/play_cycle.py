"""Play time counts confirmed table observations, never time spent in menus."""
import math

INTERVALS = (6, 8, 0)
REST_SECONDS = 60 * 60
ROOMS = {'银之间':'silver', '铜之间':'bronze', '金之间':'gold',
         '玉之间':'jade', '王座之间':'throne'}
MODES = {'四人东':'east', '四人南':'south'}
OPTIONS = tuple((room, mode) for room in ROOMS for mode in MODES
                if mode == '四人东' or room in ('铜之间','银之间'))


class PlayClock:
    """A new manual session starts a cycle. Watchdog handoffs retain it."""
    def __init__(self, hours=6):
        if hours not in INTERVALS:
            raise ValueError('invalid break interval')
        self.hours = hours
        self.reset()

    def reset(self):
        self.seconds = 0.
        self.last = None
        self.pending = False

    def restore(self, status):
        # Only called on a live, authenticated handoff. The status snapshot
        # supplies elapsed time, never permission to initiate a session.
        self.reset()
        hours = status.get('break_hours')
        if type(hours) is int and hours in INTERVALS:
            self.hours = hours
        value = status.get('play_seconds')
        if (not status.get('resting') and type(value) in (float, int)
                and 0 <= value <= max(INTERVALS)*3600 and math.isfinite(value)):
            self.seconds = value

    def observe(self, session, now):
        if not self.hours or session is None or not session.lobby.confirmed:
            self.last = None
            return
        stamp = session.last_board_at
        if not 0 <= now - stamp < 5:
            self.last = None
            return
        if self.last is not None and 0 < stamp - self.last <= 5:
            self.seconds = min(self.hours*3600, self.seconds + stamp - self.last)
        self.last = stamp

    @property
    def due(self):
        return self.hours > 0 and self.seconds >= self.hours * 3600

    def remaining(self):
        minutes = math.ceil(max(0, self.hours*3600-self.seconds) / 60)
        return f'{minutes//60}:{minutes%60:02d}'
