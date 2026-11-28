import io
import shutil
import subprocess
import unittest
from media import MAX_FRAME, capture_args, frames

class MediaTests(unittest.TestCase):
    def test_platform_commands(self):
        self.assertIn('gdigrab', capture_args('screen', 30, 640, system='Windows'))
        self.assertIn('2:none', capture_args('screen', 30, 640, device='2', system='Darwin'))
        self.assertIn('x11grab', capture_args('screen', 30, 640, display=':0', system='Linux'))
    def test_invalid(self):
        for fps,width in [(0,640),(30,641),(61,640)]:
            with self.assertRaises(ValueError): capture_args('synthetic',fps,width)
        with self.assertRaises(ValueError): capture_args('screen',30,640,system='Darwin')
    def test_truncation_and_size(self):
        for data in [b'\xff\xd8abc',b'garbage',b'\xff\xd8'+b'x'*MAX_FRAME]:
            with self.assertRaises(ValueError): list(frames(io.BytesIO(data)))
    @unittest.skipUnless(shutil.which('ffmpeg'), 'FFmpeg required')
    def test_real_encode_decode(self):
        cmd=capture_args('synthetic',30,640)
        cmd[-3:-3]=['-frames:v','3']
        encoded=subprocess.run(cmd,capture_output=True,check=True,timeout=15).stdout
        images=list(frames(io.BytesIO(encoded)))
        self.assertEqual(len(images),3)
        result=subprocess.run(['ffmpeg','-v','error','-f','mjpeg','-i','pipe:0','-f','rawvideo','-pix_fmt','rgb24','pipe:1'],input=encoded,capture_output=True,check=True,timeout=15)
        self.assertEqual(len(result.stdout),640*360*3*3)

if __name__=='__main__': unittest.main()
