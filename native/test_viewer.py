import io
import shutil
import subprocess
import unittest
from viewer import ppm_frames,map_pointer,fit_rect,decode_command
from codec import encoder_command
from media import capture_args

class ViewerTests(unittest.TestCase):
    def test_ppm(self):
        sample=b'P6\n2 1\n255\n'+bytes(range(6))
        self.assertEqual(list(ppm_frames(io.BytesIO(sample*2))),[(2,1,bytes(range(6)))]*2)
        for bad in (b'P6\n99999 1\n255\n',b'P6\n2 1\n255\nx',b'P3\n'):
            with self.assertRaises((EOFError,ValueError)):list(ppm_frames(io.BytesIO(bad)))
    def test_pointer(self):
        rect=fit_rect(1000,650,960,540)
        self.assertEqual(rect,(20,55,960,540))
        self.assertEqual(map_pointer(20,55,rect),(0,0))
        self.assertEqual(map_pointer(979,594,rect),(65535,65535))
        self.assertIsNone(map_pointer(19,55,rect))
        self.assertIsNone(map_pointer(980,594,rect))
    @unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg required')
    def test_real_decode(self):
        for enc,fmt in [('libx264','h264'),('mjpeg','mjpeg')]:
            cmd=encoder_command(capture_args('synthetic',30,320),enc,1500)
            cmd[-3:-3]=['-frames:v','4']
            raw=subprocess.run(cmd,check=True,capture_output=True,timeout=15).stdout
            result=subprocess.run(decode_command(fmt),input=raw,check=True,capture_output=True,timeout=15)
            decoded=list(ppm_frames(io.BytesIO(result.stdout)))
            self.assertEqual(len(decoded),4)
            self.assertTrue(all(w<=960 and h<=540 and len(rgb)==w*h*3 for w,h,rgb in decoded))

if __name__=='__main__':unittest.main()
