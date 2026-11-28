import io
import shutil
import subprocess
import unittest
import threading
from types import SimpleNamespace
from decode_pipeline import Latest,candidates,choose,stream
from viewer import ppm_frames,map_pointer,fit_rect,decode_command
from codec import encoder_command
from media import capture_args

class ViewerTests(unittest.TestCase):
    def test_ppm(self):
        sample=b'P6\n2 1\n255\n'+bytes(range(6))
        self.assertEqual(list(ppm_frames(io.BytesIO(sample*2))),[(2,1,bytes(range(6)))]*2)
        for bad in (b'P6\n99999 1\n255\n',b'P6\n2 1\n255\nx',b'P3\n'):
            with self.assertRaises((EOFError,ValueError)):list(ppm_frames(io.BytesIO(bad)))
    def test_decoder_selection_and_bounded_queue(self):
        self.assertEqual(candidates('auto-safe','h264','Darwin'),('videotoolbox','no'))
        self.assertEqual(candidates('nvdec','h264','Windows'),('cuda','no'))
        self.assertEqual(candidates('auto-safe','mjpeg','Windows'),('no',))
        attempts=[]
        def probe(name,*args):attempts.append(name);return name=='cuda'
        self.assertEqual(choose('auto-safe','h264',b'x',320,240,probe,'Windows'),'cuda')
        self.assertEqual(attempts,['d3d11va','cuda'])
        self.assertEqual(choose('nvdec','h264',b'x',320,240,lambda *a:False),'no')
        q=Latest();q.put(b'old');q.put(b'new');self.assertEqual(q.get(),b'new');self.assertEqual(q.dropped,1)
        with self.assertRaises(ValueError):decode_command('h264',backend='unsafe')
        cmd=decode_command('h264',backend='cuda');self.assertLess(cmd.index('-hwaccel'),cmd.index('-i'))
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

    @unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg required')
    def test_bounded_pipeline_real_software_decode(self):
        import struct
        cmd=encoder_command(capture_args('synthetic',30,320),'mjpeg',1500)
        cmd[-3:-3]=['-frames:v','1']
        raw=subprocess.run(cmd,check=True,capture_output=True,timeout=15).stdout
        framed=struct.pack('>I',len(raw))+raw
        published=[];backends=[]
        stream(SimpleNamespace(stdout=io.BytesIO(framed*12)),published.append,threading.Event(),request='no',max_width=320,max_height=240,on_backend=backends.append)
        self.assertEqual(backends,['no'])
        self.assertGreaterEqual(len(published),1)
        self.assertTrue(all(w<=320 and h<=240 and len(rgb)==w*h*3 for w,h,rgb in published))

if __name__=='__main__':unittest.main()
