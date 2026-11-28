"""Hysteretic, bounded quality ladder for independent-frame streams."""
from dataclasses import dataclass
from threading import Lock


@dataclass(frozen=True)
class Profile:
    width: int
    kbps: int
    fps: int


def ladder(width, kbps, fps):
    if not (160 <= width <= 1920 and width % 2 == 0 and
            250 <= kbps <= 100000 and 1 <= fps <= 60):
        raise ValueError('Invalid quality limits')
    profiles = []
    for scale, rate, cadence in ((1, 1, 1), (.8, .65, 1), (.6, .4, .8), (.4, .2, .6)):
        p = Profile(max(160, int(width * scale) // 2 * 2),
                    max(250, int(kbps * rate)), max(min(5, fps), int(fps * cadence)))
        if p not in profiles:
            profiles.append(p)
    return tuple(profiles)


class QualityController:
    """Switch one rung after sustained pressure; recover much more slowly."""
    def __init__(self, profiles):
        if not profiles:
            raise ValueError('Empty quality ladder')
        self.profiles = tuple(profiles)
        self.index = 0
        self.previous = (0, 0)
        self.bad = self.good = 0
        self.lock = Lock()

    def current(self):
        with self.lock:
            return self.profiles[self.index]

    def observe(self, report):
        queued, abandoned, _rtt, free = report[:4]
        receiver_gap = report[4] if len(report) == 5 else None
        with self.lock:
            q, a = self.previous
            self.previous = (queued, abandoned)
            if queued < q or abandoned < a:
                self.bad = self.good = 0
                return
            total = queued - q + abandoned - a
            if not total:
                return
            fraction = (abandoned - a) / total
            if fraction >= .1 or free < 16 * 1024 or (receiver_gap is not None and receiver_gap >= 10):
                self.bad += 1
                self.good = 0
                if self.bad >= 2:
                    self.index = min(self.index + 1, len(self.profiles) - 1)
                    self.bad = 0
            elif fraction == 0 and free >= 64 * 1024 and receiver_gap in (None, 0):
                self.good += 1
                self.bad = 0
                if self.good >= 5:
                    self.index = max(0, self.index - 1)
                    self.good = 0
            else:
                self.bad = self.good = 0
