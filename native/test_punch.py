import json,pathlib,socket,subprocess,sys,tempfile,time,unittest
from punch import DirectPath,Rendezvous,wire,PROBE,DATA
from relay import Relay,ReplayWindow,LocalAdapter,generate,encode
class PunchTests(unittest.TestCase):
    def test_authentication_replay_expiry(self):
        now=[10.];clock=lambda:now[0];h=b'h'*32;v=b'v'*32;k=b'p'*32
        relay=Relay(h,v,clock=clock);r=Rendezvous(relay.peers,clock)
        host=('127.0.0.1',1234);viewer=('127.0.0.1',2345)
        a=DirectPath(1,h,k,ReplayWindow,clock);b=DirectPath(2,v,k,ReplayWindow,clock)
        relay.receive(encode(h,1,1),host);relay.receive(encode(v,2,1),viewer)
        self.assertIsNone(r.receive(a.query(),viewer))
        self.assertIsNone(r.receive(a.query(),host))
        dest,packet=r.receive(b.query(),viewer);self.assertEqual(dest,viewer);self.assertTrue(b.offer(packet))
        now[0]+=.5;dest,packet=r.receive(a.query(),host);self.assertTrue(a.offer(packet));self.assertEqual(a.candidate,viewer)
        probe=a.direct(PROBE,a.challenge);answer,_=b.receive(probe,host)
        self.assertIsNotNone(answer);self.assertEqual(a.receive(answer,viewer),(None,None));self.assertTrue(a.usable())
        data=a.direct(DATA,b'quic');self.assertEqual(b.receive(data,host),(None,b'quic'));self.assertEqual(b.receive(data,host),(None,None))
        self.assertEqual(b.receive(a.direct(DATA,b'x'),('127.0.0.1',9999)),(None,None))
        self.assertEqual(b.receive(wire(b'z'*32,b'CFP1',DATA,1,999,b'forged'),host),(None,None))
        now[0]+=2.1;self.assertFalse(a.usable())
    def test_live_udp_direct_and_relay_only(self):
        for punch in (True,False):
            with self.subTest(punch=punch),tempfile.TemporaryDirectory() as td:
                keys=pathlib.Path(td)/'keys';generate(keys,True)
                self.assertNotIn('peer_key',json.loads((keys/'relay.json').read_text()))
                with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as host,socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as viewer:
                    host.bind(('127.0.0.1',0));viewer.bind(('127.0.0.1',0));host.settimeout(3);viewer.settimeout(3)
                    process=subprocess.Popen([sys.executable,str(pathlib.Path(__file__).with_name('relay.py')),'serve','--bind','127.0.0.1:0','--config',str(keys/'relay.json')],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
                    try:
                        remote=process.stdout.readline().strip().split()[-1]
                        target='127.0.0.1:'+str(host.getsockname()[1])
                        with LocalAdapter(remote,str(keys/'host.json'),'host',target),LocalAdapter(remote,str(keys/'viewer.json'),'viewer',enable_punch=punch) as client:
                            deadline=time.monotonic()+8
                            if punch:
                                while client.route!='peer-to-peer' and time.monotonic()<deadline:time.sleep(.05)
                                self.assertEqual(client.route,'peer-to-peer')
                            else:time.sleep(.6);self.assertEqual(client.route,'relay')
                            h,p=client.local_address.rsplit(':',1)
                            viewer.sendto(b'inner-quic-test',(h,int(p)))
                            body,source=host.recvfrom(2000);self.assertEqual(body,b'inner-quic-test')
                            host.sendto(b'reply',source);self.assertEqual(viewer.recvfrom(2000)[0],b'reply')
                    finally:process.terminate();process.wait(timeout=5);process.stdout.close();process.stderr.close()
if __name__=='__main__':unittest.main()
