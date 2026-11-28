import os,pathlib,socket,ssl,subprocess,tempfile,threading,time,unittest
from relay_service import Allocator,HttpsServer
from relay_client import request,redeem
from relay import LocalAdapter,encode,decode

ADMIN='a'*64
class ServiceTests(unittest.TestCase):
    def test_capacity_atomic_roles_expiry(self):
        now=[10.]
        a=Allocator('127.0.0.1','127.0.0.1',0,2,clock=lambda:now[0])
        try:
            s=a.create(60);t=a.create(60)
            with self.assertRaises(OverflowError):a.create(60)
            self.assertIsNone(a.claim(s['host_ticket'],'viewer'))
            h=a.claim(s['host_ticket'],'host');self.assertIsNone(a.claim(s['host_ticket'],'host'))
            v=a.claim(s['viewer_ticket'],'viewer');self.assertNotEqual(h['key'],v['key'])
            self.assertEqual(h['endpoint'],v['endpoint'])
            self.assertNotEqual(h['endpoint'],a.claim(t['host_ticket'],'host')['endpoint'])
            now[0]+=61;self.assertIsNone(a.claim(t['viewer_ticket'],'viewer'))
            self.assertTrue(a.create(60)['session'])
        finally:a.close()
    def test_tls_claim_and_isolated_udp(self):
        with tempfile.TemporaryDirectory() as td:
            cert=str(pathlib.Path(td)/'cert.pem');key=str(pathlib.Path(td)/'key.pem')
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost','-keyout',key,'-out',cert],check=True,capture_output=True,timeout=15)
            ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(cert,key)
            with HttpsServer(('127.0.0.1',0),Allocator('127.0.0.1','127.0.0.1',0,2),ADMIN,ctx) as server:
                worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
                url='https://localhost:'+str(server.server_address[1])
                try:
                    with self.assertRaises(RuntimeError):request(url,'/v1/allocate',ADMIN,{'ttl':60})
                    with self.assertRaises(RuntimeError):request(url,'/v1/allocate','b'*64,{'ttl':60},cert)
                    s=request(url,'/v1/allocate',ADMIN,{'ttl':60},cert);t=request(url,'/v1/allocate',ADMIN,{'ttl':60},cert)
                    with self.assertRaises(RuntimeError):redeem(url,s['host_ticket'],'viewer',cert)
                    hr,h,_=redeem(url,s['host_ticket'],'host',cert);vr,v,_=redeem(url,s['viewer_ticket'],'viewer',cert)
                    tr,other,_=redeem(url,t['host_ticket'],'host',cert)
                    with self.assertRaises(RuntimeError):redeem(url,s['host_ticket'],'host',cert)
                    self.assertNotEqual(hr,tr)
                    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as host,socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as viewer,socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as wrong:
                        host.bind(('127.0.0.1',0));viewer.bind(('127.0.0.1',0));host.settimeout(3);viewer.settimeout(3)
                        target='127.0.0.1:'+str(host.getsockname()[1])
                        with LocalAdapter(hr,h,'host',target),LocalAdapter(vr,v,'viewer') as adapter:
                            time.sleep(.5)
                            ip,port=hr.split(':');wrong.sendto(encode(bytes.fromhex(other['key']),1,100,b'cross-session'),(ip,int(port)))
                            ip,port=adapter.local_address.split(':');viewer.sendto(b'valid stream',(ip,int(port)))
                            data,source=host.recvfrom(2048);self.assertEqual(data,b'valid stream')
                            host.sendto(b'reply',source);self.assertEqual(viewer.recvfrom(2048)[0],b'reply')
                            self.assertTrue(request(url,'/v1/revoke',ADMIN,{'session':s['session']},cert)['revoked'])
                            viewer.sendto(b'after revoke',(ip,int(port)));host.settimeout(.5)
                            with self.assertRaises(socket.timeout):host.recvfrom(2048)
                finally:server.shutdown();worker.join(3)
if __name__=='__main__':unittest.main()
