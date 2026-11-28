"""Conservative sender-side frame pacing for independent native video frames.

Local QUIC queue counters are congestion signals, not receiver delivery metrics.
No encoder restarts, codec changes, or intentional delays are introduced.
"""
import re
import threading
import time

_REPORT = re.compile(r'^VIDEO queued=(\d+) abandoned=(\d+) rtt_ms=(\d+) free_queue_bytes=(\d+)(?: receiver_gap_pct=(\d+))?$')


def parse_report(line):
    match = _REPORT.fullmatch(line.strip())
    if not match:
        return None
    values = tuple(int(x) for x in match.groups() if x is not None)
    return values if len(values) == 4 or values[4] <= 100 else None


class FramePacer:
    def __init__(self, fps, enabled=True):
        if not 1 <= fps <= 60:
            raise ValueError('Invalid frame rate')
        self.maximum = fps
        self.minimum = min(5, fps)
        self.enabled = enabled
        self.target = float(fps)
        self.previous = (0, 0)
        self.clean = 0
        self.last_send = None
        self.lock = threading.Lock()

    def observe(self, report):
        """Return changed target or None; called by the diagnostics reader."""
        queued, abandoned, _rtt, free = report[:4]
        receiver_gap = report[4] if len(report) == 5 else None
        with self.lock:
            if not self.enabled:
                return None
            old_q, old_a = self.previous
            self.previous = (queued, abandoned)
            if queued < old_q or abandoned < old_a:
                self.clean = 0
                return None
            total = queued - old_q + abandoned - old_a
            if total == 0:
                return None
            loss = (abandoned - old_a) / total
            old = self.target
            if loss >= .10 or free < 16 * 1024 or (receiver_gap is not None and receiver_gap >= 10):
                self.target = max(self.minimum, self.target * .75)
                self.clean = 0
            elif loss == 0 and free >= 64 * 1024 and receiver_gap in (None, 0):
                self.clean += 1
                if self.clean >= 3:
                    self.target = min(self.maximum, self.target + max(1, self.maximum * .10))
                    self.clean = 0
            else:
                self.clean = 0
            return self.target if self.target != old else None

    def admit(self, now=None):
        """Keep the latest capture if due; never sleep or accumulate frames."""
        if not self.enabled:
            return True
        now = time.monotonic() if now is None else now
        with self.lock:
            # At full rate the capture clock already governs cadence. Avoid
            # dropping half the frames because of small capture-clock jitter.
            if self.target >= self.maximum:
                self.last_send = now
                return True
            if self.last_send is None or now - self.last_send >= 1 / self.target:
                self.last_send = now
                return True
            return False
