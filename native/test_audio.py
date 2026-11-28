import math
import io
from av_stream import packets
import os
import pathlib
import queue
import struct
import subprocess
import tempfile
import threading
import time
import unittest
from audio import Jitter,Opus,load_opus,pack,unpack,audio_command,PCM_BYTES,FLAG

class AudioTests(unittest.TestCase):
    def test_packet_validation(self):
        self.assertEqual(unpack(pack(19,b'abc')),(19,b'abc'))
        for s,p in [(0,b'x'),(1,b''),(1,b'x'*993)]:
            with self.assertRaises(ValueError):pack(s,p)
        with self.assertRaises(ValueError):audio_command('system',system='Linux')
        self.assertIn('monitor',audio_command('system','monitor','Linux'))
    def test_reorder_loss_and_recovery(self):
        j=Jitter()
        for s in [3,1,2,5]:j.push(s,bytes([s]))
        for s in [1,2,3]:self.assertEqual(j.pop(),('packet',bytes([s])))
        self.assertEqual(j.pop(),('loss',None))
        self.assertEqual(j.pop(),('packet',b'\x05'))
        for _ in range(3):self.assertEqual(j.pop(),('loss',None))
        self.assertEqual(j.pop(),('reset',None))
        for s in [100,101,102]:j.push(s,b'x')
        self.assertEqual(j.pop(),('packet',b'x'))
        j.push(200,b'y');self.assertEqual(j.pop(),('idle',None))
    def test_interleaved_demux_and_bounded_playout(self):
        a=pack(1,b'abc');v=b'video'
        data=struct.pack('>I',FLAG|len(a))+a+struct.pack('>I',len(v))+v
        seen=[]
        self.assertEqual(list(packets(io.BytesIO(data),seen.append)),[v])
        self.assertEqual(seen,[a])
        self.assertEqual(list(packets(io.BytesIO(data))),[v])
        with self.assertRaises(ValueError):list(packets(io.BytesIO(struct.pack('>I',FLAG|1001))))
        j=Jitter()
        for s in range(1,9):j.push(s,bytes([s]))
        self.assertTrue(j.trim());self.assertEqual(j.trimmed,5)
        self.assertTrue(j.discontinuity);self.assertEqual(j.pop(),('packet',b'\x06'))
    def test_real_opus_encode_decode_and_plc(self):
        lib=load_opus()
        enc=Opus(lib,True);dec=Opus(lib)
        try:
            pcm=struct.pack('<1920h',*(int(12000*math.sin(i//2*math.tau*440/48000)) for i in range(1920)))
            packets=[enc.encode(pcm) for _ in range(5)]
            self.assertTrue(all(0<len(p)<992 for p in packets))
            for p in packets:self.assertEqual(len(dec.decode(p)),PCM_BYTES)
            self.assertEqual(len(dec.decode()),PCM_BYTES)
            self.assertNotEqual(dec.decode(packets[-1]),bytes(PCM_BYTES))
        finally:enc.close();dec.close()

NATIVE=pathlib.Path(__file__).resolve().parent/'target'/'release'/'confluence-native-probe'
if os.name=='nt':NATIVE=NATIVE.with_suffix('.exe')
def exact(p,n):
    data=bytearray()
    while len(data)<n:
        a=p.read(n-len(data))
        if not a:raise EOFError()
        data.extend(a)
    return bytes(data)

class NativeAudioTests(unittest.TestCase):
    @unittest.skipUnless(NATIVE.exists(),'Native binary required')
    def test_audio_and_video_same_encrypted_connection(self):
        lib=load_opus();enc=Opus(lib,True)
        try:packet=enc.encode(bytes(PCM_BYTES))
        finally:enc.close()
        with tempfile.TemporaryDirectory() as tmp:
            cert=str(pathlib.Path(tmp)/'cert.der');key=str(pathlib.Path(tmp)/'key.der')
            subprocess.run([str(NATIVE),'--generate-identity','--cert',cert,'--key',key],check=True,capture_output=True,timeout=10)
            host=subprocess.Popen([str(NATIVE),'--host','--recover','--audio','--bind','127.0.0.1:0','--cert',cert,'--key',key],stdin=subprocess.PIPE,stderr=subprocess.PIPE)
            viewer=None;done=threading.Event();received=queue.Queue();threads=[]
            try:
                addr=host.stderr.readline().decode().split()[1];host.stderr.readline()
                token=host.stderr.readline().decode().split()[2]
                viewer=subprocess.Popen([str(NATIVE),'--view','--recover','--audio','--control','--address',addr,'--trust-cert',cert],stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=dict(os.environ,CONFLUENCE_TOKEN=token))
                self.assertIn(b'CONNECTED',viewer.stderr.readline())
                def send():
                    try:
                        for i in range(1,101):
                            if done.is_set():break
                            a=pack(i,packet);v=b'video'+bytes([i])*1000
                            host.stdin.write(struct.pack('>I',FLAG|len(a))+a+struct.pack('>I',len(v))+v);host.stdin.flush()
                            time.sleep(.02)
                    except (OSError,ValueError):pass
                def read():
                    try:
                        while not done.is_set():
                            n,=struct.unpack('>I',exact(viewer.stdout,4))
                            received.put((bool(n&FLAG),exact(viewer.stdout,n&~FLAG)))
                    except (OSError,EOFError):pass
                for fn in (send,read):
                    t=threading.Thread(target=fn,daemon=True);t.start();threads.append(t)
                kinds=set();deadline=time.monotonic()+8
                while len(kinds)<2:
                    kind,body=received.get(timeout=max(.1,deadline-time.monotonic()))
                    if kind:self.assertEqual(unpack(body)[1],packet)
                    else:self.assertTrue(body.startswith(b'video'))
                    kinds.add(kind)
                    self.assertLess(time.monotonic(),deadline)
                self.assertIsNone(host.poll());self.assertIsNone(viewer.poll())
            finally:
                done.set()
                for proc in (viewer,host):
                    if proc and proc.poll() is None:proc.kill();proc.wait(timeout=5)
                for t in threads:t.join(timeout=1)
                for proc in (viewer,host):
                    if proc:
                        for pipe in (proc.stdin,proc.stdout,proc.stderr):
                            if pipe:pipe.close()
if __name__=='__main__':unittest.main()
