import pathlib
import tempfile
import shutil
import subprocess
import unittest
from render import command,choose,Mailbox
from codec import encoder_command
from media import capture_args

class RenderTests(unittest.TestCase):
    def test_backend_selection_and_validation(self):
        self.assertEqual(choose('auto',lambda x:x=='mpv'),'gpu')
        self.assertEqual(choose('auto',lambda x:x=='ffplay'),'legacy')
        with self.assertRaises(RuntimeError):choose('gpu',lambda x:False)
        for fmt in ['h264','mjpeg']:
            cmd=command('gpu',fmt,60,'d3d11va',True)
            self.assertIn('--hwdec=d3d11va',cmd)
            self.assertIn('--vo=gpu',cmd)
            self.assertIn('--fullscreen',cmd)
            self.assertIn('--hwdec-software-fallback=yes',cmd)
            self.assertIn('--demuxer-lavf-format='+fmt,cmd)
            self.assertIn('--hwdec=no',command('software',fmt))
        with self.assertRaises(ValueError):command('gpu','unknown')
        with self.assertRaises(ValueError):command('gpu','h264',hwdec='invalid')
    def test_latest_frame_is_bounded(self):
        m=Mailbox()
        for i in range(100):m.put(bytes([i]))
        self.assertEqual(m.q.qsize(),1)
        self.assertEqual(m.get(.1),bytes([99]));self.assertEqual(m.dropped,99)
    def test_real_mpv_headless_decode(self):
        self.assertTrue(shutil.which('mpv'),'CI must install mpv')
        for encoder,fmt in [('libx264','h264'),('mjpeg','mjpeg')]:
            cmd=encoder_command(capture_args('synthetic',30,320),encoder,1500)
            cmd[-3:-3]=['-frames:v','4']
            raw=subprocess.run(cmd,check=True,capture_output=True,timeout=15).stdout
            cmd=command('software',fmt,30,headless=True)
            with tempfile.TemporaryDirectory() as td:
                cmd=[x for x in cmd if x not in ('--vo=null','--framedrop=vo')]
                cmd[-2:-2]=['--vo=image','--vo-image-format=png','--vo-image-outdir='+td,
                            '--untimed','--framedrop=no','--frames=4']
                result=subprocess.run(cmd,input=raw,capture_output=True,timeout=20)
                self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace'))
                self.assertEqual(len(list(pathlib.Path(td).glob('*.png'))),4)

if __name__=='__main__':unittest.main()
