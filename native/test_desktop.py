import pathlib
import tempfile
import unittest
from desktop import Options,build,redact,certificate,endpoint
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
        with self.assertRaises(ValueError):self.build('viewer')
        self.o.audio=False;self.o.control=False;self.o.gamepad='0'
        with self.assertRaises(ValueError):self.build('viewer')
    def test_validation_and_redaction(self):
        self.assertEqual(endpoint('127.0.0.1:45455',True),'127.0.0.1:45455')
        for s in ['0.0.0.0:0','x:70000','x;bad:2']:
            with self.assertRaises(ValueError):endpoint(s)
        self.assertEqual(len(certificate(str(self.cert))),64)
        self.assertEqual(redact('PAIRING TOKEN '+'a'*64),('token','a'*64))
        self.assertNotIn('a'*64,redact('oops '+'a'*64)[1])
if __name__=='__main__':unittest.main()
