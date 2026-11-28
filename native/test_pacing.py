import unittest
from pacing import FramePacer, parse_report


class PacingTests(unittest.TestCase):
    def test_parser(self):
        self.assertEqual(parse_report('VIDEO queued=20 abandoned=3 rtt_ms=41 free_queue_bytes=12000'), (20, 3, 41, 12000))
        for line in ('PAIRING TOKEN private', 'VIDEO queued=-1 abandoned=0 rtt_ms=1 free_queue_bytes=0', 'VIDEO queued=1'):
            self.assertIsNone(parse_report(line))

    def test_receiver_gap(self):
        line = 'VIDEO queued=100 abandoned=0 rtt_ms=40 free_queue_bytes=100000 receiver_gap_pct=25'
        report = parse_report(line)
        self.assertEqual(report, (100, 0, 40, 100000, 25))
        self.assertIsNone(parse_report(line.replace('25', '101')))
        p = FramePacer(60)
        self.assertEqual(p.observe(report), 45)
        for i in range(1, 5):
            self.assertIsNone(p.observe((100+i*10, 0, 40, 100000, 5)))
        self.assertEqual(p.target, 45)

    def test_decrease_and_slow_recovery(self):
        p = FramePacer(60)
        self.assertEqual(p.observe((90, 10, 40, 100000)), 45)
        self.assertEqual(p.observe((100, 10, 40, 8000)), 33.75)
        self.assertIsNone(p.observe((120, 10, 40, 100000)))
        self.assertIsNone(p.observe((140, 10, 40, 100000)))
        self.assertEqual(p.observe((160, 10, 40, 100000)), 39.75)
        for i in range(100):
            p.observe((160 + i, 11 + i, 40, 0))
        self.assertEqual(p.target, 5)

    def test_no_recovery_on_idle_or_counter_reset(self):
        p = FramePacer(30)
        p.observe((10, 10, 5, 0))
        for _ in range(10):
            self.assertIsNone(p.observe((10, 10, 5, 131072)))
        self.assertIsNone(p.observe((0, 0, 5, 131072)))
        self.assertEqual(p.target, 22.5)

    def test_admission_and_fixed_rate(self):
        p = FramePacer(30)
        self.assertTrue(p.admit(1))
        self.assertTrue(p.admit(1.001))
        p.observe((10, 10, 40, 0))
        self.assertFalse(p.admit(1.02))
        self.assertTrue(p.admit(1.05))
        self.assertFalse(p.admit(1.051))
        fixed = FramePacer(30, enabled=False)
        self.assertIsNone(fixed.observe((0, 100, 100, 0)))
        self.assertTrue(fixed.admit(1))
        self.assertTrue(fixed.admit(1))

    def test_low_requested_rate(self):
        p = FramePacer(2)
        self.assertIsNone(p.observe((0, 10, 20, 0)))
        self.assertEqual(p.target, 2)


if __name__ == '__main__':
    unittest.main()
