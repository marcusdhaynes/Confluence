import os
import pathlib
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from relay import Relay,encode,decode,generate,MAX_INNER,ROLES,Budget,ReplayWindow,LocalAdapter

ROOT=pathlib.Path(__file__).resolve().parent
NATIVE=ROOT/'target'/'release'/'confluence-native-probe'
if os.name=='nt':NATIVE=NATIVE.with_suffix('.exe')

class RelayTests(unittest.TestCase):
    def test_authentication_replay_and_forwarding(self):
        h=b'h'*32;v=b'v'*32;r=Relay(h,v)
        self.assertIsNone(r.receive(encode(h,1,1,b'early'),('host',1)))
        self.assertIsNone(r.receive(encode(v,2,1),('viewer',2)))
        self.assertIsNone(r.receive(encode(h,1,1,b'replay'),('attacker',3)))
        self.assertIsNone(r.receive(encode(v,1,2,b'forged'),('attacker',3)))
        self.assertIsNone(r.receive(encode(h,1,2,b'payload')[:-1]+b'!',('attacker',3)))
        dest,wire=r.receive(encode(h,1,2,b'payload'),('host',4))
        self.assertEqual(dest,('viewer',2));self.assertEqual(decode(v,wire,2,True),(1,b'payload'))
        self.assertIsNone(decode(v,wire,2,False))
        self.assertEqual(r.receive(encode(v,2,2,b'answer'),('viewer',2))[0],('host',4))
        with self.assertRaises(ValueError):encode(h,1,3,b'x'*(MAX_INNER+1))
    def test_reordering_does_not_revert_authenticated_route(self):
        w=ReplayWindow()
        self.assertTrue(w.admit(100));self.assertTrue(w.admit(98))
        self.assertFalse(w.admit(98));self.assertTrue(w.admit(230))
        self.assertFalse(w.admit(100));self.assertTrue(w.admit(229))
        h=b'h'*32;v=b'v'*32;r=Relay(h,v)
        r.receive(encode(v,2,1),('viewer',2))
        r.receive(encode(h,1,10,b'first'),('host',1))
        r.receive(encode(h,1,12,b'new route'),('host',3))
        self.assertIsNone(r.receive(encode(h,1,11,b'late old route'),('host',1)))
        self.assertIsNotNone(r.receive(encode(h,1,9,b'reordered'),('host',3)))
        self.assertEqual(r.receive(encode(v,2,2,b'answer'),('viewer',2))[0],('host',3))
    def test_peer_expiry_and_rate_limit(self):
        now=[0];r=Relay(b'h'*32,b'v'*32,clock=lambda:now[0])
        r.receive(encode(b'v'*32,2,1),('viewer',2))
        now[0]=16
        self.assertIsNone(r.receive(encode(b'h'*32,1,1,b'data'),('host',1)))
        r.receive(encode(b'v'*32,2,2),('viewer',2))
        self.assertIsNotNone(r.receive(encode(b'h'*32,1,2,b'data'),('host',1)))
        budget=Budget(1,10,lambda:now[0]);self.assertTrue(budget.admit(100));self.assertFalse(budget.admit(100));now[0]+=1;self.assertTrue(budget.admit(100))
    def test_config_is_separate_and_non_overwriting(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td)/'keys';generate(p)
            import json
            a=json.loads((p/'host.json').read_text());b=json.loads((p/'viewer.json').read_text())
            self.assertNotEqual(a['key'],b['key']);self.assertNotIn('viewer',a)
            with self.assertRaises(FileExistsError):generate(p)

def exact(pipe,n):
    data=bytearray()
    while len(data)<n:
        chunk=pipe.read(n-len(data))
        if not chunk:raise EOFError('Unexpected native EOF')
        data.extend(chunk)
    return bytes(data)

