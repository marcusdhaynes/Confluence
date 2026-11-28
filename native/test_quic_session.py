import os
import pathlib
import struct
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parent.parent

def read_exact(pipe,n):
    data=bytearray()
    while len(data)<n:
        part=pipe.read(n-len(data))
        if not part:
            raise EOFError("unexpected end of stream")
        data.extend(part)
    return bytes(data)

class QuicSessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native=ROOT/'native'/'target'/'release'/'confluence-native-probe'
        if os.name=='nt':
            cls.native=cls.native.with_suffix('.exe')
        if not cls.native.exists():
            raise unittest.SkipTest('native executable not built')
    def test_authenticated_quic_video_frames_and_single_loss_recovery(self):
        self.exercise(False)
    def test_authenticated_quic_burst_recovery(self):
        self.exercise(True)
    def exercise(self,burst):
        with tempfile.TemporaryDirectory() as td:
            cert=pathlib.Path(td)/'host-cert.der'
            key=pathlib.Path(td)/'host-key.der'
            subprocess.run([str(self.native),'--generate-identity','--cert',str(cert),'--key',str(key)],check=True,capture_output=True,timeout=10)
            host=subprocess.Popen([str(self.native),'--host','--bind','127.0.0.1:0','--cert',str(cert),'--key',str(key),('--drop-burst' if burst else '--drop-first-shard')],stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,bufsize=0)
            viewer=None
            try:
                line=host.stderr.readline().decode().strip()
                self.assertTrue(line.startswith('LISTENING '),line)
                address=line.split(' ',1)[1]
                certline=host.stderr.readline().decode().strip()
                self.assertTrue(certline.startswith('CERTIFICATE '),certline)
                tokenline=host.stderr.readline().decode().strip()
                self.assertTrue(tokenline.startswith('PAIRING TOKEN '),tokenline)
                token=tokenline.split(' ',2)[2]
                env=os.environ.copy()
                env['CONFLUENCE_TOKEN']=token
                viewer=subprocess.Popen([str(self.native),'--view','--address',address,'--trust-cert',str(cert)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env,bufsize=0)
                connected=viewer.stderr.readline().decode().strip()
                self.assertTrue(connected.startswith('CONNECTED securely'),connected)
                frames=[bytes((i+j)%251 for j in range(32_000 if burst else 2457)) for i in range(1,5)]
                for frame in frames:
                    host.stdin.write(struct.pack('>I',len(frame))+frame)
                    host.stdin.flush()
                    size,=struct.unpack('>I',read_exact(viewer.stdout,4))
                    self.assertEqual(read_exact(viewer.stdout,size),frame)
                host.stdin.close()
                self.assertEqual(host.wait(timeout=10),0)
                viewer.wait(timeout=10)
                self.assertEqual(viewer.returncode,0)
            finally:
                if viewer is not None and viewer.poll() is None:
                    viewer.kill()
                    viewer.wait()
                if host.poll() is None:
                    host.kill()
                    host.wait()

if __name__=='__main__':
    unittest.main()
