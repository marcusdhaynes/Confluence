import io
import os
import pathlib
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from codec import h264_units, choose_encoder, codec_format, MAX_FRAME
from media import capture_args, encoder_command, write_frame, read_exact, transfer

ROOT=pathlib.Path(__file__).resolve().parent.parent
NATIVE=ROOT/'native'/'target'/'release'/'confluence-native-probe'
if os.name=='nt': NATIVE=NATIVE.with_suffix('.exe')

class CodecTests(unittest.TestCase):
    def test_fallback_and_explicit_failure(self):
        base=capture_args('synthetic',30,320)
        self.assertEqual(choose_encoder('auto',base,1000,lambda b,e,k:e=='libx264'),'libx264')
        self.assertEqual(choose_encoder('auto',base,1000,lambda *a:False),'mjpeg')
        with self.assertRaises(RuntimeError): choose_encoder('h264_nvenc',base,1000,lambda *a:False)
    def test_wire_framing(self):
        out=io.BytesIO();write_frame(out,b'abc');write_frame(out,b'defg')
        self.assertEqual(out.getvalue(),b'\x00\x00\x00\x03abc\x00\x00\x00\x04defg')
        with self.assertRaises(ValueError): write_frame(out,b'')
    def test_invalid_access_units(self):
        for bad in (b'\x00\x00\x01\x09\x10',b'junk',b'\x00\x00\x01\x09\x10'+b'x'*(MAX_FRAME+10)):
            with self.assertRaises(ValueError): list(h264_units(io.BytesIO(bad)))
    @unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg required')
    def test_real_h264_independent_decode_and_native_roundtrip(self):
        base=capture_args('synthetic',30,320)
        cmd=encoder_command(base,'libx264',1500);cmd[-3:-3]=['-frames:v','4']
        raw=subprocess.run(cmd,capture_output=True,check=True,timeout=15).stdout
        units=list(h264_units(io.BytesIO(raw)))
        self.assertEqual(len(units),4)
        for unit in units:
            self.assertEqual(codec_format(unit),'h264')
            decoded=subprocess.run(['ffmpeg','-v','error','-xerror','-f','h264','-i','pipe:0',
                                    '-f','rawvideo','-pix_fmt','rgb24','pipe:1'],input=unit,
                                   capture_output=True,check=True,timeout=15)
            self.assertEqual(len(decoded.stdout),320*180*3)
        class TinyReads(io.BytesIO):
            def read(self,n=-1): return super().read(min(n,7))
        self.assertEqual(list(h264_units(TinyReads(raw))),units)
        if NATIVE.exists():
            proc=subprocess.Popen([str(NATIVE),'--media'],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
            try:
                for unit in units: self.assertEqual(transfer(unit,proc),unit)
                proc.stdin.close()
                self.assertEqual(proc.wait(timeout=15),0)
            finally:
                if proc.poll() is None: proc.kill();proc.wait()

    @unittest.skipUnless(shutil.which('ffmpeg') and NATIVE.exists() and os.name=='posix','Native binary and FFmpeg required')
    def test_live_host_capture_to_direct_quic_viewer(self):
        import signal
        with tempfile.TemporaryDirectory() as td:
            cert=pathlib.Path(td)/'cert.der'; key=pathlib.Path(td)/'key.der'
            subprocess.run([str(NATIVE),'--generate-identity','--cert',str(cert),'--key',str(key)],check=True,capture_output=True,timeout=10)
            host=subprocess.Popen([sys.executable,str(ROOT/'native'/'media.py'),'--serve',
                '--native',str(NATIVE),'--cert',str(cert),'--key',str(key),'--bind','127.0.0.1:0',
                '--source','synthetic','--encoder','libx264','--width','320','--fps','15',
                '--bitrate','1500'],stderr=subprocess.PIPE,start_new_session=True)
            viewer=None
            try:
                address=token=None
                while token is None:
                    line=host.stderr.readline().decode().strip()
                    if not line: self.fail('Host exited before pairing')
                    if line.startswith('LISTENING '): address=line.split(' ',1)[1]
                    if line.startswith('PAIRING TOKEN '): token=line.split(' ',2)[2]
                self.assertIsNotNone(address)
                env=os.environ.copy();env['CONFLUENCE_TOKEN']=token
                viewer=subprocess.Popen([str(NATIVE),'--view','--address',address,'--trust-cert',str(cert)],
                                        stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env)
                for _ in range(3):
                    size,=struct.unpack('>I',read_exact(viewer.stdout,4))
                    self.assertTrue(0<size<=MAX_FRAME)
                    unit=read_exact(viewer.stdout,size)
                    self.assertEqual(codec_format(unit),'h264')
                    subprocess.run(['ffmpeg','-v','error','-xerror','-f','h264','-i','pipe:0','-f','null','-'],
                                   input=unit,capture_output=True,check=True,timeout=10)
            finally:
                if viewer is not None and viewer.poll() is None: viewer.kill();viewer.wait()
                try: os.killpg(host.pid,signal.SIGTERM)
                except ProcessLookupError: pass
                host.wait(timeout=10)

if __name__=='__main__': unittest.main()