class NativeRelayTests(unittest.TestCase):
    def test_quic_media_through_real_relay(self):
        self.assertTrue(NATIVE.exists(),'Build native executable before integration test')
        processes=[]
        def spawn(args,**kw):
            p=subprocess.Popen(args,**kw);processes.append(p);return p
        def line(p,prefix,stream='stdout'):
            s=getattr(p,stream).readline().decode().strip()
            self.assertTrue(s.startswith(prefix),s);return s[len(prefix):]
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td);keys=root/'keys';generate(keys)
            cert=str(root/'cert.der');private=str(root/'key.der')
            subprocess.run([str(NATIVE),'--generate-identity','--cert',cert,'--key',private],check=True,capture_output=True,timeout=10)
            try:
                host=spawn([str(NATIVE),'--host','--bind','127.0.0.1:0','--cert',cert,'--key',private],stdin=subprocess.PIPE,stderr=subprocess.PIPE)
                target=line(host,'LISTENING ','stderr');line(host,'CERTIFICATE ','stderr');token=line(host,'PAIRING TOKEN ','stderr')
                cmd=[sys.executable,str(ROOT/'relay.py')]
                relay=spawn(cmd+['serve','--bind','127.0.0.1:0','--config',str(keys/'relay.json')],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                relay_addr=line(relay,'RELAY LISTENING ')
                ha=spawn(cmd+['adapter','--bind','127.0.0.1:0','--relay',relay_addr,'--target',target,'--config',str(keys/'host.json')],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                line(ha,'ADAPTER LISTENING ')
                va=spawn(cmd+['adapter','--bind','127.0.0.1:0','--relay',relay_addr,'--config',str(keys/'viewer.json')],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                addr=line(va,'ADAPTER LISTENING ')
                time.sleep(.2)
                view=spawn([str(NATIVE),'--view','--address',addr,'--trust-cert',cert],stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=dict(os.environ,CONFLUENCE_TOKEN=token))
                line(view,'CONNECTED securely','stderr')
                for i in range(1,5):
                    frame=bytes([i])*10000
                    host.stdin.write(struct.pack('>I',len(frame))+frame);host.stdin.flush()
                    size,=struct.unpack('>I',exact(view.stdout,4));self.assertEqual(exact(view.stdout,size),frame)
                host.stdin.close();self.assertEqual(host.wait(timeout=10),0)
                self.assertEqual(view.wait(timeout=10),0)
            finally:
                for p in reversed(processes):
                    if p.poll() is None:p.kill();p.wait(timeout=5)
                    for pipe in (p.stdin,p.stdout,p.stderr):
                        if pipe and not pipe.closed:pipe.close()

class FallbackTests(unittest.TestCase):
    def test_integrated_adapter_and_direct_failure_fallback(self):
        self.assertTrue(NATIVE.exists(),'Build native executable before integration test')
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td);keys=root/'keys';generate(keys)
            def identity(name):
                cert=str(root/(name+'.der'));private=str(root/(name+'.key'))
                subprocess.run([str(NATIVE),'--generate-identity','--cert',cert,'--key',private],check=True,capture_output=True,timeout=10)
                return cert,private
            hc,hk=identity('host');vc,vk=identity('viewer')
            processes=[]
            def spawn(cmd,**kw):
                p=subprocess.Popen(cmd,**kw);processes.append(p);return p
            def line(pipe,prefix):
                data=pipe.readline().decode().strip()
                self.assertTrue(data.startswith(prefix),data);return data[len(prefix):]
            try:
                host=spawn([str(NATIVE),'--host','--recover','--relay-safe','--bind','127.0.0.1:0','--cert',hc,'--key',hk,'--trust-viewer-cert',vc],stdin=subprocess.PIPE,stderr=subprocess.PIPE)
                target=line(host.stderr,'LISTENING ');line(host.stderr,'CERTIFICATE ');token=line(host.stderr,'PAIRING TOKEN ')
                relay=spawn([sys.executable,str(ROOT/'relay.py'),'serve','--bind','127.0.0.1:0','--config',str(keys/'relay.json')],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                remote=line(relay.stdout,'RELAY LISTENING ')
                with LocalAdapter(remote,str(keys/'host.json'),'host',target), LocalAdapter(remote,str(keys/'viewer.json'),'viewer') as viewer:
                    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as blackhole:
                        blackhole.bind(('127.0.0.1',0))
                        unreachable='127.0.0.1:'+str(blackhole.getsockname()[1])
                        view=spawn([str(NATIVE),'--view','--recover','--relay-safe','--relay-address',viewer.local_address,'--address',unreachable,'--trust-cert',hc,'--viewer-cert',vc,'--viewer-key',vk],stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=dict(os.environ,CONFLUENCE_TOKEN=token))
                        line(view.stderr,'ROUTE direct unavailable;');line(view.stderr,'CONNECTED securely');line(view.stderr,'ROUTE active relay')
                        time.sleep(.15)
                        body=b'relay authenticated frame'*500
                        host.stdin.write(struct.pack('>I',len(body))+body);host.stdin.flush()
                        size,=struct.unpack('>I',exact(view.stdout,4));self.assertEqual(exact(view.stdout,size),body)
                        host.stdin.close();self.assertEqual(host.wait(timeout=10),0);self.assertEqual(view.wait(timeout=10),0)
                self.assertFalse(viewer.thread.is_alive())
            finally:
                for p in reversed(processes):
                    if p.poll() is None:p.kill();p.wait(timeout=5)
                    for pipe in (p.stdin,p.stdout,p.stderr):
                        if pipe and not pipe.closed:pipe.close()

if __name__=='__main__':unittest.main()
