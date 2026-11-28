import os
import pathlib
import queue
import struct
import subprocess
import tempfile
import threading
import time
import unittest

ROOT=pathlib.Path(__file__).resolve().parent
NATIVE=ROOT/'target'/'release'/('confluence-native-probe.exe' if os.name=='nt' else 'confluence-native-probe')

class DeviceIdentity(unittest.TestCase):
    def test_mutual_tls_rejects_missing_and_wrong_identity_then_accepts_exact_device(self):
        self.assertTrue(NATIVE.is_file(),'Build native executable before test')
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td)
            def make(name):
                cert=root/(name+'.der');key=root/(name+'.key')
                subprocess.run([str(NATIVE),'--generate-identity','--cert',str(cert),'--key',str(key)],check=True,capture_output=True,timeout=10)
                return str(cert),str(key)
            hc,hk=make('host');vc,vk=make('viewer');wc,wk=make('wrong')
            host=subprocess.Popen([str(NATIVE),'--host','--recover','--bind','127.0.0.1:0','--cert',hc,'--key',hk,'--trust-viewer-cert',vc],stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,bufsize=0)
            viewers=[];logs=queue.Queue()
            def drain():
                for raw in host.stderr:logs.put(raw.decode(errors='replace').strip())
            thread=threading.Thread(target=drain,daemon=True);thread.start()
            def line(prefix):
                deadline=time.monotonic()+10
                while time.monotonic()<deadline:
                    try:s=logs.get(timeout=max(.01,deadline-time.monotonic()))
                    except queue.Empty:break
                    if s.startswith(prefix):return s[len(prefix):]
                self.fail('Missing host event '+prefix)
            try:
                address=line('LISTENING ');token=line('PAIRING TOKEN ')
                base=[str(NATIVE),'--view','--address',address,'--trust-cert',hc]
                env=dict(os.environ,CONFLUENCE_TOKEN=token)
                for flags in ([],['--viewer-cert',wc,'--viewer-key',wk],['--viewer-cert',vc,'--viewer-key',wk]):
                    result=subprocess.run(base+flags,env=env,capture_output=True,timeout=12)
                    self.assertNotEqual(result.returncode,0,'Unauthorized device was accepted')
                view=subprocess.Popen(base+['--viewer-cert',vc,'--viewer-key',vk],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0)
                viewers.append(view)
                line('DEVICE VERIFIED ')
                body=b'authenticated frame'*100
                result=queue.Queue()
                def read():
                    def exact(n):
                        out=bytearray()
                        while len(out)<n:
                            part=view.stdout.read(n-len(out))
                            if not part:raise EOFError()
                            out.extend(part)
                        return bytes(out)
                    try:
                        n,=struct.unpack('>I',exact(4));result.put(exact(n))
                    except Exception as e:result.put(e)
                reader=threading.Thread(target=read,daemon=True);reader.start()
                # Recovery host skips the frame captured before pairing.
                time.sleep(.1)
                for _ in range(3):
                    host.stdin.write(struct.pack('>I',len(body))+body);host.stdin.flush();time.sleep(.05)
                self.assertEqual(result.get(timeout=10),body)
                host.stdin.close();self.assertEqual(host.wait(timeout=10),0)
                self.assertEqual(view.wait(timeout=10),0)
            finally:
                for p in [*viewers,host]:
                    if p.poll() is None:p.kill();p.wait(timeout=5)
                    for pipe in (p.stdin,p.stdout,p.stderr):
                        if pipe and not pipe.closed:pipe.close()
                thread.join(timeout=1)
if __name__=='__main__':unittest.main()
