"""Two real native processes behind a controlled UDP blackout."""
import os
import pathlib
import queue
import socket
import struct
import subprocess
import tempfile
import threading
import time
import unittest

ROOT=pathlib.Path(__file__).resolve().parent.parent
NATIVE=ROOT/'native'/'target'/'release'/'confluence-native-probe'
if os.name=='nt': NATIVE=NATIVE.with_suffix('.exe')


def read_exact(pipe,n):
    data=bytearray()
    while len(data)<n:
        part=pipe.read(n-len(data))
        if not part: raise EOFError()
        data.extend(part)
    return bytes(data)


class RecoveryTests(unittest.TestCase):
    @unittest.skipUnless(NATIVE.exists(),'Native executable required')
    def test_udp_blackout_recovers_same_processes(self):
        with tempfile.TemporaryDirectory() as td:
            cert=pathlib.Path(td)/'cert.der'; key=pathlib.Path(td)/'key.der'
            subprocess.run([str(NATIVE),'--generate-identity','--cert',str(cert),'--key',str(key)],
                           check=True,capture_output=True,timeout=10)
            host=subprocess.Popen([str(NATIVE),'--host','--recover','--bind','127.0.0.1:0',
                                   '--cert',str(cert),'--key',str(key)],
                                   stdin=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0)
            viewer=None
            done=threading.Event(); blackout=threading.Event()
            sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
            sock.bind(('127.0.0.1',0));sock.settimeout(.1)
            threads=[]
            frames=queue.Queue()
            logs=queue.Queue()
            def start(fn):
                t=threading.Thread(target=fn,daemon=True);t.start();threads.append(t)
            try:
                address=host.stderr.readline().decode().strip().split(' ',1)[1]
                host.stderr.readline()
                token=host.stderr.readline().decode().strip().split(' ',2)[2]
                ip,port=address.rsplit(':',1);server=(ip,int(port))
                def relay():
                    client=None
                    while not done.is_set():
                        try:data,source=sock.recvfrom(65535)
                        except socket.timeout:continue
                        except OSError:return
                        if source!=server:client=source
                        if blackout.is_set():continue
                        dest=client if source==server else server
                        if dest:
                            try:sock.sendto(data,dest)
                            except OSError:return
                start(relay)
                env=dict(os.environ,CONFLUENCE_TOKEN=token)
                viewer=subprocess.Popen([str(NATIVE),'--view','--recover','--address',
                    '127.0.0.1:'+str(sock.getsockname()[1]),'--trust-cert',str(cert)],
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env,bufsize=0)
                def capture():
                    i=0
                    try:
                        while not done.is_set():
                            i+=1
                            body=struct.pack('>Q',i)+b'v'*1200
                            host.stdin.write(struct.pack('>I',len(body))+body)
                            time.sleep(.05)
                    except (OSError,ValueError):pass
                def receive():
                    try:
                        while not done.is_set():
                            size,=struct.unpack('>I',read_exact(viewer.stdout,4))
                            body=read_exact(viewer.stdout,size)
                            frames.put((time.monotonic(),struct.unpack('>Q',body[:8])[0]))
                    except (EOFError,OSError):pass
                def viewer_logs():
                    for line in viewer.stderr:
                        logs.put(line.decode(errors='replace').strip())
                def host_logs():
                    for _ in host.stderr:pass
                start(capture);start(receive);start(viewer_logs);start(host_logs)
                _,before=frames.get(timeout=15)
                blackout.set()
                time.sleep(7)
                restored=time.monotonic();blackout.clear()
                limit=restored+22
                while True:
                    t,after=frames.get(timeout=max(.1,limit-time.monotonic()))
                    if t>=restored:break
                    self.assertLess(time.monotonic(),limit)
                self.assertGreater(after,before+30)
                self.assertIsNone(host.poll())
                self.assertIsNone(viewer.poll())
                resumed=False
                until=time.monotonic()+3
                while time.monotonic()<until:
                    try:line=logs.get(timeout=max(.1,until-time.monotonic()))
                    except queue.Empty:break
                    if line=='RECOVERY viewer resumed':resumed=True;break
                self.assertTrue(resumed,'Expected a new authenticated connection')
            finally:
                done.set()
                for proc in (viewer,host):
                    if proc is not None and proc.poll() is None:proc.kill();proc.wait(timeout=5)
                sock.close()
                for t in threads:t.join(timeout=1)
                for proc in (viewer,host):
                    if proc is not None:
                        for stream in (proc.stdin,proc.stdout,proc.stderr):
                            if stream:stream.close()

    @unittest.skipUnless(NATIVE.exists() and os.name!='nt','Non-Windows native executable required')
    def test_recoverable_input_requires_supported_host(self):
        r=subprocess.run([str(NATIVE),'--host','--recover','--allow-input',
                          '--bind','127.0.0.1:0','--cert','unused','--key','unused'],
                         capture_output=True,timeout=5)
        self.assertNotEqual(r.returncode,0)
        self.assertIn(b'only on Windows',r.stderr)


if __name__=='__main__':unittest.main()
