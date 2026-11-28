import pathlib
import os
import socket
import subprocess
import time
import tempfile
import unittest
from desktop import Options,build,redact,certificate,endpoint,Session
class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=pathlib.Path(self.tmp.name)
        self.native=p/'native';self.native.write_bytes(b'x')
        self.cert=p/'cert.der';self.cert.write_bytes(b'\x30\x02\x01\x00')
        self.key=p/'key.der';self.key.write_bytes(b'key')
        self.o=Options(str(self.native),cert=str(self.cert),key=str(self.key),token='a'*64)
    def build(self,mode,os='Windows'):return build(self.o,mode,os,lambda _:True)
    def test_default_host_never_grants_screen_or_input(self):
        args,env=self.build('host')
        self.assertIn('--serve',args);self.assertNotIn('--allow-screen-capture',args)
        self.assertNotIn('--allow-input',args);self.assertEqual(env,{})
    def test_screen_control_and_secret(self):
        self.o.source='screen';self.o.control=True
        args,_=self.build('host')
        self.assertIn('--allow-screen-capture',args);self.assertIn('--allow-input',args)
        with self.assertRaises(ValueError):self.build('host','Linux')
        self.o.extended=True;self.o.gamepad='2'
        args,env=self.build('viewer')
        self.assertIn('--control',args);self.assertIn('--extended-input',args);self.assertIn('--gamepad',args)
        self.assertNotIn(self.o.token,args);self.assertEqual(env['CONFLUENCE_TOKEN'],self.o.token)
    def test_incompatible_features_rejected(self):
        self.o.audio=True;self.o.control=True
        self.o.opus_library=str(self.native)
        args,_=self.build('viewer');self.assertIn('--audio',args);self.assertIn('--control',args)
        self.o.recover=False
        with self.assertRaises(ValueError):self.build('viewer')
        self.o.recover=True
        self.o.audio=False;self.o.control=False;self.o.gamepad='0'
        with self.assertRaises(ValueError):self.build('viewer')
    def test_validation_and_redaction(self):
        self.assertEqual(endpoint('127.0.0.1:45455',True),'127.0.0.1:45455')
        for s in ['0.0.0.0:0','x:70000','x;bad:2']:
            with self.assertRaises(ValueError):endpoint(s)
        self.assertEqual(len(certificate(str(self.cert))),64)
        self.assertEqual(redact('PAIRING TOKEN '+'a'*64),('token','a'*64))
        self.assertNotIn('a'*64,redact('oops '+'a'*64)[1])
class LifecycleTests(unittest.TestCase):
    def test_real_host_start_and_stop(self):
        root=pathlib.Path(__file__).resolve().parent
        native=root/'target'/'release'/('confluence-native-probe.exe' if os.name=='nt' else 'confluence-native-probe')
        self.assertTrue(native.is_file(),'CI must build native transport first')
        with tempfile.TemporaryDirectory() as td:
            cert=pathlib.Path(td)/'cert.der';key=pathlib.Path(td)/'key.der'
            subprocess.run([str(native),'--generate-identity','--cert',str(cert),'--key',str(key)],check=True,capture_output=True,timeout=15)
            with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
                s.bind(('127.0.0.1',0));port=s.getsockname()[1]
            options=Options(str(native),address='127.0.0.1:'+str(port),cert=str(cert),key=str(key),encoder='mjpeg',recover=True)
            args,env=build(options,'host')
            session=Session()
            try:
                session.start(args,env)
                token=None;deadline=time.monotonic()+15
                while time.monotonic()<deadline:
                    token=session.take_token()
                    if token:break
                    if session.poll() is not None:break
                    time.sleep(.05)
                self.assertIsNotNone(token,'Host did not publish pairing token')
                self.assertEqual(len(token),64)
                session.request_stop();result=None;deadline=time.monotonic()+15
                while time.monotonic()<deadline:
                    result=session.poll()
                    if result is not None:break
                    time.sleep(.05)
                self.assertEqual(result,(0,False),'Expected graceful host shutdown')
                self.assertFalse(session.active())
                with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:s.bind(('127.0.0.1',port))
            finally:
                session.request_stop()
                deadline=time.monotonic()+22
                while session.active() and time.monotonic()<deadline:session.poll();time.sleep(.1)
if __name__=='__main__':unittest.main()
