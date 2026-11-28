import io
import shutil
import subprocess
import unittest

from quality import ladder, QualityController
from codec import encoder_command, h264_units
from media import capture_args
from viewer import decode_command, ppm_frames


class QualityTests(unittest.TestCase):
    def test_ladder_bounds(self):
        profiles = ladder(1920, 6000, 60)
        self.assertEqual((profiles[0].width, profiles[0].kbps, profiles[0].fps), (1920, 6000, 60))
        self.assertEqual((profiles[-1].width, profiles[-1].kbps, profiles[-1].fps), (768, 1200, 36))
        self.assertEqual(len(ladder(160, 250, 1)), 1)
        with self.assertRaises(ValueError):
            ladder(641, 2000, 30)

    def test_hysteresis_and_recovery(self):
        profiles = ladder(1280, 4000, 30)
        c = QualityController(profiles)
        c.observe((5, 5, 40, 0))
        self.assertEqual(c.current(), profiles[0])
        c.observe((10, 10, 40, 0))
        self.assertEqual(c.current(), profiles[1])
        for i in range(1, 5):
            c.observe((10 + 10*i, 10, 40, 100000))
            self.assertEqual(c.current(), profiles[1])
        c.observe((60, 10, 40, 100000))
        self.assertEqual(c.current(), profiles[0])

    def test_receiver_gap_drives_quality_even_with_empty_send_queue(self):
        profiles = ladder(640, 3000, 30)
        c = QualityController(profiles)
        c.observe((100, 0, 40, 100000, 20))
        c.observe((200, 0, 40, 100000, 20))
        self.assertEqual(c.current(), profiles[1])
        for i in range(1, 8):
            c.observe((200+i*10, 0, 40, 100000, 3))
        self.assertEqual(c.current(), profiles[1])

    def test_idle_reset_and_floor(self):
        profiles = ladder(640, 3000, 30)
        c = QualityController(profiles)
        for i in range(1, 30):
            c.observe((i, i, 40, 0))
        self.assertEqual(c.current(), profiles[-1])
        for _ in range(20):
            c.observe((29, 29, 40, 100000))
        self.assertEqual(c.current(), profiles[-1])
        c.observe((0, 0, 40, 100000))
        self.assertEqual(c.current(), profiles[-1])

    @unittest.skipUnless(shutil.which('ffmpeg'), 'FFmpeg required')
    def test_independent_frames_across_quality_switch(self):
        parts = []
        for profile in (ladder(640, 3000, 30)[0], ladder(640, 3000, 30)[-1]):
            cmd = encoder_command(capture_args('synthetic', profile.fps, profile.width),
                                  'libx264', profile.kbps)
            cmd[-3:-3] = ['-frames:v', '4']
            raw = subprocess.run(cmd, check=True, capture_output=True, timeout=15).stdout
            units = list(h264_units(io.BytesIO(raw)))
            self.assertEqual(len(units), 4)
            parts.append(raw)
            decoded = subprocess.run(['ffmpeg','-v','error','-xerror','-f','h264','-i','pipe:0',
                                      '-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','pipe:1'],
                                     input=units[0], check=True, capture_output=True, timeout=15)
            self.assertGreater(len(decoded.stdout), 0)
        result = subprocess.run(decode_command('h264'), input=b''.join(parts),
                                check=True, capture_output=True, timeout=15)
        images = list(ppm_frames(io.BytesIO(result.stdout)))
        self.assertGreaterEqual(len(images), 6)


if __name__ == '__main__':
    unittest.main()
