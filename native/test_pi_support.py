import unittest
from decode_pipeline import candidates
from viewer import decode_command
from pi_support import DECODE_LIMITS
class PiTests(unittest.TestCase):
    def test_arm_decoder_selection(self):
        self.assertEqual(candidates('auto-safe','h264','Linux','aarch64'),('v4l2m2m','no'))
        self.assertEqual(candidates('auto-safe','mjpeg','Linux','aarch64'),('no',))
        self.assertEqual(candidates('no','h264','Linux','aarch64'),('no',))
        self.assertNotIn('v4l2m2m',candidates('auto-safe','h264','Linux','x86_64'))
    def test_v4l2_decoder_and_bounds(self):
        cmd=decode_command('h264',*DECODE_LIMITS['720p'],'v4l2m2m')
        self.assertIn('h264_v4l2m2m',cmd)
        self.assertLess(cmd.index('h264_v4l2m2m'),cmd.index('-i'))
        self.assertNotIn('-hwaccel',cmd)
        with self.assertRaises(ValueError):decode_command('mjpeg',640,360,'v4l2m2m')
    def test_scaling_caps(self):
        cmd=decode_command('h264',640,360)
        self.assertIn('640',cmd[cmd.index('-vf')+1])
        self.assertIn('360',cmd[cmd.index('-vf')+1])
if __name__=='__main__':unittest.main()
